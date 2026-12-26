import json

from .common import InfoExtractor
from ..networking.exceptions import HTTPError
from ..utils import ExtractorError, traverse_obj, unified_timestamp, url_or_none


class URPlayIE(InfoExtractor):
    _VALID_URL = r'https?://(?:www\.)?ur(?:play|skola)\.se/(?:program|Produkter)/(?P<id>[0-9]+)'
    _GEO_COUNTRIES = ['SE']
    _GEO_BYPASS = False
    _TESTS = [{
        'url': 'https://urplay.se/program/203704-ur-samtiden-livet-universum-och-rymdens-markliga-musik-om-vetenskap-kritiskt-tankande-och-motstand',
        'info_dict': {
            'id': '203704',
            'ext': 'mp4',
            # Title uses md5 value due to special characters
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

        try:
            sources = self._download_json(
                f'https://media-api.urplay.se/config-streaming/v1/urplay/sources/{video_id}', video_id)
        except ExtractorError as e:
            if isinstance(e.cause, HTTPError) and e.cause.status == 403:
                message = traverse_obj(e.cause.response.read(), ({json.loads}, 'message', {str.lower}))
                if message and 'sweden' in message:
                    self.raise_geo_restricted(countries=self._GEO_COUNTRIES)
            raise

        formats, subtitles = self._extract_m3u8_formats_and_subtitles(sources['sources']['hls'], video_id, 'mp4')

        return {
            'id': video_id,
            'formats': formats,
            'subtitles': subtitles,
            **metadata,
        }


class URPlaySerieIE(InfoExtractor):
    _VALID_URL = r'https?://(?:www\.)?urplay\.se/serie/(?P<id>[0-9]+)'
    _GEO_COUNTRIES = ['SE']
    _GEO_BYPASS = False
    _TESTS = [
        # No Seasons
        {
            'url': 'https://urplay.se/serie/214842-ur-samtiden-vem-ar-du',
            'playlist_mincount': 4,
            'info_dict': {
                'id': '214842',
                'title': 'UR Samtiden - Vem är du?',
                'description': 'md5:75cf4fe23fb57ad8494ed58d24f5dcbb',
                'thumbnail': r're:https?://.+\.jpg(?:$|[?#])',
                'timestamp': 1573470061,
                'upload_date': '20191111',
                'modified_timestamp': 1667562023,
                'modified_date': '20221104',
            },
        },
        # No Seasons
        {
            'url': 'https://urplay.se/serie/203714-ur-samtiden-livet-universum-och-rymdens-markliga-musik',
            'playlist_mincount': 2,
            'info_dict': {
                'id': '203714',
                'title': 'UR Samtiden - Livet, universum och rymdens märkliga musik',
                'description': 'md5:3124b3528e3b8319442a0a40d4ed745b',
                'thumbnail': r're:https?://.+\.jpg(?:$|[?#])',
                'timestamp': 1511446465,
                'upload_date': '20171123',
                'modified_timestamp': 1541171056,
                'modified_date': '20181102',
            },
        },
        # Seasons
        {
            'url': 'https://urplay.se/serie/234383-studio-65',
            'playlist_mincount': 133,
            'info_dict': {
                'id': '234383',
                'title': 'Studio 65',
                'description': 'md5:3f56ee4bcac00a7530876737280f615c',
                'thumbnail': r're:https?://.+\.jpg(?:$|[?#])',
                'timestamp': 1694783468,
                'upload_date': '20230915',
                'modified_timestamp': 1723044344,
                'modified_date': '20240807',
            },
        }]

    def _real_extract(self, url):
        serie_id = self._match_id(url)
        serie = self._download_json(
            f'https://metadata.ur.se/products/{serie_id}.json', serie_id)

        _entries = []

        def _episodes(episodes):
            for episode in episodes:
                _entries.append(self.url_result(
                    # Python 3.11 doesn't allow same quotes inside f-string
                    f'https://urplay.se{episode["link"]}', URPlayIE, str(episode['id'])))

        if 'packagesuperseries' in serie['relations']:
            for season_id in serie['relations']['packagesuperseries'][0]['product']['relation_haspart']:
                _episodes(self._download_json(
                    f'https://urplay.se/api/v1/season_episodes?seriesId={season_id}', season_id)['accessibleEpisodes'])
        else:
            _episodes(self._download_json(
                f'https://urplay.se/api/v1/season_episodes?seriesId={serie_id}', serie_id)['accessibleEpisodes'])

        return self.playlist_result(_entries, serie_id,
                                    **traverse_obj(serie['product'], {
                                        'thumbnail': ('image', {url_or_none}),
                                        'description': ('description', 'sv', {str.strip}, filter),
                                        'title': ('title', 'sv', {str}),
                                        'timestamp': ('created', {unified_timestamp}),
                                        'modified_timestamp': ('modified', {unified_timestamp}),
                                    }))
