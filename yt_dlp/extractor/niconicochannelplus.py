import base64
import functools
import hashlib
import http.cookiejar
import json
import random
import re
import string
import time
import urllib.parse

from .common import InfoExtractor
from ..cookies import LenientSimpleCookie
from ..utils import (
    ExtractorError,
    OnDemandPagedList,
    encode_data_uri,
    filter_dict,
    int_or_none,
    jwt_decode_hs256,
    parse_qs,
    str_or_none,
    traverse_obj,
    try_get,
    unified_timestamp,
    url_or_none,
    urlencode_postdata,
    urljoin,
)


class SiteContext:
    _REFRESH_TIMEOUT_THRES = 30

    def __init__(self, ie: 'NicoChannelBaseIE', url, video_id=None):
        self._ie = ie
        self._site_url = urljoin(url, '/')
        self._settings = self._ie._download_json(
            urljoin(self._site_url, '/site/settings.json'), video_id,
            headers={'Referer': url}, note='Downloading nicochannel site settings')
        if 'api_base_url' not in self._settings or 'fanclub_site_id' not in self._settings:
            raise ExtractorError('Failed to get site settings')
        if (platform := self._settings.get('platform_id')) not in ['CHPL', 'SHTA', 'JOQR', 'TKFM']:
            self._ie.report_warning(f'Unknown platform type: {platform}')
        self._perform_login()

    @property
    def _credential_domain(self):
        parsed = urllib.parse.urlparse(self._site_url)
        return f'{parsed.scheme}+{parsed.netloc.replace(":", "+")}.yt-dlp'

    def _set_credential(self, name, value):
        if value is None:
            self._ie.cookiejar.clear(self._credential_domain, '/', name)
        else:
            cookie = http.cookiejar.Cookie(
                0, name, str(value), None, False, self._credential_domain, True,
                False, '/', True, False, None, False, None, None, {})
            self._ie.cookiejar.set_cookie(cookie)

    def _get_credential(self, name):
        return try_get(LenientSimpleCookie(
            self._ie.cookiejar.get_cookie_header(f'http://{self._credential_domain}/')),
            lambda x: x[name].value)

    @property
    def _access_token(self):
        return self._get_credential('access_token')

    @_access_token.setter
    def _access_token(self, value):
        self._set_credential('access_token', value)

    @property
    def _refresh_token(self):
        return self._get_credential('refresh_token')

    @_refresh_token.setter
    def _refresh_token(self, value):
        self._set_credential('refresh_token', value)

    @property
    def _netrc(self):
        domain = urllib.parse.urlparse(self._site_url).hostname
        return 'nicochannel' if domain == 'nicochannel.jp' else f'nicochannel-{domain.replace(".", "-")}'

    @property
    def _login_hint(self):
        return (f'Use --username and --password, --netrc-cmd, or --netrc ({self._netrc}) to provide '
                'account credentials. For third-party login, use --username jwt_token --password <token> '
                'or --username refresh_token --password <token> to provide auth token. When using --username '
                'refresh_token, use --cookies cookies.txt as a WORKAROUND to persist NON-COOKIE credential. '
                'You can use --cookies cookies.txt alone after a valid refresh_token is stored inside')

    def _parse_jwt_timeout(self, access_token):
        return jwt_decode_hs256(access_token)['exp'] - time.time()

    @functools.cached_property
    def _auth_settings(self):
        auth_data = self._ie._download_json(
            f'{self._settings["api_base_url"]}/fanclub_sites/{self._settings["fanclub_site_id"]}/login',
            None, note='Downloading auth settings', headers={
                'origin': self._site_url.strip('/'), 'referer': self._site_url,
                'Fc_site_id': self._settings['fanclub_site_id'], 'Fc_use_device': 'null'})
        return traverse_obj(auth_data, ('data', 'fanclub_site', {
            'auth0_web_client': ('auth0_web_client_id', {str}),
            'auth0_domain': ('fanclub_group', 'auth0_domain', {str}),
        }))

    @property
    def _jwt_token(self):
        if self._refresh_token and not self._access_token:
            self._perform_jwt_refresh()
        if self._access_token:
            if self._parse_jwt_timeout(self._access_token) < self._REFRESH_TIMEOUT_THRES:
                self._perform_jwt_refresh()
            if self._parse_jwt_timeout(self._access_token) < 0:
                self._ie.report_warning('JWT token expired, continuing without login.')
                self._access_token = None
        return self._access_token

    def _perform_login(self):
        username, password = self._ie._get_login_info(netrc_machine=self._netrc)
        if username == 'jwt_token':
            try:
                self._parse_jwt_timeout(password)
                self._access_token = password
            except ValueError:
                self._ie.report_warning('Invalid JWT token, continuing without login')
        elif username == 'refresh_token':
            self._refresh_token = password
            self._perform_jwt_refresh()
        elif username and password:
            self._perform_password_login(username, password)

    @property
    def _auth0_client(self):
        return base64.b64encode(json.dumps({
            'name': 'auth0-spa-js',
            'version': '2.8.0',
        }, separators=(',', ':')).encode()).decode()

    def _perform_password_login(self, username, password):
        def _random_string():
            return ''.join(random.choices(f'{string.digits}{string.ascii_letters}-_~.', k=43))

        code_verifier = _random_string()
        code_challenge = base64.urlsafe_b64encode(
            hashlib.sha256(code_verifier.encode()).digest()).decode().rstrip('=')

        preauth_query = {
            'client_id': self._auth_settings['auth0_web_client'],
            'scope': 'openid profile email offline_access',
            'redirect_uri': urljoin(self._site_url, '/login/login-redirect'),
            'audience': urllib.parse.urlparse(self._settings['api_base_url']).hostname,
            'ext-group_id': self._settings['fanclub_group_id'],
            'ext-platform_id': self._settings['platform_id'],
            'ext-redirect_url': self._site_url,
            'prompt': 'login',
            'response_type': 'code',
            'response_mode': 'query',
            'state': base64.b64encode(_random_string().encode()).decode(),
            'nonce': base64.b64encode(_random_string().encode()).decode(),
            'code_challenge': code_challenge,
            'code_challenge_method': 'S256',
            'auth0Client': self._auth0_client,
        }

        _, handler = self._ie._download_webpage_handle(
            f'https://{self._auth_settings["auth0_domain"]}/authorize', None, query=preauth_query,
            note='Performing login preauth', errnote='Failed to login')

        _, handler = self._ie._download_webpage_handle(handler.url, None, data=urlencode_postdata({
            'state': parse_qs(handler.url)['state'][0],
            'username': username,
            'password': password,
        }), headers={
            'Content-Type': 'application/x-www-form-urlencoded',
            'Origin': urljoin(handler.url, '/').rstrip('/'),
            'Referer': handler.url,
        }, expected_status=404, note='Performing login', errnote='Failed to login')

        data = self._ie._download_json(
            f'https://{self._auth_settings["auth0_domain"]}/oauth/token', None,
            data=urlencode_postdata({
                'client_id': self._auth_settings['auth0_web_client'],
                'code_verifier': code_verifier,
                'grant_type': 'authorization_code',
                'code': parse_qs(handler.url)['code'][0],
                'redirect_uri': urljoin(self._site_url, '/login/login-redirect'),
            }), headers={
                'Content-Type': 'application/x-www-form-urlencoded',
                'Origin': urljoin(handler.url, '/').rstrip('/'),
                'Referer': handler.url,
            }, note='Downloading login token', errnote='Failed to login', fatal=False)

        self._access_token = traverse_obj(data, ('access_token', {str}))
        self._refresh_token = traverse_obj(data, ('refresh_token', {str}))

    def _perform_jwt_refresh(self):
        if not self._refresh_token:
            return

        data = self._ie._download_json(
            f'https://{self._auth_settings["auth0_domain"]}/oauth/token', None,
            data=urlencode_postdata({
                'client_id': self._auth_settings['auth0_web_client'],
                'redirect_uri': urljoin(self._site_url, '/login/login-redirect'),
                'grant_type': 'refresh_token',
                'refresh_token': self._refresh_token,
            }), headers={
                'Content-Type': 'application/x-www-form-urlencoded',
                'Auth0-Client': self._auth0_client,
                'Origin': self._site_url.rstrip('/'),
                'Referer': self._site_url,
            }, note='Refreshing auth token', errnote='Failed to refresh login state', fatal=False)

        self._access_token = traverse_obj(data, ('access_token', {str}))
        self._refresh_token = traverse_obj(data, ('refresh_token', {str}))

    @property
    def settings(self):
        return self._settings

    def _raise_no_access(self, msg='You have no access to this video'):
        if not self._jwt_token:
            msg += f'. {self._login_hint}'
        raise ExtractorError(msg, expected=True)

    def download_api_json(self, path, video_id, headers={}, **kwargs):
        path = f'/{path}' if path[0] != '/' else path
        headers = {
            'Origin': self._site_url.strip('/'),
            'Referer': self._site_url,
            'Fc_site_id': self._settings['fanclub_site_id'],
            'Fc_use_device': 'null',
            **headers,
        }
        if self._jwt_token:
            headers['Authorization'] = f'Bearer {self._jwt_token}'

        data, handle = self._ie._download_json_handle(
            f'{self._settings["api_base_url"]}{path}', video_id, headers=headers, expected_status=403, **kwargs)
        if handle.status == 403:
            self._raise_no_access()
        return data


class NicoChannelBaseIE(InfoExtractor):
    _NETRC_MACHINE = False

    _SITE_CONTEXTS = {}
    _CHANNEL_NAMES = {}
    _CHANNEL_PROVIDERS = {}
    _CHANNEL_AGE_LIMIT = {}
    _DOMAIN_IDS = {}

    @classmethod
    def _check_domain_suitable(cls, url):
        return urljoin(url, '/') in cls._SITE_CONTEXTS

    @classmethod
    def _add_domain_suitable(cls, url):
        cls._SITE_CONTEXTS.setdefault(urljoin(url, '/'), None)

    def _get_context(self, url, video_id=None):
        base_url = urljoin(url, '/')
        if not self._SITE_CONTEXTS.get(base_url):
            self._SITE_CONTEXTS[base_url] = SiteContext(self, url, video_id)
        return self._SITE_CONTEXTS[base_url]

    def _get_site_settings(self, url, video_id=None):
        return self._get_context(url, video_id).settings

    def _raise_no_access(self, site_url, msg='You have no access to this video'):
        self._get_context(site_url)._raise_no_access(msg)

    def _download_api_json(self, site_url, api_path, video_id, **kwargs):
        return self._get_context(site_url, video_id).download_api_json(api_path, video_id, **kwargs)

    def _make_channel_id(self, url):
        parsed = urllib.parse.urlparse(url)
        if self._get_site_settings(url)['platform_id'] == 'SHTA':
            return parsed.hostname.replace('.', '_')
        elif self._get_site_settings(url)['platform_id'] == 'CHPL':
            return parsed.path.split('/')[1]
        else:
            return f'{parsed.hostname.replace(".", "_")}_{parsed.path.split("/")[1]}'

    def _get_channel_url(self, url):
        parsed = urllib.parse.urlparse(url)
        if self._get_site_settings(url)['platform_id'] == 'SHTA':
            return f'{parsed.scheme}://{parsed.netloc}'
        else:
            # parsed.path starts with '/', so index 0 is empty string and use 1 here
            return f'{parsed.scheme}://{parsed.netloc}/{parsed.path.split("/")[1].lower()}'

    def _get_fanclub_site_id(self, url):
        settings = self._get_site_settings(url)
        if settings['platform_id'] == 'SHTA':
            return str(settings['fanclub_site_id'])
        else:
            channel_url = self._get_channel_url(url)
            if channel_url not in self._DOMAIN_IDS:
                self._DOMAIN_IDS[channel_url] = str(self._download_api_json(
                    url, '/content_providers/channel_domain', channel_url,
                    query={'current_site_domain': channel_url})['data']['content_providers']['id'])
            return self._DOMAIN_IDS[channel_url]

    def _get_channel_name(self, url):
        fanclub_site_id = self._get_fanclub_site_id(url)
        if fanclub_site_id not in self._CHANNEL_NAMES:
            data = traverse_obj(self._download_api_json(
                url, f'/fanclub_sites/{fanclub_site_id}/page_base_info', video_id=str(fanclub_site_id),
                note='Downloading channel name', fatal=False,
            ), ('data', 'fanclub_site'))
            self._CHANNEL_NAMES[fanclub_site_id] = traverse_obj(data, ('fanclub_site_name', {str}))
            self._CHANNEL_PROVIDERS[fanclub_site_id] = traverse_obj(data, (
                'content_provider', 'copyright', {lambda x: re.match(r'提供：(.+)', x)[1]}))
        return self._CHANNEL_NAMES[fanclub_site_id]

    def _get_channel_provider(self, url):
        fanclub_site_id = self._get_fanclub_site_id(url)
        if fanclub_site_id not in self._CHANNEL_PROVIDERS:
            self._get_channel_name(url)
        return self._CHANNEL_PROVIDERS[fanclub_site_id]

    def _get_age_limit(self, url):
        fanclub_site_id = self._get_fanclub_site_id(url)
        if fanclub_site_id not in self._CHANNEL_AGE_LIMIT:
            self._CHANNEL_AGE_LIMIT[fanclub_site_id] = traverse_obj(self._download_api_json(
                url, f'/fanclub_sites/{fanclub_site_id}/user_info', video_id=str(fanclub_site_id), data=b'',
                note='Downloading channel age limit', fatal=False,
            ), ('data', 'fanclub_site', 'content_provider', 'age_limit', {int}))
        return self._CHANNEL_AGE_LIMIT[fanclub_site_id]

    def _is_channel_plus_webpage(self, webpage):
        return 'GTM-KXT7G5G' in webpage or 'NicoGoogleTagManagerDataLayer' in webpage


class NiconicoChannelPlusIE(NicoChannelBaseIE):
    IE_NAME = 'NiconicoChannelPlus'
    IE_DESC = 'ニコニコチャンネルプラス'
    _VALID_URL = r'https?://nicochannel\.jp/(?P<channel>[\w.-]+)/(?:video|live)/(?P<code>sm\w+)'
    _TESTS = [{
        'note': 'CHPL',
        'url': 'https://nicochannel.jp/renge/video/smjHSEPCxd4ohY4zg8iyGKnX',
        'info_dict': {
            'id': 'smjHSEPCxd4ohY4zg8iyGKnX',
            'title': '【両耳舐め】あまいちゃトロらぶ両耳舐め【本多ぽこちゃんと耳舐めASMR②】',
            'ext': 'mp4',
            'channel': '狐月れんげのあまとろASMR＋',
            'channel_id': 'renge',
            'channel_url': 'https://nicochannel.jp/renge',
            'creators': ['狐月れんげ'],
            'live_status': 'not_live',
            'thumbnail': r're:https://cdn\.nicochannel\.jp/public_html/.*',
            'description': 'お耳が癒されて疲れもヌケる♡\n本多ぽこちゃんとの2024年7月24日の耳舐めコラボアーカイブです。',
            'timestamp': 1722439866,
            'duration': 2698,
            'comment_count': int,
            'view_count': int,
            'tags': list,
            'upload_date': '20240731',
        },
    }, {
        'url': 'https://nicochannel.jp/kaorin/video/smsDd8EdFLcVZk9yyAhD6H7H',
        'info_dict': {
            'id': 'smsDd8EdFLcVZk9yyAhD6H7H',
            'title': '前田佳織里はニコ生がしたい！',
            'ext': 'mp4',
            'channel': '前田佳織里の世界攻略計画',
            'channel_id': 'kaorin',
            'channel_url': 'https://nicochannel.jp/kaorin',
            'live_status': 'not_live',
            'thumbnail': 'https://nicochannel.jp/public_html/contents/video_pages/74/thumbnail_path',
            'description': '２０２１年１１月に放送された\n「前田佳織里はニコ生がしたい！」アーカイブになります。',
            'timestamp': 1641360276,
            'duration': 4097,
            'comment_count': int,
            'view_count': int,
            'tags': [],
            'upload_date': '20220105',
        },
        'skip': 'subscriber only',
    }, {
        # age limited video; test purpose channel.
        'url': 'https://nicochannel.jp/testman/video/smDXbcrtyPNxLx9jc4BW69Ve',
        'info_dict': {
            'id': 'smDXbcrtyPNxLx9jc4BW69Ve',
            'title': 'test oshiro',
            'ext': 'mp4',
            'channel': '本番チャンネルプラステストマン',
            'channel_id': 'testman',
            'channel_url': 'https://nicochannel.jp/testman',
            'age_limit': 18,
            'live_status': 'was_live',
            'timestamp': 1666344616,
            'duration': 86465,
            'comment_count': int,
            'view_count': int,
            'tags': [],
            'upload_date': '20221021',
        },
        'skip': 'subscriber only',
    }]
    _WEBPAGE_TESTS = [{
        'note': 'SHTA',
        'url': 'https://tenshi-nano.com/video/smSJwhvbLZmsACSWafZQJyui',
        'info_dict': {
            'id': 'smSJwhvbLZmsACSWafZQJyui',
            'title': 'md5:7e9e180baf8b4e39c8f52cbd0a75dd74',
            'description': 'md5:e7b416c5631fee682e4d221c5b140b71',
            'ext': 'mp4',
            'channel': '天使なのファンクラブ',
            'channel_id': 'tenshi-nano_com',
            'channel_url': 'https://tenshi-nano.com',
            'creators': list,
            'age_limit': 15,
            'live_status': 'was_live',
            'thumbnail': r're:https://cdn\.tenshi-nano\.com/public_html/.*',
            'timestamp': 1717260361,
            'upload_date': '20240601',
            'release_timestamp': 1717423200,
            'release_date': '20240603',
            'duration': 2927,
            'comment_count': int,
            'view_count': int,
            'tags': ['etc.♡無料アーカイブ'],
        },
    }, {
        'note': 'JOQR',
        'url': 'https://qlover.jp/bokuao/video/smLwXUJUDbXMARwxB56KuVee',
        'info_dict': {
            'id': 'smLwXUJUDbXMARwxB56KuVee',
            'title': '【特番終了後コメント】チーム『僕』',
            'description': 'md5:ae8267483de8550f4799bb731b6cc99b',
            'ext': 'mp4',
            'channel': '僕が見たかった青空の 「青天のヘキレキ！」',
            'channel_id': 'qlover_jp_bokuao',
            'channel_url': 'https://qlover.jp/bokuao',
            'live_status': 'not_live',
            'thumbnail': r're:https://cdn\.qlover\.jp/public_html/.*',
            'timestamp': 1703226426,
            'upload_date': '20231222',
            'duration': 67,
            'comment_count': int,
            'view_count': int,
        },
        'skip': 'removed',
    }, {
        'note': 'TKFM',
        'url': 'https://audee-membership.jp/hanamiya-nina/audio/smJqiUSD8MUb6BcdoYggCRfZ',
        'info_dict': {
            'id': 'smJqiUSD8MUb6BcdoYggCRfZ',
            'title': '4/5（金）から花宮初奈はじめての単独音声番組がスタート！',
            'description': 'md5:16804599152cf7ed1e02b5b73dbf1e93',
            'ext': 'm4a',
            'channel': '花宮初奈「217find!」',
            'channel_id': 'audee-membership_jp_hanamiya-nina',
            'channel_url': 'https://audee-membership.jp/hanamiya-nina',
            'live_status': 'not_live',
            'thumbnail': r're:https://cdn\.audee-membership\.jp/public_html/.*',
            'timestamp': 1711698600,
            'upload_date': '20240329',
            'duration': 523,
            'comment_count': int,
            'view_count': int,
            'tags': ['RADIO'],
        },
        'expected_warnings': ['The audio may be empty, or incomplete and contains only trial parts.'],
    }]

    @staticmethod
    def _match_video_id(url):
        return re.search(r'/(?:video|audio|live)/(?P<id>sm\w+)', urllib.parse.urlparse(url).path)

    @classmethod
    def suitable(cls, url):
        return super().suitable(url) or (
            '_match_video_id' in cls.__dict__  # lazy extractor check
            and cls._check_domain_suitable(url) and cls._match_video_id(url)
        )

    def _extract_from_webpage(self, url, webpage):
        if self._match_video_id(url) and self._is_channel_plus_webpage(webpage):
            self._add_domain_suitable(url)
            yield self.url_result(url, NiconicoChannelPlusIE)
            raise self.StopExtraction

    def _download_channel_data(self, url, *args, headers={}, **kwargs):
        headers['Fc_site_id'] = self._get_fanclub_site_id(url)
        return self._download_api_json(url, *args, headers=headers, **kwargs)['data']

    def _process_dms_preview(self, url, fmt):
        m3u8_doc = self._download_webpage(fmt['url'], fmt['format_id'], 'Downloading video format')
        if '#EXT-X-KEY:METHOD=NONE' not in m3u8_doc:
            return False
        m3u8_doc = re.sub(r'#EXT-X-KEY:METHOD=NONE\n#EXT-X-MAP:URI=.+/blank/.+\n[\s\S]*', '#EXT-X-ENDLIST', m3u8_doc)
        if '#EXT-X-MAP' not in m3u8_doc:
            self._raise_no_access(url)
        elif not self._configuration_arg('preview', ie_key='niconicochannelplus'):
            self._raise_no_access(url, 'You have no access to full video. To download preview, '
                                  'pass --extractor-args "niconicochannelplus:preview=1"')
        fmt['url'] = encode_data_uri(m3u8_doc.encode(), 'application/x-mpegurl')
        fmt['format_id'] += '-preview'
        return True

    def _real_extract(self, url):
        video_id = self._match_video_id(url).group('id')

        video_info = self._download_channel_data(url, f'/video_pages/{video_id}', video_id,
                                                 note='Downloading video info')['video_page']

        live_status, session_payload, timestamp = self._parse_live_status(video_id, video_info)

        if live_status == 'is_upcoming':
            formats = []
        elif video_info.get('video'):
            if video_info.get('video_vendor_id') == 2:
                m3u8_url = self._download_channel_data(url, f'/video_pages/{video_id}/domand_content_access', video_id,
                                                       note='Downloading video url')['content_url']
                formats = self._extract_m3u8_formats(m3u8_url, video_id)
                for fmt in formats:
                    if not self._process_dms_preview(url, fmt):
                        break
            else:
                session_id = self._download_channel_data(
                    url, f'/video_pages/{video_id}/session_ids', video_id, data=json.dumps(session_payload).encode(),
                    headers={'content-type': 'application/json'}, note='Downloading video session')['session_id']
                formats = self._extract_m3u8_formats(
                    video_info['video_stream']['authenticated_url'].format(session_id=session_id), video_id)
        elif video_info.get('audio'):
            audio_url = self._download_channel_data(
                url, f'/video_pages/{video_id}/content_access', video_id)['resource']
            format_id = traverse_obj(video_info, ('audio_filename_transcoded_list', lambda _, v: v['url'] == audio_url, 'video_filename_type', 'value', any))
            if format_id != 'audio_paid':
                self.report_warning('The audio may be empty, or incomplete and contains only trial parts.')
            formats = [{
                'url': audio_url,
                'ext': 'm4a',
                'protocol': 'm3u8_native',
                'format_id': format_id,
            }]
        else:
            raise ExtractorError('Unknown media type', video_id=video_id)

        if live_status == 'is_live' and self.get_param('live_from_start'):
            for fmt in formats:
                fmt.setdefault('downloader_options', {}).update({'ffmpeg_args': ['-live_start_index', '0']})
                fmt['is_from_start'] = True

        return {
            'id': video_id,
            'formats': formats,
            '_format_sort_fields': ('tbr', 'vcodec', 'acodec'),
            'channel': self._get_channel_name(url),
            'channel_id': self._make_channel_id(url),
            'channel_url': self._get_channel_url(url),
            'creator': self._get_channel_provider(url),
            'age_limit': self._get_age_limit(url),
            'live_status': live_status,
            'release_timestamp': timestamp,
            **traverse_obj(video_info, {
                'title': ('title', {str}),
                'thumbnail': ('thumbnail_url', {url_or_none}),
                'description': ('description', {str}),
                'timestamp': ('released_at', {unified_timestamp}),
                'duration': ('active_video_filename', 'length', {int_or_none}),
                'comment_count': ('video_aggregate_info', 'number_of_comments', {int_or_none}),
                'view_count': ('video_aggregate_info', 'total_views', {int_or_none}),
                'tags': ('video_tags', ..., 'tag', {str}),
            }),
            '__post_extractor': self.extract_comments(
                url=url,
                comment_group_id=traverse_obj(video_info, ('video_comment_setting', 'comment_group_id'))),
        }

    def _get_comments(self, url, comment_group_id):
        if not comment_group_id:
            return None
        video_id = self._parse_video_id(url)

        comment_access_token = self._download_api_json(
            url, f'video_pages/{video_id}/comments_user_token', f'{video_id}/comments',
            note='Getting comment token', errnote='Unable to get comment token',
        )['data']['access_token']

        comment_list = self._download_json(
            'https://comm-api.sheeta.com/messages.history', video_id=f'{video_id}/comments',
            note='Fetching comments', errnote='Unable to fetch comments',
            headers={'Content-Type': 'application/json'},
            query={
                'sort_direction': 'asc',
                'limit': int_or_none(self._configuration_arg('max_comments', [''])[0]) or 120,
            },
            data=json.dumps({
                'token': comment_access_token,
                'group_id': comment_group_id,
            }).encode('ascii'))

        for comment in traverse_obj(comment_list, ...):
            yield traverse_obj(comment, {
                'author': ('nickname', {str}),
                'author_id': ('sender_id', {str_or_none}),
                'id': ('id', {str_or_none}),
                'text': ('message', {str}),
                'timestamp': (('updated_at', 'sent_at', 'created_at'), {unified_timestamp}),
                'author_is_uploader': ('sender_id', {lambda x: x == '-1'}),
            }, get_all=False)

    def _parse_live_status(self, video_id, video_info):
        video_type = video_info.get('type')
        live_finished_at = video_info.get('live_finished_at')
        release_timestamp_str = video_info.get('live_scheduled_start_at')

        video_allow_dvr_flg = traverse_obj(video_info, ('video', 'allow_dvr_flg'))
        video_convert_to_vod_flg = traverse_obj(video_info, ('video', 'convert_to_vod_flg'))
        self.write_debug(f'allow_dvr_flg = {video_allow_dvr_flg}, convert_to_vod_flg = {video_convert_to_vod_flg}.')

        payload = {}
        if video_type == 'vod':
            if live_finished_at:
                live_status = 'was_live'
            else:
                live_status = 'not_live'
        elif video_type == 'live':
            if not video_info.get('live_started_at'):
                live_status = 'is_upcoming'
                if release_timestamp_str:
                    msg = f'This live event will begin at {release_timestamp_str} UTC'
                else:
                    msg = 'This event has not started yet'
                self.raise_no_formats(msg, expected=True, video_id=video_id)
            elif not live_finished_at:
                live_status = 'is_live'
                if self.get_param('live_from_start'):
                    if not video_allow_dvr_flg:
                        self.report_warning('DVR is not enabled for the stream')
                    else:
                        payload = {'broadcast_type': 'dvr'}
            else:
                live_status = 'was_live'
                payload = {'broadcast_type': 'dvr'}

                if not (video_allow_dvr_flg or video_convert_to_vod_flg):
                    raise ExtractorError(
                        'Live was ended, there is no video for download.', video_id=video_id, expected=True)
        else:
            raise ExtractorError(f'Unknown type: {video_type}', video_id=video_id, expected=False)

        self.write_debug(f'{video_id}: video_type={video_type}, live_status={live_status}')

        return live_status, payload, unified_timestamp(release_timestamp_str)


class NiconicoChannelPlusChannelBaseIE(NicoChannelBaseIE):
    _PAGE_SIZE = 12

    def _fetch_paged_channel_video_list(self, site_url, path, query, video_id, page):
        response = self._download_api_json(
            site_url, path, video_id, query={
                **query,
                'page': (page + 1),
                'per_page': self._PAGE_SIZE,
            },
            headers={'Fc_site_id': self._get_fanclub_site_id(site_url)},
            note=f'Getting channel info (page {page + 1})',
            errnote=f'Unable to get channel info (page {page + 1})')

        # ensure that real extractor is instantiated over lazy extractor
        self._downloader.get_info_extractor(NiconicoChannelPlusIE.ie_key())

        for entry in traverse_obj(response, ('data', 'video_pages', 'list', lambda _, v: v['content_code'])):
            # "video/{content_code}" works for both VOD and live, but "live/{content_code}" doesn't work for VOD
            yield self.url_result(
                f'{self._get_channel_url(site_url)}/video/{entry["content_code"]}', ie=NiconicoChannelPlusIE,
                video_id=entry['content_code'], video_title=entry.get('title'))


class NiconicoChannelPlusChannelVideosIE(NiconicoChannelPlusChannelBaseIE):
    IE_NAME = 'NiconicoChannelPlus:channel:videos'
    IE_DESC = 'ニコニコチャンネルプラス - チャンネル - 動画リスト. nicochannel.jp/channel/videos'
    _VALID_URL = r'https?://nicochannel\.jp/(?P<id>[a-z\d\._-]+)/videos(?:\?.*)?'
    _TESTS = [{
        # query: None
        'url': 'https://nicochannel.jp/testman/videos',
        'info_dict': {
            'id': 'testman-videos',
            'title': '本番チャンネルプラステストマン-videos',
        },
        'playlist_mincount': 18,
    }, {
        # query: None
        'url': 'https://nicochannel.jp/testtarou/videos',
        'info_dict': {
            'id': 'testtarou-videos',
            'title': 'チャンネルプラステスト太郎-videos',
        },
        'playlist_mincount': 2,
    }, {
        # query: None
        'url': 'https://nicochannel.jp/testjirou/videos',
        'info_dict': {
            'id': 'testjirou-videos',
            'title': 'チャンネルプラステスト"二郎21-videos',
        },
        'playlist_mincount': 12,
    }, {
        # query: tag
        'url': 'https://nicochannel.jp/testman/videos?tag=%E6%A4%9C%E8%A8%BC%E7%94%A8',
        'info_dict': {
            'id': 'testman-videos',
            'title': '本番チャンネルプラステストマン-videos',
        },
        'playlist_mincount': 6,
    }, {
        # query: vodType
        'url': 'https://nicochannel.jp/testman/videos?vodType=1',
        'info_dict': {
            'id': 'testman-videos',
            'title': '本番チャンネルプラステストマン-videos',
        },
        'playlist_mincount': 18,
    }, {
        # query: sort
        'url': 'https://nicochannel.jp/testman/videos?sort=-released_at',
        'info_dict': {
            'id': 'testman-videos',
            'title': '本番チャンネルプラステストマン-videos',
        },
        'playlist_mincount': 18,
    }, {
        # query: tag, vodType
        'url': 'https://nicochannel.jp/testman/videos?tag=%E6%A4%9C%E8%A8%BC%E7%94%A8&vodType=1',
        'info_dict': {
            'id': 'testman-videos',
            'title': '本番チャンネルプラステストマン-videos',
        },
        'playlist_mincount': 6,
    }, {
        # query: tag, sort
        'url': 'https://nicochannel.jp/testman/videos?tag=%E6%A4%9C%E8%A8%BC%E7%94%A8&sort=-released_at',
        'info_dict': {
            'id': 'testman-videos',
            'title': '本番チャンネルプラステストマン-videos',
        },
        'playlist_mincount': 6,
    }, {
        # query: vodType, sort
        'url': 'https://nicochannel.jp/testman/videos?vodType=1&sort=-released_at',
        'info_dict': {
            'id': 'testman-videos',
            'title': '本番チャンネルプラステストマン-videos',
        },
        'playlist_mincount': 18,
    }, {
        # query: tag, vodType, sort
        'url': 'https://nicochannel.jp/testman/videos?tag=%E6%A4%9C%E8%A8%BC%E7%94%A8&vodType=1&sort=-released_at',
        'info_dict': {
            'id': 'testman-videos',
            'title': '本番チャンネルプラステストマン-videos',
        },
        'playlist_mincount': 6,
    }]
    _WEBPAGE_TESTS = [{
        'note': 'SHTA',
        'url': 'https://tenshi-nano.com/videos',
        'info_dict': {
            'id': 'tenshi-nano_com-videos',
            'title': '天使なのファンクラブ-videos',
            'timestamp': int,
            'upload_date': str,
        },
        'playlist_mincount': 30,
    }, {
        'note': 'JOQR',
        'url': 'https://qlover.jp/naoliving/videos',
        'info_dict': {
            'id': 'qlover_jp_naoliving-videos',
            'title': '東山奈央のラジオ＠リビング-videos',
            'timestamp': int,
            'upload_date': str,
        },
        'playlist_mincount': 30,
    }]

    def _extract_from_webpage(self, url, webpage):
        if re.search(r'/videos/?(?:[\?#]|$)', url) and self._is_channel_plus_webpage(webpage):
            yield self._real_extract(url)

    def _real_extract(self, url):
        """
        API parameters:
            sort:
                -released_at         公開日が新しい順 (newest to oldest)
                 released_at         公開日が古い順 (oldest to newest)
                -number_of_vod_views 再生数が多い順 (most play count)
                 number_of_vod_views コメントが多い順 (most comments)
            vod_type (is "vodType" in "url"):
                0 すべて (all)
                1 会員限定 (members only)
                2 一部無料 (partially free)
                3 レンタル (rental)
                4 生放送アーカイブ (live archives)
                5 アップロード動画 (uploaded videos)
        """

        channel_id = self._make_channel_id(url)
        qs = parse_qs(url)

        return self.playlist_result(
            OnDemandPagedList(
                functools.partial(
                    self._fetch_paged_channel_video_list,
                    url,
                    f'v2/fanclub_sites/{self._get_fanclub_site_id(url)}/video_pages',
                    filter_dict({
                        'tag': traverse_obj(qs, ('tag', 0)),
                        'sort': traverse_obj(qs, ('sort', 0), default='-released_at'),
                        'vod_type': traverse_obj(qs, ('vodType', 0), default='0'),
                    }),
                    f'{channel_id}/videos'),
                self._PAGE_SIZE),
            playlist_id=f'{channel_id}-videos', playlist_title=f'{self._get_channel_name(url)}-videos')


class NiconicoChannelPlusChannelLivesIE(NiconicoChannelPlusChannelBaseIE):
    IE_NAME = 'NiconicoChannelPlus:channel:lives'
    IE_DESC = 'ニコニコチャンネルプラス - チャンネル - ライブリスト. nicochannel.jp/channel/lives'
    _VALID_URL = r'https?://nicochannel\.jp/(?P<id>[a-z\d\._-]+)/lives'
    _TESTS = [{
        'url': 'https://nicochannel.jp/testman/lives',
        'info_dict': {
            'id': 'testman-lives',
            'title': '本番チャンネルプラステストマン-lives',
        },
        'playlist_mincount': 18,
    }, {
        'url': 'https://nicochannel.jp/testtarou/lives',
        'info_dict': {
            'id': 'testtarou-lives',
            'title': 'チャンネルプラステスト太郎-lives',
        },
        'playlist_mincount': 2,
    }, {
        'url': 'https://nicochannel.jp/testjirou/lives',
        'info_dict': {
            'id': 'testjirou-lives',
            'title': 'チャンネルプラステスト"二郎21-lives',
        },
        'playlist_mincount': 6,
    }]
    _WEBPAGE_TESTS = [{
        'note': 'SHTA',
        'url': 'https://itomiku-fc.jp/lives',
        'info_dict': {
            'id': 'itomiku-fc_jp-lives',
            'title': '伊藤美来 Official Fanclub 「all yours」-lives',
            'timestamp': int,
            'upload_date': str,
        },
        'playlist_mincount': 10,
    }]

    def _extract_from_webpage(self, url, webpage):
        if re.search(r'/lives/?(?:[\?#]|$)', url) and self._is_channel_plus_webpage(webpage):
            yield self._real_extract(url)

    def _real_extract(self, url):
        """
        API parameters:
            live_type:
                1 放送中 (on air)
                2 放送予定 (scheduled live streams, oldest to newest)
                3 過去の放送 - すべて (all ended live streams, newest to oldest)
                4 過去の放送 - 生放送アーカイブ (all archives for live streams, oldest to newest)
            We use "4" instead of "3" because some recently ended live streams could not be downloaded.
        """

        channel_id = self._make_channel_id(url)

        return self.playlist_result(
            OnDemandPagedList(
                functools.partial(
                    self._fetch_paged_channel_video_list,
                    url,
                    f'fanclub_sites/{self._get_fanclub_site_id(url)}/live_pages',
                    {'live_type': 4},
                    f'{channel_id}/lives'),
                self._PAGE_SIZE),
            playlist_id=f'{channel_id}-lives', playlist_title=f'{self._get_channel_name(url)}-lives')
