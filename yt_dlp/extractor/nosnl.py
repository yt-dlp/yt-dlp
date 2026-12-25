from .common import InfoExtractor
from ..utils import int_or_none, parse_iso8601, traverse_obj, url_or_none


class NOSNLArticleIE(InfoExtractor):
    _VALID_URL = r'https?://nos\.nl/(?:[\w-]+/)?(?:(?P<type>video)|[\w-]+)/(?P<id>\d+)-[\w-]+'
    _TESTS = [
        {
            # VideoElement
            'url': 'https://nos.nl/nieuwsuur/artikel/2440353-verzakking-door-droogte-dreigt-tot-een-miljoen-kwetsbare-huizen',
            'info_dict': {
                'id': '2440353',
                'description': 'md5:59f5e3bd5483803270c4bb486b2c9e72',
                'title': 'Verzakking door droogte dreigt: \'Tot een miljoen kwetsbare huizen\'',
                'thumbnail': r're:https?://.+\.webp(?:$|[?#])',
                'categories': ['Binnenland'],
                'modified_timestamp': 1660366801,
                'modified_date': '20220813',
                'tags': ['verzakking', 'droogte', 'huizen'],
                'timestamp': 1660366801,
                'upload_date': '20220813',
            },
            'playlist_count': 1,
            'playlist': [
                {
                    'info_dict': {
                        'id': '55779458',
                        'ext': 'mp4',
                        'title': '\'We hebben een huis vol met scheuren\'',
                        'thumbnail': r're:https?://.+\.webp(?:$|[?#])',
                        'duration': 95,
                    },
                },
            ],
        }, {
            # Multiple VideoElement
            'url': 'https://nos.nl/artikel/2440409-vannacht-sliepen-weer-enkele-honderden-asielzoekers-in-ter-apel-buiten',
            'info_dict': {
                'id': '2440409',
                'title': 'Vannacht sliepen weer enkele honderden asielzoekers in Ter Apel buiten',
                'description': 'md5:72b1e1674d798460e79d78fa37e9f56d',
                'tags': ['aanmeldcentrum', 'Centraal Orgaan opvang asielzoekers', 'COA', 'Ter Apel'],
                'modified_timestamp': 1660452773,
                'modified_date': '20220814',
                'upload_date': '20220813',
                'thumbnail': r're:https?://.+\.webp(?:$|[?#])',
                'timestamp': 1660401384,
                'categories': ['Binnenland', 'Regionaal nieuws'],
            },
            'playlist_count': 2,
            'playlist': [
                {
                    'info_dict': {
                        'id': '55756460',
                        'ext': 'mp4',
                        'title': 'Honderden asielzoekers sliepen weer buiten in Ter Apel',
                        'thumbnail': r're:https?://.+\.webp(?:$|[?#])',
                        'duration': 32,
                    },
                }, {
                    'info_dict': {
                        'id': '55756461',
                        'ext': 'mp4',
                        'title': 'Waarom het totale chaos is in Ter Apel',
                        'thumbnail': r're:https?://.+\.webp(?:$|[?#])',
                        'duration': 658,
                    },
                },
            ],
        }, {
            # VideoElement & AudioElement
            'url': 'https://nos.nl/artikel/2440789-wekdienst-16-8-groningse-acties-tien-jaar-na-zware-aardbeving-femke-bol-in-actie-op-ek-atletiek',
            'info_dict': {
                'id': '2440789',
                # Title is md5 due to special characters
                'title': 'md5:2211b5db3aa090d1abfee95e7e326a92',
                'description': 'md5:0bd277ed7a44fc15cb12a9d27d8f6641',
                'tags': ['wekdienst'],
                'modified_date': '20220816',
                'modified_timestamp': 1660625449,
                'timestamp': 1660625449,
                'upload_date': '20220816',
                'thumbnail': r're:https?://.+\.webp(?:$|[?#])',
                'categories': ['Binnenland', 'Buitenland'],
            },
            'playlist_count': 2,
            'playlist': [
                {
                    'info_dict': {
                        'id': '55783441',
                        'ext': 'mp3',
                        'description': 'md5:af875903b957e54e4f95c0c08d0f3315',
                        'title': 'De wekdienst liever luisteren?',
                    },
                }, {
                    'info_dict': {
                        'id': '55783434',
                        'ext': 'mp4',
                        'title': 'Vliegtuigspotten op Skiathos populair onder toeristen',
                        'thumbnail': r're:https?://.+\.webp(?:$|[?#])',
                        'duration': 30,
                    },
                },
            ],
        }, {
            # Video URL (First Path)
            'url': 'https://nos.nl/video/2452718-xi-en-trudeau-botsen-voor-de-camera-op-g20-top-je-hebt-gelekt',
            'info_dict': {
                'id': '2452718',
                'title': 'Xi en Trudeau botsen voor de camera op G20-top: \'Je hebt gelekt\'',
                'modified_date': '20221117',
                'description': 'md5:b80f86bd789f5defbb1f21c352eca323',
                'tags': ['Xi', 'Indonesië'],
                'upload_date': '20221117',
                'thumbnail': r're:https?://.+\.webp(?:$|[?#])',
                'modified_timestamp': 1668663388,
                'timestamp': 1668663388,
                'categories': ['Buitenland'],
            },
            'playlist_count': 1,
            'playlist': [
                {
                    'info_dict': {
                        'id': '2452718',
                        'ext': 'mp4',
                        'description': 'md5:b80f86bd789f5defbb1f21c352eca323',
                        'title': 'Xi en Trudeau botsen voor de camera op G20-top: \'Je hebt gelekt\'',
                        'thumbnail': r're:https?://.+\.webp(?:$|[?#])',
                        'duration': 43,
                    },
                },
            ],
        }, {
            # Video URL (Second Path)
            'url': 'https://nos.nl/nieuwsuur/video/2553262-drugscrimineel-bolle-jos-verschijnt-in-video',
            'info_dict': {
                'id': '2553262',
                'title': 'Drugscrimineel \'Bolle Jos\' verschijnt in video',
                'modified_date': '20250125',
                'description': 'md5:47ab48ed006d5018db5ffbf75e8afe51',
                'tags': ['Bolle Jos', 'criminaliteit'],
                'upload_date': '20250125',
                'thumbnail': r're:https?://.+\.webp(?:$|[?#])',
                'modified_timestamp': 1737838990,
                'timestamp': 1737838990,
                'categories': ['Binnenland', 'Buitenland'],
            },
            'playlist_count': 1,
            'playlist': [
                {
                    'info_dict': {
                        'id': '2553262',
                        'ext': 'mp4',
                        'description': 'md5:47ab48ed006d5018db5ffbf75e8afe51',
                        'title': 'Drugscrimineel \'Bolle Jos\' verschijnt in video',
                        'thumbnail': r're:https?://.+\.webp(?:$|[?#])',
                        'duration': 375,
                    },
                },
            ],
        },
    ]

    def _real_extract(self, url):
        site_type, display_id = self._match_valid_url(url).group('type', 'id')
        webpage = self._download_webpage(url, display_id)
        nextjs_json = self._search_nextjs_data(webpage, display_id)['props']['pageProps']
        page_json = nextjs_json['video'] if site_type == 'video' else nextjs_json['article']

        def _entries(items):
            for item in items:
                if item['__typename'] in ('VideoElement', 'Video'):
                    formats, subtitle = self._extract_m3u8_formats_and_subtitles(
                        traverse_obj(item, (('videoAsset', 'asset'), 'formats', 0,
                                            'url', {url_or_none}), get_all=False), str(item['id']), ext='mp4')

                    yield {
                        'formats': formats,
                        'subtitles': subtitle,
                        **traverse_obj(item, {
                            'thumbnails': (
                                ('videoAsset', 'asset'), 'imageAsset', ..., ..., {
                                    'url': ('url', {url_or_none}),
                                    'width': ('width', {int_or_none}),
                                    'height': ('height', {int_or_none}),
                                },
                            ),
                            'duration': (('videoAsset', 'asset'), 'durationInSeconds', {int}, any),
                            'description': ('description', {str.strip}, filter),
                            'title': ('title', {str}),
                            'id': ('id', {str}),
                        }),
                    }

                elif item['__typename'] == 'AudioElement':
                    yield {
                        **traverse_obj(item, {
                            'url': ('asset', 'formats', 0, 'url', {url_or_none}),
                            'description': ('description', {str.strip}, filter),
                            'title': ('title', {str}),
                            'id': ('id', {str}),
                        }),
                    }

        return {
            '_type': 'playlist',
            'id': display_id,
            'entries': _entries([page_json] if site_type == 'video' else page_json['content']),
            'thumbnail': self._og_search_thumbnail(webpage),
            **traverse_obj(page_json, {
                'description': ('description', {str.strip}, filter),
                'title': ('title', {str}),
                'tags': ('keywords', ..., 'label', {str}),
                'modified_timestamp': ('modifiedAt', {parse_iso8601}),
                'timestamp': ('createdAt', {parse_iso8601}),
                'categories': ('categories', ..., 'label', {str}),
            }),
        }
