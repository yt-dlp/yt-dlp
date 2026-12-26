import base64
import functools
import itertools
import json
import random
import re
import secrets
import urllib.parse
import uuid

from .common import InfoExtractor
from ..networking.exceptions import HTTPError
from ..networking.impersonate import ImpersonateTarget
from ..utils import (
    ExtractorError,
    bug_reports_message,
    decode_base_n,
    encode_base_n,
    filter_dict,
    float_or_none,
    format_field,
    get_element_by_attribute,
    int_or_none,
    join_nonempty,
    str_or_none,
    traverse_obj,
    url_or_none,
    urlencode_postdata,
)

_ENCODING_CHARS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_'


def _pk_to_id(media_id):
    """Source: https://stackoverflow.com/questions/24437823/getting-instagram-post-url-from-media-id"""
    pk = int(str(media_id).split('_')[0])
    return encode_base_n(pk, table=_ENCODING_CHARS)


def _id_to_pk(shortcode):
    """Convert a shortcode to a numeric value"""
    if len(shortcode) > 28:
        shortcode = shortcode[:-28]
    return decode_base_n(shortcode, table=_ENCODING_CHARS)


class InstagramBaseIE(InfoExtractor):
    _BASE_URL = 'https://www.instagram.com/'
    _APP_IDS = {
        'ios': '124024574287414',
        'web': '936619743392459',  # default
        'android': '567067343352427',
    }
    _USER_AGENTS = {
        'android': 'Instagram 458.0.0.58.163 Android (30/11; 413dpi; 1080x2400; Genymobile/Google; Pixel 5a; vbox86p; vbox86; en_US; 1133951047)',
        'ios': 'Instagram 365.0.0.35.106 (iPhone16,2; iOS 18_2; en_US; en; scale=3.00; 1179x2556; 600000000)',
    }
    _AUTH_COOKIE_NAME = 'sessionid'
    _DOMAINS = (
        'i.instagram.com',
        '.i.instagram.com',
        'www.instagram.com',
        '.www.instagram.com',
        'instagram.com',
        '.instagram.com',
    )
    _CLIENTS = set(_APP_IDS.keys())
    _MAIN_WEBPAGE = None
    _DTSG = None
    _DTSG_CACHE_KEY = None
    _LSD_TOKEN = None
    _SiteDATA = {}
    _SJS_RE = re.compile(r'<script\b[^>]+\bdata-sjs>(\{.+?\})</script>')
    # Graphql And Internal Map; Use better variable name
    _API_MAP = {
        'reel': [{
            'variables': lambda video_id, **_: {'media_id': _id_to_pk(video_id)},
            'friendly_name': 'PolarisLoggedOutDesktopWWWPostRootContentQuery',
            'doc_id': 29549850468007988,
            'supported_clients': ('web',),
            'data_keys': ('data', 'xig_polaris_media', {dict}),
            'login_required': False,
        }, {
            'endpoint': lambda video_id, **_: f'media/{_id_to_pk(video_id)}/deleted_info/',
            'supported_clients': ('android', 'ios'),
            'data_keys': ('items', 0),
            'login_required': True,
        }, {
            'variables': lambda video_id, **_: {'shortcode': video_id, '__relay_internal__pv__PolarisLinksInMediaEnabledrelayprovider': False},
            'friendly_name': 'PolarisPostActionLoadPostQueryShortcodeQuery',
            'doc_id': 30469030499366397,
            'supported_clients': ('web',),
            'data_keys': ('data', 'xdt_api__v1__media__shortcode__web_info', 'items', 0, {dict}),
            'login_required': True,
        }],
        'comments': [
            # Need more handling it stream (not a real SSE) but gives 4 or muliple dicts not in list that break _parse_json.
            # {
            # 'endpoint': lambda video_id, **_: f'media/{_id_to_pk(video_id)}/stream_comments/',
            # 'supported_clients': ('android', 'ios'),
            # 'params': lambda cursor=None, **_: {
            #     'should_fetch_creator_comment_nudge': True,
            #     'can_support_threading': True,
            #     'feed_position': 0,
            #     **({
            #         'min_id': cursor
            #     } if cursor else {})
            # },
            # 'data_keys': ('comments', ..., {dict}),
            # 'cursor_keys': (lambda _, x: x.get('has_more_comments'), 'next_min_id'),
            # 'login_required': True,
            # },
            {
                'endpoint': lambda video_id, **_: f'media/{_id_to_pk(video_id)}/comments/',
                'supported_clients': ('android', 'ios', 'web'),
                'params': lambda cursor, **_: {
                    'can_support_threading': True,
                    **({
                        'min_id': cursor,
                    } if cursor else {}),
                },
                'data_keys': ('comments', ..., {dict}),
                'cursor_keys': (lambda _, x: x.get('has_more_comments'), 'next_min_id'),
                'login_required': True,
            }],
        'story': [{
            'variables': lambda video_id, **_: {
                'reel_ids_arr': [video_id],
                '__relay_internal__pv__PolarisCommunityNoteStoriesLabelEnabledrelayprovider': True,
            },
            'friendly_name': 'PolarisStoriesV3ReelPageStandaloneQuery',
            'doc_id': 29794010376906065,
            'supported_clients': ('web', 'android', 'ios'),
            'data_keys': ('data', 'xdt_api__v1__feed__reels_media', 'reels_media', lambda _, x: x['items'], {dict}, any),
            'login_required': True,
        }],
        'user': [{
            'friendly_name': 'PolarisLoggedOutDesktopWWWProfileRootContentQuery',
            'variables': lambda video_id, cursor=None, **_: {
                'username': video_id,
                'first': 20,
                '__relay_internal__pv__PolarisSEOIsCrawlerrelayprovider': False,
                **({
                    'after': cursor,
                } if cursor else {}),
            },
            'doc_id': 29483846714553007,
            'login_required': False,
            'supported_clients': ('web', 'android', 'ios'),
            'data_keys': ('data', 'xig_user_by_username', 'polaris_ordered_timeline_connection', 'edges', ..., 'node', {dict}),
            'cursor_keys': ('data', 'xig_user_by_username', 'polaris_ordered_timeline_connection', 'page_info', 'end_cursor', {str}),
        }, {
            'variables': lambda video_id, cursor=None, **_: {
                **({
                    'after': cursor,
                } if cursor else {}),
                'before': None,
                'data': {
                    'count': 20,
                    'include_reel_media_seen_timestamp': True,
                    'include_relationship_info': True,
                    'latest_besties_reel_media': True,
                    'latest_reel_media': True,
                },
                'first': 20,
                'include_multi_captions': False,
                'last': None,
                'pass_links_in_media_enabled': True,
                'pass_product_tag_indicator_enabled': True,
                'username': video_id,
                '__relay_internal__pv__PolarisProductTagIndicatorEnabledrelayprovider': True,
                '__relay_internal__pv__PolarisLinksInMediaEnabledrelayprovider': True,
                '__relay_internal__pv__PolarisMultiCaptionCarouselEnabledrelayprovider': False,
                '__relay_internal__pv__PolarisShortDramaEnabledrelayprovider': True,
                '__relay_internal__pv__PolarisSEOIsCrawlerrelayprovider': False,
                '__relay_internal__pv__PolarisThreadsStyleCommentsEnabledrelayprovider': False,
                '__relay_internal__pv__PolarisReelsRecoDebugOverlayEnabledrelayprovider': False,
            },
            'doc_id': 29701968462775981,
            'friendly_name': 'PolarisProfilePostsTabContentQuery_connection',
            'login_required': True,
            'supported_clients': ('web', 'android', 'ios'),
            'data_keys': ('data', 'xdt_api__v1__feed__user_timeline_graphql_connection', 'edges', ..., 'node', {dict}),
            'cursor_keys': ('data', 'xdt_api__v1__feed__user_timeline_graphql_connection', 'page_info', 'end_cursor', {str}),
        }],
        'user_id': [{
            'friendly_name': 'PolarisLoggedOutDesktopWWWProfileRootContentQuery',
            'variables': lambda video_id, **_: {'username': video_id},
            'doc_id': 27981003384861049,
            'login_required': False,
            'supported_clients': ('web', 'android', 'ios'),
            'data_keys': ('data', 'xig_user_by_username', 'pk', {str_or_none}),
        }],
        'tags': [{
            'variables': lambda video_id, **_: {
                'query': video_id,
                'search_session_id': str(uuid.uuid4()),
                'serp_session_id': str(uuid.uuid4()),
            },
            'doc_id': 29404914069173580,
            'friendly_name': 'PolarisKeywordSearchExplorePageRelayQuery',
            'supported_clients': ('web', 'android', 'ios'),
            'data_keys': ('data', 'xdt_fbsearch__top_serp_graphql', 'edges', ..., 'node', 'items', ..., {dict}),
            'cursor_keys': ('data', 'xdt_fbsearch__top_serp_graphql', 'page_info', 'end_cursor', {str}),
            'login_required': True,
        }],
    }

    def _real_initialize(self):
        if self._is_logged_in:
            self.write_debug('Found Instagram account cookies')
            return

    @functools.cached_property
    def _can_impersonate(self):
        return self._downloader._impersonate_target_available(ImpersonateTarget())

    @property
    def _is_logged_in(self):
        return bool(self.get_cookie(self._AUTH_COOKIE_NAME))

    @functools.cached_property
    def _app_id(self):
        user_input = self._configuration_arg('app_id', default=['web'], ie_key=InstagramIE)[0]
        if len(user_input) <= 10 and user_input not in self._CLIENTS:
            raise ExtractorError(f'Unkown client select; Select from {self._CLIENTS}', expected=True)
        return self._APP_IDS.get(user_input, user_input or self._APP_IDS['web'])

    @functools.cached_property
    def _client(self):
        client = None
        app_id = self._app_id
        for name, _id in self._APP_IDS.items():
            if _id == app_id:
                client = name
        if not client:
            # It's impossible; Because there can't be other ids than 3; Better to raise or Ignore?
            client = 'custom'
        return client

    @property
    def _is_web_app(self):
        return self._client == 'web'

    @property
    def _API_BASE_URL(self):
        if not self._is_web_app:
            return 'https://i.instagram.com/'
        return 'https://www.instagram.com/'

    def set_cookie(self, cookie_name, cookie_value):
        for domain in self._DOMAINS:
            self._set_cookie(domain, cookie_name, cookie_value)

    def get_cookie(self, cookie_name):
        cookie = self._get_cookies(self._BASE_URL).get(cookie_name)
        return cookie.value if cookie else None

    def _remove_auth_cookies(self):
        for domain in self._DOMAINS:
            self.cookiejar.clear(domain=domain, path='/', name=self._AUTH_COOKIE_NAME)
        return True

    @property
    def _api_headers(self):
        return {
            'X-IG-App-ID': self._app_id,
            'X-ASBD-ID': '359341',
            'X-IG-WWW-Claim': '0',
            'Origin': 'https://www.instagram.com',
            'Accept': '*/*',
        }

    @staticmethod
    def _is_login_redirect(url):
        path = urllib.parse.urlparse(url).path
        return path.startswith('/accounts/login') or path == '/'

    def _get_count(self, media, kind, *keys):
        return traverse_obj(
            media, (kind, 'count'), *((f'edge_media_{key}', 'count') for key in keys),
            expected_type=int_or_none)

    def _get_lsd(self):
        if not self._LSD_TOKEN:
            webpage = self._get_main_page()
            eqmc = self._search_json(r'<script\b[^>]*\bid="__eqmc"[^>]*>', webpage, 'eqmc JSON', None, default={})
            self._LSD_TOKEN = (
                traverse_obj(eqmc, ('l', {str}))
                or self._search_regex(r'\["LSD",\[\],\{"token":"([^"]+)"', webpage, 'LSD token'))
        return self._LSD_TOKEN

    def _get_dimension(self, name, media, webpage=None):
        return (
            traverse_obj(media, ('dimensions', name), expected_type=int_or_none)
            or int_or_none(self._html_search_meta(
                (f'og:video:{name}', f'video:{name}'), webpage or '', default=None)))

    def _get_main_page(self):
        if not self._MAIN_WEBPAGE:
            self._MAIN_WEBPAGE = self._download_webpage(self._BASE_URL, None, 'Downloading main page', impersonate=self._can_impersonate)
        return self._MAIN_WEBPAGE

    def _get_fb_dstg(self):
        if not self._DTSG:
            webpage = self._get_main_page()
            self._DTSG = self._search_regex(
                [
                    r'\bdtsg"\s*:\s*{\s*"token":\s*["\']([^"\']+)["\']',
                    r'\b(?:DTSGInitData|DTSGInitialData)",.+?"token":\s*"([^"]+)"',
                    r'"f":\s*"(\w+:\d+:\d+[^"]*)"',
                ],
                webpage,
                'Fb Dtsg',
                None,
            )
        return self._DTSG

    def _get_csrf(self):
        webpage = self._get_main_page()
        csrf_token = self.get_cookie('csrf')
        if not csrf_token:
            csrf_token = self._search_regex(r'\bcsrf_token["\']\s*:\s*["\']([^"\']+)["\']', webpage, 'csrf token', None)
        return csrf_token

    def _extract_site_data(self):
        if not self._SiteDATA:
            webpage = self._get_main_page()
            site_data = self._search_json(
                r'SiteData"?,?\s*\[\s*\],\s*',
                webpage,
                'Site Data',
                None,
                end_pattern=r',?',
            )
            self._SiteDATA = traverse_obj(site_data, {
                '__spin_r': '__spin_r',
                '__spin_b': '__spin_b',
                '__spin_t': '__spin_t',
                'hsi': 'hsi',
                '__rev': 'client_revision',
                '__hs': 'haste_session',
                '__comet_req': 'comet_env',
            })
        return self._SiteDATA

    def _generate_web_client_telementary(self):
        webpage = self._get_main_page()
        possible_ids = list('123456789abcdefghijklmnopqrstuvwxyz')
        session_id = ''.join(
            encode_base_n(int(random.random() * (36 ** 6)), 36).zfill(6)
            for _ in range(3)
        )
        return filter_dict({
            'av': self._search_regex(r'(?:qeid|actorID)\\?["\']\s*\\?:\s*\\?["\'](\d{9,})\\?["\']', webpage, 'actor ID', 0),
            '__d': 'www',
            '__user': 0,
            '__a': 1,
            '__req': random.choice(possible_ids),
            '__s': session_id,
            '__ccg': 'GOOD',
            'dpr': random.choice(list('123456789')),
            'fb_dtsg': self._get_fb_dstg(),
            'lsd': self._get_lsd(),
            'fb_api_caller_class': 'RelayModern',
            '__comet_req': random.choice(list('123456789')),
            '__crn': 'comet.igweb.PolarisFeedRoute',
            'server_timestamps': True,
            **self._extract_site_data(),
            '__dyn': ''.join([str(random.choice(list(_ENCODING_CHARS))) for _ in range(240)]),
            '__csr': ''.join([str(random.choice(list(_ENCODING_CHARS))) for _ in range(410)]),
            '__hsdp': ''.join([str(random.choice(list(_ENCODING_CHARS))) for _ in range(220)]),
            '__hblp': ''.join([str(random.choice(list(_ENCODING_CHARS))) for _ in range(280)]),
            '__sjsp': ''.join([str(random.choice(list(_ENCODING_CHARS))) for _ in range(50)]),
        })

    @staticmethod
    def _generate_internal_client_telementary():
        return filter_dict({
            # Can change with instagram update
            'x-bloks-version-id': 'd96f8dc4158d4986956144f99013cee053145556d6f3a8985ca33df0f78699ea',
            'x-fb-appnetsession-nid': f'{secrets.token_hex(16)},Cell',
            'x-fb-appnetsession-sid': secrets.token_hex(16),
            'x-fb-client-ip': 'True',
            'x-fb-conn-uuid-client': secrets.token_hex(16),
            'x-ig-is-adaptive-ui': random.choice([True, False]),
            'x-ig-is-foldable': random.choice([True, False]),
            'x-ig-android-id': f'android-{secrets.token_hex(8)}',
            'x-ig-device-id': str(uuid.uuid4()),
            'x-ig-family-device-id': str(uuid.uuid4()),
            'x-fb-server-cluster': 'True',
            'x-fb-tasos-td-v2-config': 'prod_android',
            'x-fb-rmd': 'state=URL_ELIGIBLE',
        })

    def _is_video(self, data, check_data=False):
        mtype = data.get('media_type')
        is_video = True
        if mtype == 1:
            is_video = False
        if mtype == 8 and data.get('carousel_media'):
            is_video = any(self._is_video(d) for d in data.get('carousel_media'))

        if check_data:
            is_data_available = any(data.get(k) for k in ('video_versions', 'carousel_media'))
            return is_video, is_data_available
        return is_video

    def _api_routes(self, query_name):
        queries = traverse_obj(
            self._API_MAP,
            (query_name, lambda _, x: self._client in x.get('supported_clients')),
        )
        if not queries and self._API_MAP.get(query_name):
            raise ExtractorError(f'Unable to find query {query_name} for web client try using android or ios')
        if not queries:
            raise ExtractorError(f'Unable to find query {query_name}')
        return sorted(queries, key=lambda x: x.get('login_required') != self._is_logged_in)

    def _parse_graphql_error(self, data, status_code=None):
        return traverse_obj(
            data, (
                (('errors', ...), None), 'message', {str}, any,
            ),
        )

    def _call_graphql_api(
        self,
        video_id,
        fb_api_req_friendly_name,
        variables,
        doc_id,
        note=None,
        is_query=False,
        headers=None,
        **kwargs,
    ):
        endpoint = 'api/graphql'
        if is_query:
            endpoint = 'graphql/query'
        note = note or f'Downloading graphql metadata using {self._client} client'
        headers = {
            **self._api_headers,
            'x-csrftoken': self._get_csrf(),
            'x-fb-lsd': self._get_lsd(),
            **(headers or {}),
            **({'user_agent': self._USER_AGENTS[self._client]} if not self._is_web_app else {}),
            'x-ig-max-touch-points': 0,
            'Referer': self._BASE_URL,
        }
        telementary = self._generate_web_client_telementary()
        try:
            response = self._download_json(
                f'{self._API_BASE_URL}{endpoint}',
                video_id,
                data=urlencode_postdata({
                    'fb_api_req_friendly_name': fb_api_req_friendly_name,
                    'variables': json.dumps(variables, separators=(',', ':')),
                    'doc_id': doc_id,
                    **telementary,
                }),
                headers=headers,
                note=note,
                impersonate=self._can_impersonate and self._is_web_app,
                **kwargs,
            )
            if error := self._parse_graphql_error(response):
                raise ExtractorError(error)
            return response
        except ExtractorError as e:
            if isinstance(e.cause, HTTPError):
                error = self._parse_graphql_error(
                    self._parse_json(e.cause.response.read(), video_id, fatal=False, errnote=False), video_id,
                ) or f'Unkown error occured with status: {e.cause.status}'
                # Rate limit is hit because logged cookies are not provided only for web client.
                if e.cause.status == 429 or any(c in error.lower() for c in ('limit exceeded', 'login')):
                    self.raise_login_required()
                raise ExtractorError(error)
            raise

    def _make_internal_auth_headers(self):
        if self._is_logged_in:
            session_id = self.get_cookie(self._AUTH_COOKIE_NAME)
            encoded_auth = base64.urlsafe_b64encode(json.dumps({
                'ds_user_id': self.get_cookie('ds_user_id') or session_id[:11],
                'sessionid': session_id,
            }).encode()).decode()
            return {
                'Authorization': f'Bearer IGT:2:{encoded_auth}',
            }
        return {}

    def _call_internal_api(
        self,
        video_id,
        endpoint,
        headers=None,
        note=None,
        **kwargs,
    ):
        headers = {
            **self._generate_internal_client_telementary(),
            **self._api_headers,
            **self._make_internal_auth_headers(),
            **({'user-agent': self._USER_AGENTS[self._client]} if not self._is_web_app else {}),
            **(headers or {}),
        }
        note = note or f'Downloading internal metadata using {self._client} client'
        try:
            return self._download_json(
                f'{self._API_BASE_URL}api/v1/{endpoint}',
                video_id=video_id,
                note=note,
                headers=headers,
                **kwargs,
            )
        except ExtractorError as e:
            if isinstance(e.cause, HTTPError):
                error = traverse_obj(
                    self._parse_json(e.cause.response.read().decode(), video_id, fatal=False, errnote=False),
                    'error_title', expected_type=str, default=f'Unkown error occured with status: {e.cause.status}',
                )
                if any(x in error.lower() for x in ('logged out', 'login')):
                    if self._is_logged_in:
                        self.report_warning('The provided Instagram account cookies are no longer valid')
                        # XXX: With curl-cffi, the error response may not invalidate the cookie in our jar
                        self._remove_auth_cookies()
                        # Re-initialize to set lsd token for logged-out extraction
                        self._real_initialize()
                    self.raise_login_required()
                elif 'limit' in error.lower() or e.cause.status == 429:
                    raise ExtractorError('Rate limit reached try again later', expected=True)
                raise ExtractorError(error)
            raise

    def _call_api(self, video_id, query_name, cursor=None, api_kwargs=None, resolver_kwargs=None, route=None, return_route=False, route_filter=None):
        api_kwargs = api_kwargs or {}
        resolver_kwargs = resolver_kwargs or {}
        _err = None
        _require_login = False
        unkown_route = False

        routes = (route, ) if route else self._api_routes(query_name)
        for _route in routes:
            if _route['login_required'] and not self._is_logged_in:
                _require_login = True
                continue
            _route = {
                key: (
                    value(
                        video_id=video_id, cursor=cursor, **resolver_kwargs,
                    ) if callable(value) else value
                ) for key, value in _route.items()
            }
            route_id = traverse_obj(_route, 'doc_id', 'endpoint')
            if route_filter and route_id != route_filter:
                unkown_route = True
                continue
            graphql_kwargs = traverse_obj(_route, {
                'variables': 'variables',
                'doc_id': 'doc_id',
                'fb_api_req_friendly_name': 'friendly_name',
                'is_query': 'is_query',
            })
            internal_kwargs = traverse_obj(_route, {
                'endpoint': 'endpoint',
                'query': 'params',
            })
            try:
                if _route.get('doc_id'):
                    info = self._call_graphql_api(video_id, **{**graphql_kwargs, **api_kwargs})
                else:
                    info = self._call_internal_api(video_id, **{**internal_kwargs, **api_kwargs})
                data_keys = _route.get('data_keys')
                if info and data_keys and not return_route:
                    info = traverse_obj(info, data_keys)
                return (info, _route) if return_route else info
            except ExtractorError as e:
                _err = e
                continue
        if _err:
            raise ExtractorError(str(_err), cause=_err.cause)
        if unkown_route:
            # TODO: Add better error handling
            raise ExtractorError('Invalid route (May be invalid cursor)', expected=True)
        if _require_login:
            self.raise_login_required()

    # I think this can break comments, etc. Compelx and buggy feature. Can be removed.
    # Made for profile/tags IE.
    def _decode_pagination_state(self, token):
        return json.loads(base64.urlsafe_b64decode(token).decode())

    def _encode_pagination_state(self, data):
        return base64.urlsafe_b64encode(json.dumps(data, separators=(',', ':')).encode()).decode()

    def _pagination(self, video_id, query_name, return_response=False, **kwargs):
        cursor = None
        route = None
        route_id = None

        # Need to add error handling when garbage provided
        if _user_cursor := self._configuration_arg('cursor', [None], ie_key=self.ie_key(), casesense=True)[0]:
            query_name, route_id, cursor = self._decode_pagination_state(_user_cursor)

        for page_num in itertools.count(1):
            note = f'Downloading page {page_num}'
            if cursor:
                note += f' with cursor {cursor}'
            try:
                response, route = self._call_api(
                    video_id,
                    query_name,
                    cursor,
                    route=route,
                    return_route=True,
                    api_kwargs={'note': note},
                    route_filter=route_id,
                    **kwargs,
                )
            except ExtractorError as e:
                if cursor:
                    route_id = traverse_obj(route, 'doc_id', 'endpoint')
                    token = self._encode_pagination_state([query_name, route_id, cursor])
                    raise ExtractorError(f'if you want to resume add --extractor-args:{self.ie_key()}:cursor={token}; Error: {e}')
                raise

            data_keys = route.get('data_keys')
            real_response = traverse_obj(response, data_keys)

            if return_response:
                yield real_response
            else:
                yield from self._node_iterate(real_response)
            _cursor = traverse_obj(response, route['cursor_keys'])
            if not _cursor or cursor == _cursor:
                break
            cursor = _cursor

    @staticmethod
    def _get_video_id(data):
        return traverse_obj(data,
                            ('id', {lambda x: x.split('_')[0]}, {_pk_to_id}, {str}),
                            ('pk', {_pk_to_id}, {str}),
                            ('code', {str}),
                            )

    def _node_iterate(self, nodes):
        for idx, node in enumerate(nodes, start=1):
            if not self._is_video(node):
                continue
            yield self._extract_product(node, title_suffix=idx, fatal=False)

    def _extract_nodes(self, nodes, is_direct=False):
        for idx, node in enumerate(nodes, start=1):
            if node.get('__typename') != 'GraphVideo' and node.get('is_video') is not True:
                continue

            video_id = node.get('shortcode')

            if is_direct:
                info = {
                    'id': video_id or node['id'],
                    'url': node.get('video_url'),
                    'width': self._get_dimension('width', node),
                    'height': self._get_dimension('height', node),
                    'http_headers': {
                        'Referer': 'https://www.instagram.com/',
                    },
                }
            elif not video_id:
                continue
            else:
                info = {
                    '_type': 'url',
                    'ie_key': 'Instagram',
                    'id': video_id,
                    'url': f'https://instagram.com/p/{video_id}',
                }

            yield {
                **info,
                'title': node.get('title') or (f'Video {idx}' if is_direct else None),
                'description': traverse_obj(
                    node, ('edge_media_to_caption', 'edges', 0, 'node', 'text'), expected_type=str),
                'thumbnail': traverse_obj(
                    node, 'display_url', 'thumbnail_src', 'display_src', expected_type=url_or_none),
                'duration': float_or_none(node.get('video_duration')),
                'timestamp': int_or_none(node.get('taken_at_timestamp')),
                'view_count': int_or_none(node.get('video_view_count')),
                'comment_count': self._get_count(node, 'comments', 'preview_comment', 'to_comment', 'to_parent_comment'),
                'like_count': self._get_count(node, 'likes', 'preview_like'),
            }

    def _extract_product_media(self, product_media, fatal=True):
        if not self._is_video(product_media):
            if fatal:
                self.raise_no_formats('There is no video in this post', expected=True)
            return
        video_id = self._get_video_id(product_media)

        formats = traverse_obj(product_media, ('video_versions', lambda _, v: url_or_none(v['url']), {
            'url': 'url',
            'format_id': (('id', {str}), ('type', {int}, {str_or_none}), any),
            'width': ('width', {int_or_none}),
            'height': ('height', {int_or_none}),
        }))
        format_info = traverse_obj(product_media, {
            'vcodec': ('video_codec', {str}),
            'acodec': ('has_audio', {bool}, {lambda x: 'none' if x is False else None}),
        })
        for f in formats:
            f.update(format_info)

        dash = traverse_obj(product_media, ('video_dash_manifest', {str}))
        if dash:
            formats.extend(self._parse_mpd_formats(self._parse_xml(dash, video_id), mpd_id='dash'))

        return {
            'id': video_id,
            'formats': formats,
            'duration': traverse_obj(product_media, ('video_duration', {float_or_none})),
            'thumbnails': list(reversed(traverse_obj(product_media, (
                'image_versions2', 'candidates',
                lambda _, v: url_or_none(v['url']), {
                    'url': 'url',
                    'width': ('width', {int}),
                    'height': 'height',
                },
            )))),
        }

    def _extract_product(self, product_info, video_id=None, get_comments=True, title_suffix=None, fatal=True):
        if isinstance(product_info, list):
            product_info = product_info[0]

        video_id = video_id or self._get_video_id(product_info)
        is_video, is_data = self._is_video(product_info, True)
        if not is_video:
            if fatal:
                self.raise_no_formats('There is no video in this post', expected=True)
            return
        if is_video and not is_data:
            return self.url_result(f'{self._BASE_URL}p/{video_id}', InstagramIE, video_id)

        info_dict = {
            'id': video_id,
            'title': format_field(product_info, [('user', 'username', {str})], 'Video by %s', default=None),
            **traverse_obj(product_info, {
                'id': ('pk', {_pk_to_id}),
                'title': ('title', {str}),
                'description': ('caption', 'text', {str}),
                'channel': ('user', 'username', {str}),
                'uploader_id': ('user', 'pk', {str_or_none}),
                'uploader': ('user', 'full_name', {str}),
                'timestamp': ('taken_at', {int_or_none}),
                'view_count': ('view_count', {int_or_none}),
                'like_count': ('like_count', {int_or_none}),
                'comment_count': ('comment_count', {int_or_none}),
            }),
            'http_headers': {
                'Referer': 'https://www.instagram.com/',
            },
        }
        if title_suffix:
            title = info_dict['title']
            info_dict.update({
                'title': f'{title} {title_suffix}',
            })

        if carousel_media := traverse_obj(product_info, ('carousel_media', ..., {dict})):
            comments = None
            if get_comments and self.get_param('getcomments'):
                comments = self._get_comments(info_dict.get('id'))

            return {
                '_type': 'playlist',
                **info_dict,
                'title': format_field(info_dict, 'channel', 'Post by %s', default=None),
                'extractor': self.IE_NAME,
                'extractor_key': self.ie_key(),
                'entries': [{
                    **info_dict,
                    **self._extract_product_media(product_media, fatal=fatal),
                    'comments': comments,
                } for product_media in carousel_media],
            }

        return {
            **info_dict,
            **self._extract_product_media(product_info, fatal),
            '__post_extractor': self.extract_comments(info_dict.get('id')) if get_comments else None,
        }

    @staticmethod
    def _parse_comments(data, keys=None):
        for comment_dict in data if not keys else traverse_obj(data, keys, default=[]):
            yield {
                **traverse_obj(comment_dict, {
                    'id': (('id', 'pk'), {str_or_none}),
                    'text': ('text', {str}),
                    'like_count': ((('edge_liked_by', 'count'), 'comment_like_count'), {int_or_none}),
                    'timestamp': (('created_at'), {int_or_none}),
                }, get_all=False),
                **traverse_obj(comment_dict, (('owner', 'user'), {
                    'author': ('username', {str_or_none}),
                    'author_id': (('id', 'pk'), {int_or_none}),
                    'author_thumbnail': ('profile_pic_url', {url_or_none}),
                }), get_all=False),
            }

    def _get_comments(self, video_id):
        for comments in self._pagination(video_id, 'comments', return_response=True):
            yield from self._parse_comments(comments)

    def _username_to_id(self, username, webpage=None):
        webpage = webpage or self._download_webpage(
            f'{self._BASE_URL}{username}',
            username,
            impersonate=self._can_impersonate,
        )
        user_id = traverse_obj(
            re.findall(r'"user":\s*({.+?},(?:.+?}))?,?', webpage),
            (..., {json.loads}, ('user_id', 'instagram_pk'), {str}, any))
        if not user_id:
            user_id = self._search_regex(r'"(?:id|pk|reel_ids_arr|profile_id|container_id)"\s*:\s*\[?\s*"(\d{9,12})"', webpage, 'User id', default=None)
        if not user_id:
            user_id = self._call_api(username, 'user_id')
        if not user_id:
            raise ExtractorError(f'Unable to extract user id for {username}')
        return user_id


class InstagramIOSIE(InfoExtractor):
    IE_DESC = 'IOS instagram:// URL'
    _VALID_URL = r'instagram://media\?id=(?P<id>[\d_]+)'
    _TESTS = [{
        'url': 'instagram://media?id=482584233761418119',
        'md5': '0d2da106a9d2631273e192b372806516',
        'info_dict': {
            'id': 'aye83DjauH',
            'ext': 'mp4',
            'title': 'Video by naomipq',
            'description': 'md5:1f17f0ab29bd6fe2bfad705f58de3cb8',
            'thumbnail': r're:^https?://.*\.jpg',
            'duration': 0,
            'timestamp': 1371748545,
            'upload_date': '20130620',
            'uploader_id': 'naomipq',
            'uploader': 'B E A U T Y  F O R  A S H E S',
            'like_count': int,
            'comment_count': int,
            'comments': list,
        },
        'add_ie': ['Instagram'],
    }]

    def _real_extract(self, url):
        video_id = _pk_to_id(self._match_id(url))
        return self.url_result(f'http://instagram.com/tv/{video_id}', InstagramIE, video_id)


class InstagramIE(InstagramBaseIE):
    _VALID_URL = r'(?P<url>https?://(?:www\.)?instagram\.com(?:/(?!share/)[^/?#]+)?/(?:p|tv|reels?(?!/audio/))/(?P<id>[^/?#&]+))'
    _EMBED_REGEX = [r'<iframe[^>]+src=(["\'])(?P<url>(?:https?:)?//(?:www\.)?instagram\.com/p/[^/]+/embed.*?)\1']
    _TESTS = [{
        'url': 'https://instagram.com/p/aye83DjauH/?foo=bar#abc',
        'md5': '0d2da106a9d2631273e192b372806516',
        'info_dict': {
            'id': 'aye83DjauH',
            'ext': 'mp4',
            'title': 'Video by naomipq',
            'description': 'md5:1f17f0ab29bd6fe2bfad705f58de3cb8',
            'thumbnail': r're:^https?://.*\.jpg',
            'duration': 8.747,
            'timestamp': 1371748545,
            'upload_date': '20130620',
            'uploader_id': '2815873',
            'uploader': 'B E A U T Y  F O R  A S H E S',
            'channel': 'naomipq',
            'like_count': int,
            'comment_count': int,
            'comments': list,
        },
        'expected_warnings': [
            'General metadata extraction failed',
            'Main webpage is locked behind the login page',
        ],
    }, {
        # reel
        'url': 'https://www.instagram.com/reel/Chunk8-jurw/',
        'md5': 'f6d8277f74515fa3ff9f5791426e42b1',
        'info_dict': {
            'id': 'Chunk8-jurw',
            'ext': 'mp4',
            'title': 'Video by instagram',
            'description': 'md5:c9cde483606ed6f80fbe9283a6a2b290',
            'thumbnail': r're:^https?://.*\.jpg',
            'duration': 5.016,
            'timestamp': 1661529231,
            'upload_date': '20220826',
            'uploader_id': '25025320',
            'uploader': 'Instagram',
            'channel': 'instagram',
            'like_count': int,
            'comment_count': int,
            'comments': list,
        },
        'expected_warnings': [
            'General metadata extraction failed',
            'Main webpage is locked behind the login page',
        ],
    }, {
        # multi video post
        'url': 'https://www.instagram.com/p/BQ0eAlwhDrw/',
        'playlist': [{
            'info_dict': {
                'id': 'BQ0dSaohpPW',
                'ext': 'mp4',
                'title': 'Video 1',
                'thumbnail': r're:^https?://.*\.jpg',
                'view_count': int,
            },
        }, {
            'info_dict': {
                'id': 'BQ0dTpOhuHT',
                'ext': 'mp4',
                'title': 'Video 2',
                'thumbnail': r're:^https?://.*\.jpg',
                'view_count': int,
            },
        }, {
            'info_dict': {
                'id': 'BQ0dT7RBFeF',
                'ext': 'mp4',
                'title': 'Video 3',
                'thumbnail': r're:^https?://.*\.jpg',
                'view_count': int,
            },
        }],
        'info_dict': {
            'id': 'BQ0eAlwhDrw',
            'title': 'Post by instagram',
            'description': 'md5:0f9203fc6a2ce4d228da5754bcf54957',
        },
        'expected_warnings': [
            'General metadata extraction failed',
            'Main webpage is locked behind the login page',
        ],
    }, {
        # IGTV
        'url': 'https://www.instagram.com/tv/BkfuX9UB-eK/',
        'info_dict': {
            'id': 'BkfuX9UB-eK',
            'ext': 'mp4',
            'title': 'Fingerboarding Tricks with @cass.fb',
            'thumbnail': r're:^https?://.*\.jpg',
            'duration': 53.83,
            'timestamp': 1530032919,
            'upload_date': '20180626',
            'uploader_id': '25025320',
            'uploader': 'Instagram',
            'channel': 'instagram',
            'like_count': int,
            'comment_count': int,
            'comments': list,
            'description': 'Meet Cass Hirst (@cass.fb), a fingerboarding pro who can perform tiny ollies and kickflips while blindfolded.',
        },
        'expected_warnings': [
            'General metadata extraction failed',
            'Main webpage is locked behind the login page',
        ],
    }, {
        'url': 'https://instagram.com/p/-Cmh1cukG2/',
        'only_matching': True,
    }, {
        'url': 'http://instagram.com/p/9o6LshA7zy/embed/',
        'only_matching': True,
    }, {
        'url': 'https://www.instagram.com/tv/aye83DjauH/',
        'only_matching': True,
    }, {
        'url': 'https://www.instagram.com/reel/CDUMkliABpa/',
        'only_matching': True,
    }, {
        'url': 'https://www.instagram.com/marvelskies.fc/reel/CWqAgUZgCku/',
        'only_matching': True,
    }, {
        'url': 'https://www.instagram.com/reels/Cop84x6u7CP/',
        'only_matching': True,
    }]

    @classmethod
    def _extract_embed_urls(cls, url, webpage):
        res = tuple(super()._extract_embed_urls(url, webpage))
        if res:
            return res

        mobj = re.search(r'<a[^>]+href=([\'"])(?P<link>[^\'"]+)\1',
                         get_element_by_attribute('class', 'instagram-media', webpage) or '')
        if mobj:
            return [mobj.group('link')]

    def _real_extract(self, url):
        video_id, url = self._match_valid_url(url).group('id', 'url')

        media = self._call_api(video_id, 'reel')
        product_info = traverse_obj(media, ('if_not_gated_logged_out', {dict}), ({lambda x: x if x['id'] else None}, {dict}))

        if not product_info:
            api_check = self._call_internal_api(
                video_id, 'web/get_ruling_for_content/',
                note='Checking post accessibility', errnote=False, fatal=False,
                query={'content_type': 'MEDIA', 'target_id': _id_to_pk(video_id)}) or {}
            error = join_nonempty('title', 'description', delim=': ', from_dict=api_check)
            if 'Restricted Video' in error:
                self.raise_login_required(error)
            elif error:
                raise ExtractorError(error, expected=True)
            elif len(video_id) > 28:
                # It's a private post (video_id == shortcode + 28 extra characters)
                # Only raise after getting empty response; sometimes "long"-shortcode posts are public
                self.raise_login_required(
                    'This content is only available for registered users who follow this account')

            webpage, urlh = self._download_webpage_handle(
                f'https://www.instagram.com/p/{video_id}', video_id, impersonate=self._can_impersonate)
            if self._is_login_redirect(urlh.url):
                self.raise_login_required(
                    'The webpage request was redirected to the login page. '
                    'You have exceeded the rate-limit for accessing posts anonymously')

            media = traverse_obj(webpage, (
                {self._SJS_RE.findall}, ..., {json.loads},
                'require', ..., ..., ..., '__bbox', 'require',
                lambda _, v: v[0] == 'RelayPrefetchedStreamCache', ...,
                lambda _, v: v['__bbox']['result']['data']['xig_polaris_media'],
                '__bbox', 'result', 'data', 'xig_polaris_media', {dict}, any))
            product_info = traverse_obj(media, ('if_not_gated_logged_out', {dict}))

        if not product_info:
            raise ExtractorError(
                'Instagram sent an empty media response. Check if this post is accessible in your '
                f'browser without being logged-in. If it is not, then u{self._login_hint()[1:]}. '
                'Otherwise, if the post is accessible in browser without being logged-in'
                f'{bug_reports_message(before=",")}', expected=True)

        info_dict = self._extract_product(product_info, video_id=video_id, get_comments=self._is_logged_in)
        is_playlist = info_dict.get('_type') == 'playlist'
        if not is_playlist and not info_dict.get('formats'):
            self.raise_no_formats('There is no video in this post', expected=True)

        comments = list(self._parse_comments(media, ('comments_connection', 'edges', lambda _, v: v['node']['text'], 'node')))
        if is_playlist:
            for entry in info_dict['entries']:
                entry['comments'] = comments
        else:
            info_dict['comments'] = comments

        return info_dict


class InstagramPlaylistBaseIE(InstagramBaseIE):

    def _real_extract(self, url):
        username = self._match_id(url)
        return self.playlist_result(
            entries=self._pagination(username, self._QUERY_NAME),
            playlist_id=username,
            playlist_title=username,
        )


class InstagramUserIE(InstagramPlaylistBaseIE):
    _VALID_URL = r'https?://(?:www\.)?instagram\.com/(?P<id>[^/]{2,})/?(?:$|[?#])'
    IE_DESC = 'Instagram user profile'
    IE_NAME = 'instagram:user'
    _TESTS = [{
        'url': 'https://instagram.com/porsche',
        'info_dict': {
            'id': 'porsche',
            'title': 'porsche',
        },
        'playlist_count': 5,
        'params': {
            'extract_flat': True,
            'skip_download': True,
            'playlistend': 5,
        },
    }]
    _QUERY_NAME = 'user'


class InstagramTagIE(InstagramPlaylistBaseIE):
    _VALID_URL = r'https?://(?:www\.)?instagram\.com/explore/tags/(?P<id>[^/]+)'
    IE_DESC = 'Instagram hashtag search URLs'
    IE_NAME = 'instagram:tag'
    _TESTS = [{
        'url': 'https://instagram.com/explore/tags/lolcats',
        'info_dict': {
            'id': 'lolcats',
            'title': 'lolcats',
        },
        'playlist_count': 50,
        'params': {
            'extract_flat': True,
            'skip_download': True,
            'playlistend': 50,
        },
    }]
    _QUERY_NAME = 'tags'


class InstagramStoryIE(InstagramBaseIE):
    _VALID_URL = r'https?://(?:www\.)?instagram\.com/stories/(?P<user>[^/?#]+)(?:/(?P<id>\d+))?'
    IE_NAME = 'instagram:story'

    _TESTS = [{
        'url': 'https://www.instagram.com/stories/highlights/18090946048123978/',
        'info_dict': {
            'id': '18090946048123978',
            'title': 'Rare',
        },
        'playlist_mincount': 50,
    }, {
        'url': 'https://www.instagram.com/stories/fruits_zipper/3570766765028588805/',
        'only_matching': True,
    }, {
        'url': 'https://www.instagram.com/stories/fruits_zipper',
        'only_matching': True,
    }]

    def _yield_relay_data(self, video_id, webpage):
        for relay in re.findall(r'data-sjs>\s*({.*?})\s*</script>', webpage):
            yield self._parse_json(relay, video_id, fatal=False)

    def _real_extract(self, url):
        username, story_id = self._match_valid_url(url).group('user', 'id')
        if username == 'highlights' and not story_id:  # story id is only mandatory for highlights
            raise ExtractorError('Input URL is missing a highlight ID', expected=True)
        if username != 'highlights' and not self._cookies_passed:
            self.raise_login_required('Story cannot be extract without authenticated cookies')  # TODO: Add better error message

        display_id = story_id or username
        story_webpage = self._download_webpage(url, display_id, impersonate=self._can_impersonate and self._is_web_app)

        user_id = None
        if username == 'highlights':
            story_info_url = f'highlight:{story_id}'
        else:
            user_id = self._username_to_id(username, story_webpage)
            if not user_id:  # user id is only mandatory for non-highlights
                raise ExtractorError('Unable to extract user id')
            story_info_url = user_id

        videos = traverse_obj(
            self._yield_relay_data(display_id, story_webpage), (
                ..., 'require', ..., ..., ..., '__bbox',
                'require', ..., ..., ..., '__bbox',
                'result', 'data',
                lambda x, _: x.startswith('xdt_api__v1'),
                ('reels_media', 'edges'),
                # we need to use .get else break on first.
                lambda _, v: v.get('items') or (v.get('id') or '') == user_id or story_id in v['node']['id'],
                ('node', None), any),
        )
        if not videos:
            videos = self._call_api(story_info_url, 'story')
        if not videos:
            self.raise_login_required('You need to log in to access this content')

        user_info = traverse_obj(videos, (user_id, 'user', {dict})) or {}
        full_name = traverse_obj(videos, (f'highlight:{story_id}', 'user', 'full_name'), (user_id, 'user', 'full_name'))
        story_title = traverse_obj(videos, (f'highlight:{story_id}', 'title'))
        if not story_title:
            story_title = f'Story by {username}'

        highlights = traverse_obj(videos, ((f'highlight:{story_id}', user_id, None), 'items', ..., {dict}))
        info_data = []
        for highlight in highlights:
            highlight.setdefault('user', {}).update(user_info)  # Is 'user' key is valid in info_dict ?
            highlight_data = self._extract_product(highlight, fatal=False)
            if highlight_data and highlight_data.get('formats'):
                info_data.append({
                    'uploader': full_name,
                    'uploader_id': user_id,
                    'title': story_title,
                    **filter_dict(highlight_data),
                })
        if username != 'highlights' and story_id and not self._yes_playlist(username, story_id):
            return traverse_obj(info_data, (lambda _, v: v['id'] == _pk_to_id(story_id), any))

        return self.playlist_result(info_data, playlist_id=story_id, playlist_title=story_title)
