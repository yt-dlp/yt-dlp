from .common import InfoExtractor
from .youtube import YoutubeIE
from ..networking.exceptions import HTTPError
from ..utils import (
    ExtractorError,
    traverse_obj,
)


class DiscogsReleasePlaylistIE(InfoExtractor):
    _VALID_URL = r'https?://(?:www\.)?discogs\.com/(?P<type>release|master)/(?P<id>\d+)'
    _TESTS = [{
        'url': 'https://www.discogs.com/release/1-The-Persuader-Stockholm',
        'info_dict': {
            'id': 'release1',
            'title': 'Stockholm',
        },
        'playlist_mincount': 3,
    }, {
        'url': 'https://www.discogs.com/master/113-Vince-Watson-Moments-In-Time',
        'info_dict': {
            'id': 'master113',
            'title': 'Moments In Time',
        },
        'playlist_mincount': 7,
    }]

    def _real_extract(self, url):
        playlist_id, playlist_type = self._match_valid_url(url).group('id', 'type')

        display_id = f'{playlist_type}{playlist_id}'
        try:
            response = self._download_json(
                f'https://api.discogs.com/v3/{playlist_type}s/{playlist_id}', display_id)
        except ExtractorError as e:
            if isinstance(e.cause, HTTPError) and e.cause.status == 429:
                raise ExtractorError(
                    'The request has been rate-limited by Discogs. '
                    'It is recommended to use `--sleep-requests` or `-t sleep` to add a delay.',
                    expected=True)

        entries = [
            self.url_result(video['uri'], YoutubeIE, video_title=video.get('title'))
            for video in traverse_obj(response, ('videos', lambda _, v: YoutubeIE.suitable(v['uri'])))]

        return self.playlist_result(entries, display_id, response.get('title'))
