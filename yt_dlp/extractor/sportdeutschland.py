from .common import InfoExtractor
from ..networking.exceptions import HTTPError
from ..utils import (
    ExtractorError,
    float_or_none,
    int_or_none,
    parse_iso8601,
    str_or_none,
    traverse_obj,
    url_or_none,
)


class SportDeutschlandIE(InfoExtractor):
    IE_NAME = 'sporteurope'
    _VALID_URL = r'https?://(?:player\.)?sporteurope\.tv/(?:[a-z]{2}(?:-[a-z]{2})?/)?(?P<id>(?:[^/?#]+/)*[^/?#]+)'
    _TESTS = [{
        # Regular, single-part video
        'url': 'https://sporteurope.tv/rostock-griffins/gfl2-rostock-griffins-vs-elmshorn-fighting-pirates',
        'md5': '4103662090c7386fe9b7104e0afe72b2',
        'info_dict': {
            'id': '9e9619c4-7d77-43c4-926d-49fb57dc06dc',
            'ext': 'mp4',
            'display_id': 'rostock-griffins/gfl2-rostock-griffins-vs-elmshorn-fighting-pirates',
            'title': 'GFL2: Rostock Griffins vs. Elmshorn Fighting Pirates',
            'description': 'md5:ff6217795fd8e4f93dc0cbb78cf9ac78',
            'channel': 'Rostock Griffins',
            'channel_id': '9635f21c-3f67-4584-9ce4-796e9a47276b',
            'channel_url': 'https://sporteurope.tv/rostock-griffins',
            'duration': 12287.0,
            'thumbnail': r're:https://img-cdn.do.sporteurope.tv/[^?#]+/1920x1080.webp',
            'timestamp': 1749914700,
            'upload_date': '20250614',
            'live_status': 'was_live',
        },
    }, {
        # Embedded player link
        'url': 'https://player.sporteurope.tv/9e9619c4-7d77-43c4-926d-49fb57dc06dc',
        'info_dict': {
            'id': '9e9619c4-7d77-43c4-926d-49fb57dc06dc',
            'ext': 'mp4',
            'display_id': '9e9619c4-7d77-43c4-926d-49fb57dc06dc',
            'title': 'GFL2: Rostock Griffins vs. Elmshorn Fighting Pirates',
            'description': 'md5:ff6217795fd8e4f93dc0cbb78cf9ac78',
            'channel': 'Rostock Griffins',
            'channel_id': '9635f21c-3f67-4584-9ce4-796e9a47276b',
            'channel_url': 'https://sporteurope.tv/rostock-griffins',
            'duration': 12287.0,
            'thumbnail': r're:https://img-cdn.do.sporteurope.tv/[^?#]+/1920x1080.webp',
            'timestamp': 1749914700,
            'upload_date': '20250614',
            'live_status': 'was_live',
        },
        'params': {'skip_download': True},
    }, {
        # Locale-prefixed URL
        'url': 'https://sporteurope.tv/en/rostock-griffins/gfl2-rostock-griffins-vs-elmshorn-fighting-pirates',
        'info_dict': {
            'id': '9e9619c4-7d77-43c4-926d-49fb57dc06dc',
            'ext': 'mp4',
            'display_id': 'rostock-griffins/gfl2-rostock-griffins-vs-elmshorn-fighting-pirates',
            'title': 'GFL2: Rostock Griffins vs. Elmshorn Fighting Pirates',
            'description': 'md5:ff6217795fd8e4f93dc0cbb78cf9ac78',
            'channel': 'Rostock Griffins',
            'channel_id': '9635f21c-3f67-4584-9ce4-796e9a47276b',
            'channel_url': 'https://sporteurope.tv/rostock-griffins',
            'duration': 12287.0,
            'thumbnail': r're:https://img-cdn.do.sporteurope.tv/[^?#]+/1920x1080.webp',
            'timestamp': 1749914700,
            'upload_date': '20250614',
            'live_status': 'was_live',
        },
        'params': {'skip_download': True},
    }, {
        # Multi-part video
        'url': 'https://sporteurope.tv/ishd/deutsche-juniorenmeisterschaft-2026-tag-2',
        'info_dict': {
            'id': 'a36b9a65-3805-423f-bfdb-7e7a815a6856',
            'display_id': 'ishd/deutsche-juniorenmeisterschaft-2026-tag-2',
            'title': 'Deutsche Juniorenmeisterschaft 2026 - Tag 2',
            'description': '10 Mannschaften spielen um den Titel',
            'channel': 'ISHD Live TV',
            'channel_id': '97717aa5-16d4-47e5-9c22-5e64147ee30a',
            'channel_url': 'https://sporteurope.tv/ishd',
            'duration': 75990.0,
            'timestamp': 1797144900,
            'upload_date': '20261213',
            'live_status': 'was_live',
        },
        'playlist_count': 2,
        'playlist': [{
            'info_dict': {
                'id': 'j7apEAfKvdTzk01urag9HcGluzphVByc4DMtVQJ00Lgnc',
                'ext': 'mp4',
                'title': 'Teil 1',
                'duration': 37995.0,
            },
        }, {
            'info_dict': {
                'id': 'LzLYmaAQczjBGvIcoE57LQ7wgQHXCrdxJQiGbWLnaXo',
                'ext': 'mp4',
                'title': 'Teil 2',
                'duration': 37995.0,
            },
        }],
    }, {
        # Livestream
        'url': 'https://sporteurope.tv/dtb/gymnastik-international-tag-1',
        'info_dict': {
            'id': '95d71b8a-370a-4b87-ad16-94680da18528',
            'ext': 'mp4',
            'title': r're:Gymnastik International - Tag 1 .+',
            'display_id': 'dtb/gymnastik-international-tag-1',
            'channel_id': '936ecef1-2f4a-4e08-be2f-68073cb7ecab',
            'channel': 'Deutscher Turner-Bund',
            'channel_url': 'https://sporteurope.tv/dtb',
            'description': 'md5:07a885dde5838a6f0796ee21dc3b0c52',
            'live_status': 'is_live',
        },
        'skip': 'live',
    }, {
        # Another multi-part video, keeping here as "bookmark" because these are hard to find
        'url': 'https://sporteurope.tv/tischtennisverbandbadenwuerttemberg/ba-bawue-einzelmeisterschaften-jugend-15-und-19-2026-tische-9-16',
        'only_matching': True,
    }]

    def _real_extract(self, url):
        display_id = self._match_id(url)
        asset_data = self._download_json(
            f'https://api.sporteurope.tv/api/web/public/assets/{display_id}',
            display_id, note='Downloading asset data', errnote='Failed to download asset data')
        asset_id = asset_data['id']

        try:
            player_data = self._download_json(
                f'https://api.sporteurope.tv/api/web-player/personal/assets/{asset_id}',
                asset_id, note='Downloading player data', errnote='Failed to download player data',
                headers={'Origin': 'https://sporteurope.tv', 'x-version': '2'})
        except ExtractorError as e:
            if isinstance(e.cause, HTTPError) and e.cause.status == 403:
                error = self._parse_json(e.cause.response.read().decode(), asset_id, fatal=False)
                if error.get('error') == 'CONTENT_CURRENTLY_NOT_PURCHASED':
                    raise ExtractorError(
                        f'Access to premium content is not yet implemented for {self.IE_NAME}')
            raise

        info = {
            'id': asset_id,
            'display_id': display_id,
            **traverse_obj(asset_data, {
                'title': ('name', {str}),
                'description': ('description', {str}),
                'channel': ('profile', 'name', {str}),
                'channel_id': ('profile', 'id', {str}),
                'channel_url': ('profile', 'slug', {lambda x: f'https://sporteurope.tv/{x}'}),
                'is_live': ('currently_live', {bool}),
                'was_live': ('was_live', {bool}),
                'duration': ('duration_in_seconds', {float_or_none}),
                'timestamp': ('content_start_date', {parse_iso8601}),
            }),
            **traverse_obj(player_data, {
                'timestamp': ('content_start_date', {parse_iso8601}),
                'thumbnails': ('images', lambda _, v: url_or_none(v['src']), {
                    'url': 'src',
                    'width': ('width', {int_or_none}),
                    'height': ('height', {int_or_none}),
                }),
            }),
        }

        tracks = player_data['tracks']
        if len(tracks) > 1:
            # It is unclear what multiple tracks mean and there is no example of them.
            self.report_warning(
                'Found video with multiple tracks, ignoring all but the first track', asset_id)

        track = tracks[0]
        language = traverse_obj(track, 'audio_language')
        sources = traverse_obj(track, ('sources', lambda _, v: v['id'] and url_or_none(v['hls'])))

        def entries():
            for source in sources:
                formats, subtitles = self._extract_m3u8_formats_and_subtitles(
                    source['hls'], source['id'], 'mp4', live=info.get('is_live'), fatal=False)
                for f in formats:
                    if language:
                        f['language'] = language
                yield {
                    'formats': formats,
                    'subtitles': subtitles,
                    **traverse_obj(source, {
                        'id': ('id', {str_or_none}),
                        'title': ('title', {str}),
                        'duration': ('duration', {float_or_none}),
                    }),
                }

        if len(sources) > 1:
            return self.playlist_result(entries(), multi_video=True, **info)
        else:
            return {**next(entries()), **info}
