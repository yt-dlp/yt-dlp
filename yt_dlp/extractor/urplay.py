from .common import InfoExtractor
from ..utils import (
    ExtractorError,
    ISO639Utils,
    dict_get,
    int_or_none,
    parse_age_limit,
    try_get,
    unified_timestamp,
    url_or_none,
)
from ..utils.traversal import require, traverse_obj


class URPlayIE(InfoExtractor):
    _VALID_URL = r'https?://(?:www\.)?ur(?:play|skola)\.se/(?:program|Produkter)/(?P<id>[0-9]+)'
    _TESTS = [{
        'url': 'https://urplay.se/program/203704-ur-samtiden-livet-universum-och-rymdens-markliga-musik-om-vetenskap-kritiskt-tankande-och-motstand',
        'info_dict': {
            'id': '203704',
            'ext': 'mp4',
        },
    }]

    def _real_extract(self, url):
        video_id = self._match_id(url)
        url = url.replace('skola.se/Produkter', 'play.se/program')
        
        webpage = self._download_webpage(url, video_id)
        
        metadata = self._search_json_ld(webpage, video_id, expected_type='VideoObject')
        sources = self._download_json(f'https://media-api.urplay.se/config-streaming/v1/urplay/sources/{video_id}', video_id)
        formats, subtitles = self._extract_m3u8_formats_and_subtitles(sources['sources']['hls'], video_id, 'mp4')

        return {
            'id': video_id,
        }
