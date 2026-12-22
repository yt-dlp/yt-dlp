import json
import re

from .common import InfoExtractor
from ..utils import determine_ext, js_to_json
from ..utils.traversal import traverse_obj


class AZMedienIE(InfoExtractor):
    IE_DESC = 'AZ Medien videos'
    _VALID_URL = r'''(?x)
                    https?://
                        (?P<host>
                            www\.
                            (?:
                                telezueri\.ch|
                                telem1\.ch|
                                tvo-online\.ch
                            )
                        )/
                        .*
                        (?:/(play|segment|video)/(?P<id>\d+))
                    '''

    _TESTS = [{
        'url': 'https://www.telezueri.ch/sendungen/sonntalk/play/190131688',
        'info_dict': {
            'id': '190131688',
            'ext': 'mp4',
            'title': 'Bundesrats-Vakanzen / EU-Rahmenabkommen',
            'description': 'md5:dd9f96751ec9c35e409a698a328402f3',
            'upload_date': '20180930',
            'timestamp': 1538324400,
            'thumbnail': str,
            'duration': 1920,
        },
        'params': {
            'skip_download': True,
        },
    }, {
        'url': 'https://www.telem1.ch/sendungen/aktuell/play/184666877/segment/194840224',
        'only_matching': True,
    }]

    def _real_extract(self, url):
        video_id, host = self._match_valid_url(url).group('id', 'host')
        webpage = self._download_webpage(url, video_id)

        info = self._search_json_ld(webpage, video_id)

        query_hash = self._search_regex(
            r'"RegioTvPlaybackContext":\s*"([^"]+)', webpage, 'query hash', video_id)
        playback_id = traverse_obj(
            re.findall(r'x-data="videoPlayer\(({[^"]+})', webpage),
            (..., {js_to_json}, {json.loads}, 'playbackId'), get_all=False)

        context = self._download_json('https://api.oneplus.ch/api/pgql',
                                      video_id,
                                      query={'id': query_hash,
                                             'operationName': 'RegioTvPlaybackContext',
                                             'variables': json.dumps({'playbackId': playback_id})},
                                      headers={'Origin': f'https://{host}'},
                                      note='Fetching playback context')
        license_urls = traverse_obj(context, ('data', 'playbackContext', 'licenses', ..., 'videoUrl'))

        formats = []
        for l in set(license_urls):
            ext = determine_ext(l)
            if ext == 'm3u8':
                formats.extend(self._extract_m3u8_formats(l, video_id))
            elif ext == 'mpd':
                formats.extend(self._extract_mpd_formats(l, video_id))

        return {
            'id': video_id,
            **info,
            'formats': formats,
        }
