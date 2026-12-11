import urllib.parse

from .common import InfoExtractor
from ..utils import (
    ExtractorError,
    clean_html,
    int_or_none,
    parse_iso8601,
    str_or_none,
    update_url_query,
    url_or_none,
)
from ..utils.traversal import traverse_obj


class LSMLTVEmbedIE(InfoExtractor):
    _VALID_URL = r'https?://ltv\.lsm\.lv/embed\?(?:[^#]+&)?c=(?P<id>[^#&]+)'
    _TESTS = [{
        'url': 'https://ltv.lsm.lv/embed?enablesdkjs=1&c=eyJpdiI6InRzdDIvOFQzRnFWdW9aRFJuWmo2WHc9PSIsInZhbHVlIjoiNS9FajFvQVM3TnN0YnFzdFVQMmJnc2RlK05SSGdCOHlzdngvNUhzSFM3SHlmRXcrTTdHVGZuOFQwajVsUTdXbm9haG4zV0pWbGRockF4L1daT0xFcUltNVJSamNQb1hOV3NTdURhRDZ1QkE9IiwibWFjIjoiNGFjMDUxOTZkYWYwNzg1MDM0Y2U4ZjViOTA0ZTdlNzgzOGNlOGIyNDA4ZjQ3Zjg5NWE1NzZmMDQ3Yzk1NjYxYiIsInRhZyI6IiJ9',
        'info_dict': {
            'id': '6421487',
            'ext': 'mp4',
            'title': 'Latviešu godi. Jāņi',
            'thumbnail': 'http://r.dcs.redcdn.pl/scale/o2/lsm/prod/images/fcbac5ac-331c-4d07-ba61-e4edfb0fe0ee/205035e7-1217-4e71-9c5f-4979d53d85f4/e2107661.jpg?dsth=1080&dstw=1920&srcmode=0&srcx=0&srcy=0&quality=80&type=1&srcw=1/1&srch=1/1',
            'timestamp': 1655922000,
            'duration': 1745,
            'upload_date': '20220622',
            'description': 'md5:28733e9f685e1668cb48445839a06074',
            'series': 'Latviešu godi',
            'series_id': 6421485,
            'season': '1',
            'season_number': 1,
            'season_id': 6421486,
            'episode': 'Latviešu godi. Jāņi',
            'episode_number': 2,
            'episode_id': 6421487,
            'release_year': 2022,
        },
        'params': {
            'skip_download': True,
        },
    }]

    def _real_extract(self, url):
        video_id = urllib.parse.unquote(self._match_id(url))
        webpage = self._download_webpage(url, video_id)
        data = self._search_json(
            r'window\.ltvEmbedPayload\s*=', webpage, 'embed json', video_id)
        embed_type = traverse_obj(data, ('source', 'name', {str}))

        if embed_type in ('backscreen', 'telia'):  # 'telia' only for backwards compat
            ie_key = 'CloudyCDN'
            embed_url = traverse_obj(data, ('source', 'embed_url', {url_or_none}))
        elif embed_type == 'youtube':
            ie_key = 'Youtube'
            embed_url = traverse_obj(data, ('source', 'id', {str}))
        elif embed_type == 'redge':
            ie_key = 'LSMTelpa'
            embed_url = traverse_obj(data, ('source', 'item_id', {int_or_none}, {lambda x: f'lsmtelpa:{x}'}))
        else:
            raise ExtractorError(f'Unsupported embed type {embed_type!r}')

        return self.url_result(
            embed_url, ie_key, video_id, **traverse_obj(data, {
                'title': ('parentInfo', 'title'),
                'duration': ('parentInfo', 'duration', {int_or_none}),
                'thumbnail': ('source', 'poster', {url_or_none}),
            }))


class LSMTelpaIE(InfoExtractor):
    _VALID_URL = r'(?:lsmtelpa:|https?://telpa\.lsm\.lv/[^,]+,\d+/(?:[^,]+,\d+/)?[^,]+,(?:[^,]+,)?)(?P<id>\d+)'
    _TESTS = [{
        'url': 'https://telpa.lsm.lv/sabiedriba,8316/4-studija-episodes,6461476/episode-106,S2026E106,6662066',
        'info_dict': {
            'id': '6662066',
            'ext': 'mp4',
            'title': 'Pretslīdes materiālu sastāvs un bezlaktozes produkti',
            'description': '',
            'duration': 1657,
            'thumbnail': 'http://r.dcs.redcdn.pl/scale/o2/lsm/prod/images/0c7c2cfc-b529-4d19-88bd-4c48ce291396/88dd3d36-9e65-48fb-bc00-1df49ea7fcd5/wd64eopiulqw6uqp2nbhuxdt2qonv7yzoaljf12t.png?dsth=1080&dstw=1920&srcmode=0&srcx=0&srcy=0&quality=80&type=1&srcw=1/1&srch=1/1',
            'series': '4. studija',
            'series_id': 6461476,
            'season': '2026./2027. gads',
            'season_number': 2026,
            'season_id': 6467358,
            'episode': 'Pretslīdes materiālu sastāvs un bezlaktozes produkti',
            'episode_number': 40,
            'episode_id': 6662066,
            'timestamp': 1796318760,
            'upload_date': '20261203',
            'release_year': 2026,
        },
        'params': {
            'skip_download': True,
        },
    }, {
        'url': 'https://telpa.lsm.lv/zinas,8281/atvertie-faili-episodes,6547084/episode-38,S2026E38,6660460',
        'info_dict': {
            'id': '6660460',
            'ext': 'm4a',
            'title': '#265 E-cigarešu depozīts – uz papīra!(?)',
            'description': 'md5:c61d1c0aa472cdf828c242280961c7d8',
            'duration': 1910,
            'thumbnail': 'http://r.dcs.redcdn.pl/scale/o2/lsm/prod/images/c0e00587-7954-4940-9510-6a11d8347298/68a3957c-fbf9-46fb-84e8-86a0313067c2/original_a1f895eb.jpg?dsth=1080&dstw=1920&srcmode=0&srcx=0&srcy=0&quality=80&type=1&srcw=1/1&srch=1/1',
            'series': 'Atvērtie faili',
            'series_id': 6547084,
            'season': '2026',
            'season_number': 2026,
            'season_id': 6547613,
            'episode': '#265 E-cigarešu depozīts – uz papīra!(?)',
            'episode_number': 38,
            'episode_id': 6660460,
            'timestamp': 1796272200,
            'upload_date': '20261203',
            'release_year': 2026,
        },
        'params': {
            'skip_download': True,
        },
    }, {
        'url': 'https://telpa.lsm.lv/dokumentalas-filmas,8305/filmas-arheologija-akmens-un-skembas,6425627',
        'info_dict': {
            'id': '6425627',
            'ext': 'mp4',
            'title': 'Filmas arheoloģija. Akmens un šķembas',
            'description': 'md5:2cc28750a9bae46b7a96f1dc77c850d7',
            'duration': 2949,
            'thumbnail': 'http://r.dcs.redcdn.pl/scale/o2/lsm/prod/images/3f0c3599-6b62-4234-a85c-4bf78049265c/e3b64521-b1ae-4eb9-9f01-f699a2dd26f4/zu6z2wt1pbthlgugpvelhducztbcauucxits1xnl.jpg?dsth=1080&dstw=1920&srcmode=0&srcx=0&srcy=0&quality=80&type=1&srcw=1/1&srch=1/1',
            'timestamp': 1760781900,
            'upload_date': '20251018',
            'release_year': 2022,
        },
        'params': {
            'skip_download': True,
        },
    }, {
        'url': 'https://telpa.lsm.lv/sabiedriba,8316/2-sezona-episodes,6421392/season-2,S02,6592989',
        'info_dict': {
            'id': '6592989',
            'title': '2. sezona',
        },
        'playlist_count': 8,
        'playlist': [{
            'info_dict': {
                'id': '6421406',
                'ext': 'mp4',
                'title': 'Kārlis Pugovičs. Kokmateriāla pētnieks',
                'description': 'md5:28fcff7db1bc44c89b86c9ec26972fbc',
                'duration': 1659,
                'thumbnail': 'http://r.dcs.redcdn.pl/scale/o2/lsm/prod/images/0e10b090-f25e-418b-80f0-a1d996ae180a/bce4dd40-b093-4ceb-9068-9ff35604bdb3/cf195eaa.jpg?dsth=1080&dstw=1920&srcmode=0&srcx=0&srcy=0&quality=80&type=1&srcw=1/1&srch=1/1',
                'series': 'Meža stāsti',
                'series_id': 6421392,
                'season': '2. sezona',
                'season_number': 2,
                'season_id': 6592989,
                'episode': 'Kārlis Pugovičs. Kokmateriāla pētnieks',
                'episode_number': 8,
                'episode_id': 6421406,
                'timestamp': 1755926100,
                'upload_date': '20250823',
                'release_year': 2021,
            },
        }],
        'params': {
            'skip_download': True,
        },
    }, {
        'url': 'https://telpa.lsm.lv/sabiedriba,8316/meza-stasti-episodes,6421392',
        'info_dict': {
            'id': '6421392',
            'title': 'Meža stāsti',
        },
        'playlist_count': 28,
        'playlist': [{
            'info_dict': {
                'id': '6421440',
                'ext': 'mp4',
                'title': 'Vilnis Otvars. Mežkopis',
                'description': 'md5:c49f65ca288ecefee2034b4f8ce9551d',
                'duration': 1679,
                'thumbnail': 'http://r.dcs.redcdn.pl/scale/o2/lsm/prod/images/a328bc2a-5551-4965-a40d-37c314527977/7c5b32e2-2d28-45fa-8283-17fa719b9a4f/630d22e0.jpg?dsth=1080&dstw=1920&srcmode=0&srcx=0&srcy=0&quality=80&type=1&srcw=1/1&srch=1/1',
                'series': 'Meža stāsti',
                'series_id': 6421392,
                'season': '3. sezona',
                'season_number': 3,
                'season_id': 6592977,
                'episode': 'Vilnis Otvars. Mežkopis',
                'episode_number': 28,
                'episode_id': 6421440,
                'timestamp': 1756122000,
                'upload_date': '20250825',
                'release_year': 2023,
            },
        }],
        'params': {
            'skip_download': True,
        },
    }, {
        'url': 'lsmtelpa:6421487',
        'info_dict': {
            'id': '6421487',
            'ext': 'mp4',
            'title': 'Latviešu godi. Jāņi',
            'description': 'md5:28733e9f685e1668cb48445839a06074',
            'duration': 1745,
            'thumbnail': 'http://r.dcs.redcdn.pl/scale/o2/lsm/prod/images/fcbac5ac-331c-4d07-ba61-e4edfb0fe0ee/205035e7-1217-4e71-9c5f-4979d53d85f4/e2107661.jpg?dsth=1080&dstw=1920&srcmode=0&srcx=0&srcy=0&quality=80&type=1&srcw=1/1&srch=1/1',
            'series': 'Latviešu godi',
            'series_id': 6421485,
            'season': '1',
            'season_number': 1,
            'season_id': 6421486,
            'episode': 'Latviešu godi. Jāņi',
            'episode_number': 2,
            'episode_id': 6421487,
            'timestamp': 1655922000,
            'upload_date': '20220622',
            'release_year': 2022,
        },
        'params': {
            'skip_download': True,
        },
    }]

    _common_query = {'platform': 'BROWSER'}

    def _extract_vod(self, item_id, item_type):
        vod_data = self._download_json(
            update_url_query(f'https://telpa.lsm.lv/api/products/vods/{item_id}', self._common_query),
            item_id, note='Downloading VOD JSON')

        if vod_data.get('contentKind') == 'AUDIO':
            player_type = 'audios'
        else:
            player_type = 'videos'

        player_data = self._download_json(
            update_url_query(
                f'https://telpa.lsm.lv/api/products/{item_id}/{player_type}/player/configuration?videoType=MOVIE',
                self._common_query),
            item_id, note='Downloading player configuration JSON')
        playlist_data = self._download_json(
            traverse_obj(player_data, ('playlistUrl', {url_or_none})),
            item_id, note='Downloading playlist JSON')

        formats, subtitles = [], {}

        for subtitle in traverse_obj(playlist_data, ('subtitles', lambda _, v: url_or_none(v['url']))):
            subtitles.setdefault(subtitle.get('language', 'LAV'), []).append({
                'url': subtitle['url'],
            })

        for dash_url in traverse_obj(playlist_data, ('sources', 'DASH', ..., 'src', {url_or_none})):
            fmts, subs = self._extract_mpd_formats_and_subtitles(dash_url, item_id, fatal=False)
            formats.extend(fmts)
            self._merge_subtitles(subs, target=subtitles)

        if item_type == 'EPISODE':
            series_info = traverse_obj(vod_data, {
                'series': ('season', 'serial', 'title', {str_or_none}),
                'series_id': ('season', 'serial', 'id', {int_or_none}),
                'season': ('season', 'title', {str_or_none}),
                'season_number': ('season', 'number', {int_or_none}),
                'season_id': ('season', 'id', {int_or_none}),
                'episode': ('title', {str_or_none}),
                'episode_number': ('number', {int_or_none}),
                'episode_id': ('id', {int_or_none}),
            }, get_all=False)
        else:
            series_info = {}

        return {
            'id': str(item_id),
            'formats': formats,
            'subtitles': subtitles,
            **traverse_obj(vod_data, {
                'title': ('title', {str_or_none}),
                'description': ('description', {clean_html}),
                'thumbnail': ('artworks', ..., ..., 'url', {url_or_none}),
                'timestamp': ('since', {parse_iso8601}),
                'release_year': ('year', {int_or_none}),
                'duration': ('duration', {int_or_none}),
            }, get_all=False),
            **series_info,
        }

    def _extract_season(self, item_id, entries_only=False):
        season_data = self._download_json(
            update_url_query(f'https://telpa.lsm.lv/api/products/vods/seasons/{item_id}/detail', self._common_query),
            item_id, note='Downloading season JSON')

        series_id = traverse_obj(season_data, ('serial', 'id', {int_or_none}))

        episode_data = self._download_json(
            update_url_query(
                f'https://telpa.lsm.lv/api/products/vods/serials/{series_id}/seasons/{item_id}/episodes',
                self._common_query),
            item_id, note='Downloading episode list JSON')

        entries = []
        for episode_id in traverse_obj(episode_data, (..., 'id', {int_or_none})):
            entries.append(self._extract_vod(episode_id, 'EPISODE'))

        if entries_only:
            return entries
        else:
            return self.playlist_result(
                entries, item_id, playlist_title=traverse_obj(season_data, ('title', {str_or_none})))

    def _real_extract(self, url):
        item_id = self._match_id(url)
        item_meta_data = self._download_json(
            update_url_query(f'https://telpa.lsm.lv/api/items/{item_id}/meta', self._common_query),
            item_id, note='Downloading item meta JSON')
        self._common_query['tenantUid'] = item_meta_data.get('tenantUid')
        item_type = item_meta_data.get('itemType')

        if item_type in ('EPISODE', 'VOD'):
            return self._extract_vod(item_id, item_type)
        elif item_type == 'SEASON':
            return self._extract_season(item_id)
        elif item_type == 'SERIAL':
            series_data = self._download_json(
                update_url_query(f'https://telpa.lsm.lv/api/products/vods/serials/{item_id}', self._common_query),
                item_id, note='Downloading series JSON')
            season_data = self._download_json(
                update_url_query(f'https://telpa.lsm.lv/api/products/vods/serials/{item_id}/seasons', self._common_query),
                item_id, note='Downloading season list JSON')

            entries = []
            for season_id in traverse_obj(season_data, (..., 'id', {int_or_none})):
                entries += self._extract_season(season_id, entries_only=True)

            return self.playlist_result(
                entries, item_id, playlist_title=traverse_obj(series_data, ('title', {str_or_none})))
        else:
            raise ExtractorError(f'Unsupported item type "{item_type}"')
