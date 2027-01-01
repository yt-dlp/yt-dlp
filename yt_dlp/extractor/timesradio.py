from .common import InfoExtractor
from ..utils import determine_ext, int_or_none, mimetype2ext, unified_timestamp, url_or_none


class TimesRadioIE(InfoExtractor):
    _VALID_URL = r'https?://(?:www\.)?thetimes\.com/radio/(?P<type>show|live)(?:/(?P<id>[\w-]+)(?:/(?P<date>[\w-]+)))?'
    _TESTS = [
        {
            'url': 'https://www.thetimes.com/radio/show/20270101-34972/2027-01-01',
            'info_dict': {
                'id': '20270101-34972',
                'ext': 'mp3',
                'title': 'The best of Times Radio | Times Radio | The Times and The Sunday Times',
                'description': 'md5:aad0a02d97cc2106b8760005ed5c6436',
                'thumbnail': r're:https?://.+\.png(?:$|[?#])',
                'timestamp': 1798761600,
                'upload_date': '20270101',
            },
        }, {
            'url': 'https://www.thetimes.com/radio/show/20270101-35804/2027-01-01',
            'info_dict': {
                'id': '20270101-35804',
                'ext': 'mp3',
                'title': 'New Year\'s Day Breakfast with Peter Cardwell | Times Radio | The Times and The Sunday Times',
                'description': 'md5:aad0a02d97cc2106b8760005ed5c6436',
                'thumbnail': r're:https?://.+\.png(?:$|[?#])',
                'timestamp': 1798761600,
                'upload_date': '20270101',
            },
        }, {
            'url': 'https://www.thetimes.com/radio/show/20261231-34971/2026-12-31',
            'info_dict': {
                'id': '20261231-34971',
                'ext': 'mp3',
                'title': 'The best of Times Radio | Times Radio | The Times and The Sunday Times',
                'description': 'md5:aad0a02d97cc2106b8760005ed5c6436',
                'thumbnail': r're:https?://.+\.png(?:$|[?#])',
                'timestamp': 1798675200,
                'upload_date': '20261231',
            },
        }, {
            'url': 'https://www.thetimes.com/radio/live',
            'info_dict': {
                'id': 'stream',
                'ext': 'aac',
                'live_status': 'is_live',
                'title': r're:.+',
                'description': r're:.+',
                'thumbnail': r're:https?://.+\.png(?:$|[?#])',
            },
        },
    ]

    def _real_extract(self, url):
        show_type, show_id, show_date = self._match_valid_url(url).group('type', 'id', 'date')
        webpage = self._download_webpage(url, show_id)

        if show_type == 'show':
            show_url = self._html_search_regex(
                r'<audio\b[^>]*\bdata-testid=\"audio-player\"[^>]*\bsrc=\"([^\"]+)',
                webpage,
                'audio URL',
                fatal=False
            )
            show_ext = determine_ext(show_url)
        elif show_type == 'live':
            show_id = 'stream'
            show_url = 'https://times.live.stream.broadcasting.news/stream'
            show_ext = 'aac'

        return {
            'id': show_id,
            'url': url_or_none(show_url),
            'ext': show_ext,
            'vcodec': 'none',
            'is_live': True if show_type == 'live' else False,
            'thumbnail': self._og_search_thumbnail(webpage),
            'description': self._og_search_description(webpage, default=''),
            'title': self._og_search_title(webpage),
            'timestamp': unified_timestamp(show_date),
        }
