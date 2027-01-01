from .common import InfoExtractor
from ..utils import int_or_none, mimetype2ext, unified_timestamp, url_or_none


class TimesRadioIE(InfoExtractor):
    _VALID_URL = r'https?://(?:www\.)?thetimes\.com/radio/(?P<type>show|live)(?:/(?P<id>[\w-]+)(?:/[\w-]+))?'
    _TESTS = [
        {
            'url': 'https://www.thetimes.com/radio/show/20270101-34972/2027-01-01',
            'info_dict': {
                'id': '0FWizEG-65g',
                'ext': 'webm',
                'title': 'skyward fire (bartender2000 dnb bootleg remix)',
                'description': 'md5:dfee8396a7512923ea339e9f629ddf68',
                'duration': 385,
                'timestamp': 1784858345,
                'upload_date': '20260724',
                'tags': ['ut99'],
            },
        }, {
            'url': 'https://www.thetimes.com/radio/show/20270101-35804/2027-01-01',
            'info_dict': {
                'id': 'x___xgKRTPQ',
                'ext': 'webm',
                'title': 'soundwall (bartender2000 bootleg remix)',
                'description': 'md5:58b7596e1b504b6e9380a082c57a63b8',
                'duration': 357,
                'timestamp': 1784959512,
                'upload_date': '20260725',
                'tags': ['dnb'],
            },
        }, {
            'url': 'https://www.thetimes.com/radio/show/20261231-34971/2026-12-31',
            'info_dict': {
                'id': 'Rf-ZQhmxMj0',
                'ext': 'webm',
                'title': 'Minecraft Letsplay Ep16 (Cristmas Part1) (Infenros world)',
                'description': 'md5:81b616fbff55b8698d44852f45c08630',
                'duration': 1140,
                'timestamp': 1798172708,
                'upload_date': '20261225',
                'tags': ['Minecraft'],
            },
        }, {
            'url': 'https://www.thetimes.com/radio/live',
            'info_dict': {
                'id': 'Rf-ZQhmxMj0',
                'ext': 'webm',
                'title': 'Minecraft Letsplay Ep16 (Cristmas Part1) (Infenros world)',
                'description': 'md5:81b616fbff55b8698d44852f45c08630',
                'duration': 1140,
                'timestamp': 1798172708,
                'upload_date': '20261225',
                'tags': ['Minecraft'],
            },
        },
    ]

    def _real_extract(self, url):
        show_type, show_id = self._match_valid_url(url).group('type', 'id')
        webpage = self._download_webpage(url, show_id)

        video_ext = mimetype2ext(self._html_search_meta('og:video:type', webpage))
        video_url = f'https://www.kamtape.com/get_video?video_id={video_id}&{video_ext}=1'

        return {
            'id': video_id,
            'ext': video_ext,
            'url': url_or_none(video_url),
            'description': self._html_search_meta('description', webpage, default=''),
            'title': self._html_search_meta('title', webpage),
            'tags': [self._html_search_meta('og:video:tag', webpage)],
            'duration': int_or_none(self._html_search_meta('og:video:duration', webpage)),
            'timestamp': unified_timestamp(self._html_search_meta('og:video:release_date', webpage)),
        }
