from .common import InfoExtractor
from ..utils import (
    ExtractorError,
    clean_html,
    determine_ext,
    float_or_none,
    int_or_none,
    join_nonempty,
    limit_length,
    make_archive_id,
    parse_codecs,
    parse_iso8601,
    parse_qs,
    url_or_none,
)
from ..utils.traversal import traverse_obj


class NaverIE(InfoExtractor):
    IE_NAME = 'naver'
    IE_DESC = 'NAVER'

    _SERVICE_TYPE_MAP = {
        'BLOG': 'BLOG',
        'CHZZK': 'CHZZK',
        'CLIP': 'CLIP',
        'ENTER': 'ENTER',
        'KNOWLEDGE': 'KNOWLEDGE',
        'KNOWLEDGE_PLUS': 'KNOWLEDGE_PLUS',
        'MOMENT': 'BLOG',
        'MYPLACE': 'MY_PLACE',
        'MY_PLACE': 'MY_PLACE',
        'NAVER_TV': 'NAVER_TV',
        'NEWS': 'NEWS',
        'NOW': 'NAVER_TV',
        'NTV': 'NAVER_TV',
        'SHOPPING': 'SHOPPING',
        'SHOPPINGLIVE': 'SHOPPING',
        'SPORTS': 'SPORTS',
    }
    _VALID_URL = r'https?://m\.naver\.com/shorts(?:/oembed)?/?\?(?:[^#]+&)?seedMediaId=(?P<id>[0-9A-Fa-f]+)(?:[&#]|$)'
    _TESTS = [{
        'url': 'https://m.naver.com/shorts/?seedMediaId=4B40C2B7F4BC7C7BBA5237C5E3CED1ADEAF5&serviceType=NTV',
        'info_dict': {
            'id': '4B40C2B7F4BC7C7BBA5237C5E3CED1ADEAF5',
            'ext': 'mp4',
            'title': '[9월 모의고사 해설강의][수학_김상희] 수학 A형 16~20번',
            'channel': '메가스터디, 합격불변의 법칙',
            'channel_id': 'megastudy',
            'channel_url': 'https://tv.naver.com/megastudy',
            'comment_count': int,
            'description': 'md5:1d9e71010342fa8fd5c46d410c318a00',
            'duration': 2118.38,
            'thumbnail': r're:https?://.+',
            'timestamp': 1378200754,
            'upload_date': '20130903',
            'view_count': int,
            '_old_archive_ids': ['naver 81652'],
        },
    }, {
        'url': 'https://m.naver.com/shorts/?seedMediaId=CE0E9408962520B4F6F865AF1DF3F1EC10CC&serviceType=CLIP',
        'info_dict': {
            'id': 'CE0E9408962520B4F6F865AF1DF3F1EC10CC',
            'ext': 'mp4',
            'title': 'md5:3a665864d7440a10e333aaaa5dd98db8',
            'channel': 'tvN Joy',
            'channel_id': 'tvnjoy_official',
            'channel_is_verified': True,
            'channel_url': 'https://clip.naver.com/@tvnjoy_official',
            'comment_count': int,
            'description': 'md5:70ce9e6aecf30158ad8bea043ea7a455',
            'duration': 16.235,
            'like_count': int,
            'thumbnail': r're:https?://.+',
            'timestamp': 1796305200,
            'upload_date': '20261203',
            'view_count': int,
        },
    }, {
        'url': 'https://m.naver.com/shorts/oembed/?seedMediaId=FE1E5FD05C1E06E28028BB9EAD3D6B3A7A4A&serviceType=NTV',
        'info_dict': {
            'id': 'FE1E5FD05C1E06E28028BB9EAD3D6B3A7A4A',
            'ext': 'mp4',
            'title': 'KIA-KT 풀영상',
            'channel': 'KBO리그 kt 홈경기 영상',
            'channel_id': 'ktwizvod',
            'channel_url': 'https://tv.naver.com/ktwizvod',
            'comment_count': int,
            'thumbnail': r're:https?://.+',
            'timestamp': 1619944342,
            'upload_date': '20210502',
            'view_count': int,
            '_old_archive_ids': ['naver 19961840'],
        },
    }]

    def _extract_formats(self, content, video_id):
        formats = []
        for representation in traverse_obj(content, (
            'vod', 'playback', 'MPD', ..., 'Period', ...,
            'AdaptationSet', ..., 'Representation', ..., {dict},
        )):
            codecs = traverse_obj(representation, ('@codecs', {parse_codecs})) or {}
            source_url = traverse_obj(representation, ('BaseURL', 0, {url_or_none}))
            ext = determine_ext(source_url)
            if ext in ('mp4', 'm4v', 'm4a'):
                prefix, protocol = 'http', None
                ext = 'mp4' if ext == 'm4v' else ext
            elif source_url := traverse_obj(representation, (
                '@nvod:m3u', {url_or_none},
            )):
                prefix, protocol = 'hls', 'm3u8_native'
                ext = 'm4a' if codecs.get('vcodec') == 'none' else 'mp4'
            else:
                self.report_warning(
                    'Skipping formats with missing or unsupported URLs', video_id, only_once=True)
                continue

            formats.append({
                'ext': ext,
                'format_id': join_nonempty(prefix, representation.get('@id')),
                'protocol': protocol,
                'url': source_url,
                **codecs,
                **traverse_obj(representation, {
                    'asr': ('@audioSamplingRate', {int_or_none}),
                    'fps': ('@frameRate', {float_or_none}),
                    'height': ('@height', {int_or_none}),
                    'tbr': ('@bandwidth', {float_or_none(scale=1000)}),
                    'width': ('@width', {int_or_none}),
                }),
            })
        self._remove_duplicate_formats(formats)

        return formats

    def _real_extract(self, url):
        video_id = self._match_id(url)
        query = parse_qs(url)
        service_type = traverse_obj(query, ('serviceType', -1, {self._SERVICE_TYPE_MAP.get}))
        if not service_type:
            raise ExtractorError(
                'Missing or unsupported serviceType', expected='serviceType' not in query)

        card = self._download_json(
            'https://creatorhub-api.naver.com/api/v9.0/clipviewer/card', video_id, query={
                'seedMediaId': video_id,
                'serviceType': service_type,
            })
        content = traverse_obj(card, ('body', 'card', 'content', {dict}))
        if error := traverse_obj(content, ('error', {dict})):
            err_code = traverse_obj(error, ('errorCode', {str}))
            err_msg = traverse_obj(error, ('errorTitle', {clean_html}))
            if err_code or err_msg:
                raise ExtractorError(join_nonempty(err_code, err_msg, delim=': '))

        return {
            'id': video_id,
            'formats': self._extract_formats(content, video_id),
            **traverse_obj(content, {
                'title': (('title', 'description'), {clean_html}, filter, {limit_length(length=72)}, any),
                'channel_is_verified': ('profile', 'official', {bool}),
                'description': ('description', {str.strip}, filter),
                'duration': ('videoQuality', 'duration', {float_or_none}),
                'thumbnail': ('thumbnailImageUrl', {url_or_none}),
                'timestamp': ('publishedTime', {parse_iso8601}),
                'view_count': ('count', {int_or_none}),
                '_old_archive_ids': (
                    {lambda x: x if x.get('serviceType') == 'NTV' else None},
                    'contentId', {str}, filter, {lambda x: [make_archive_id(self, x)]}),
            }),
            **traverse_obj(content, ('channel', {
                'channel': ('channelName', {clean_html}, filter),
                'channel_id': ('channelId', {str}, filter),
                'channel_url': ('homePcUrl', {url_or_none}),
            })),
            **traverse_obj(content, ('interaction', {
                'comment_count': ('comment', 'count', {int_or_none}),
                'like_count': ('like', 'reactions', lambda _, v: v['reactionType'] == 'like', 'count', {int_or_none}, any),
            })),
            **traverse_obj(content, ('profile', {
                'channel': ('nickname', {clean_html}, filter),
                'channel_id': ('clipId', {str}, filter),
                'channel_url': ('endUrl', {url_or_none}),
            })),
        }
