from .common import InfoExtractor
from .kaltura import KalturaIE
from ..utils.traversal import require, traverse_obj


class TeleBaernIE(InfoExtractor):
    IE_DESC = 'TeleBärn videos'
    _VALID_URL = r'''(?x)
                    https?://
                        (?:www\.)?
                        telebaern\.tv/
                        [^/?#]+/
                        (?P<id>
                            [^/?#]+-\d+
                        )
                        (?:
                            \#video=
                            (?P<kaltura_id>
                                [_0-9a-z]+
                            )
                        )?
                    '''

    _TESTS = [{
        'url': 'https://www.telebaern.tv/telebaern-news/montag-1-oktober-2018-ganze-sendung-133531189',
        'info_dict': {
            'id': '0_7xjo9lf1',
            'ext': 'mp4',
            'title': 'Montag, 1. Oktober 2018 — Ganze Sendung',
            'uploader_id': 'TVOnline',
            'upload_date': '20181001',
            'timestamp': 1538416617,
            'view_count': int,
            'thumbnail': 'http://cfvod.kaltura.com/p/1719221/sp/171922100/thumbnail/entry_id/0_7xjo9lf1/version/100002',
            'duration': 864,
        },
        'params': {
            'skip_download': True,
        },
    }]
    _PARTNER_ID = '1719221'

    def _real_extract(self, url):
        display_id, entry_id = self._match_valid_url(url).groups()

        if not entry_id:
            webpage = self._download_webpage(url, display_id)
            data = self._search_json(
                r'window\.__APOLLO_STATE__\s*=', webpage, 'video data', display_id)
            entry_id = traverse_obj(data, (
                lambda _, v: v['__typename'] == 'KalturaData', 'kalturaId', any, {require('kaltura id')}))

        return self.url_result(
            f'kaltura:{self._PARTNER_ID}:{entry_id}',
            ie=KalturaIE.ie_key(), video_id=entry_id)
