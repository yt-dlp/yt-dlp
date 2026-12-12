from .common import InfoExtractor
from ..utils import ExtractorError, GeoRestrictedError
from ..utils.traversal import traverse_obj


class URPlayIE(InfoExtractor):
    _VALID_URL = r'https?://(?:www\.)?ur(?:play|skola)\.se/(?:program|Produkter)/(?P<id>[0-9]+)'
    _TESTS = [
        # Title may use md5 self._search_json_ld return value due to special characters
        {
            'url': 'https://urplay.se/program/203704-ur-samtiden-livet-universum-och-rymdens-markliga-musik-om-vetenskap-kritiskt-tankande-och-motstand',
            'info_dict': {
                'id': '203704',
                'ext': 'mp4',
                'title': 'md5:43a2f1df83b8b597b26a5f3d46d540e1',
                'description': 'md5:5344508a52aa78c1ced6c1b8b9e44e9a',
                'duration': 2269,
                'thumbnail': r're:^https?://.*\.(?:png|jpg)',
                'timestamp': 1513292400,
                'upload_date': '20171214',
            }, 'params': {'skip_download': 'm3u8'},
        }, {
            'url': 'https://urplay.se/program/222967-en-foralders-dagbok-mitt-barn-skadar-sig-sjalv',
            'info_dict': {
                'id': '222967',
                'ext': 'mp4',
                'title': 'En förälders dagbok : Mitt barn skadar sig själv',
                'description': 'md5:9f771eef03a732a213b367b52fe826ca',
                'duration': 1740,
                'thumbnail': r're:^https?://.*\.(?:png|jpg)',
                'timestamp': 1629676800,
                'upload_date': '20210823',
            }, 'params': {'skip_download': 'm3u8'},
        }, {
            'url': 'https://urskola.se/Produkter/190031-Tripp-Trapp-Trad-Sovkudde',
            'info_dict': {
                'id': '190031',
                'ext': 'mp4',
                'title': 'Tripp, Trapp, Träd : Sovkudde',
                'description': 'md5:b86bffdae04a7e9379d1d7e5947df1d1',
                'duration': 865,
                'thumbnail': r're:^https?://.*\.(?:png|jpg)',
                'timestamp': 1440086400,
                'upload_date': '20150820',
            }, 'params': {'skip_download': 'm3u8'},
        }, {
            'url': 'https://urplay.se/program/242932-vulkanernas-krafter-fran-kraftfull-till-forgorande',
            'info_dict': {
                'id': '242932',
                'ext': 'mp4',
                'title': 'Vulkanernas krafter : Från kraftfull till förgörande',
                'description': 'md5:742bb87048e7d5a7f209d28f9bb70ab1',
                'duration': 2613,
                'thumbnail': r're:^https?://.*\.(?:png|jpg)',
                'timestamp': 1763514000,
                'upload_date': '20251119',
            }, 'params': {'skip_download': 'm3u8'},
        }]

    def _real_extract(self, url):
        video_id = self._match_id(url)
        url = url.replace('skola.se/Produkter', 'play.se/program')

        webpage = self._download_webpage(url, video_id, fatal=False) or ''
        metadata = self._search_json_ld(webpage, video_id, expected_type='VideoObject', fatal=False)

        sources, handle = self._download_json_handle(f'https://media-api.urplay.se/config-streaming/v1/urplay/sources/{video_id}', video_id, expected_status=403)
        if handle.status == 403:
            message = traverse_obj(sources, 'message', {str}) or ''
            if 'sweden' in message:
                raise GeoRestrictedError(msg='This video is restricted', countries=['SE'])
            # Python 3.11 doesn't allow the same outer quotes in f-strings, note to change once yt-dlp no longer supports Python 3.11
            raise ExtractorError(msg=f'Error: {message or "403 (Forbidden)"}')

        formats, subtitles = self._extract_m3u8_formats_and_subtitles(sources['sources']['hls'], video_id, 'mp4')

        return {
            'id': video_id,
            'formats': formats,
            'subtitles': subtitles,
            **metadata,
        }
