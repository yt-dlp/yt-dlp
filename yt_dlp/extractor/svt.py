import re
import urllib.parse

from .common import InfoExtractor
from ..utils import (
    determine_ext,
    dict_get,
    int_or_none,
    make_archive_id,
    try_get,
    unified_timestamp,
)
from ..utils.traversal import (
    traverse_obj,
)


class SVTPlayIE(InfoExtractor):
    IE_NAME = 'svt:play'
    IE_DESC = 'SVT Play and Öppet arkiv'
    _VALID_URL = r'''(?x)
                    (?:
                        (?P<is_svt_proto>svt:)|
                        https?://(?:www\.)?svtbarn\.se/(?:[^/?#&]+/){2}|
                        https?://(?:www\.)?svtplay\.se/(?:video|klipp|(?P<is_channel>kanaler))/
                    )
                    (?P<id>[^/?#&]+)
                    '''
    _GEO_COUNTRIES = ['SE']
    _GEO_BYPASS = False
    _TESTS = [{
        # Video, full url
        'url': 'https://www.svtplay.se/video/86dbVEq/anders-hansen-moter-1/anders-tegnell',
        'info_dict': {
            'id': '86dbVEq',
            'ext': 'mp4',
            'title': 'Anders Tegnell',
            'description': 'md5:05431a9636c9058f16385142611dcf75',
            'age_limit': 0,
            'duration': 1080,
            'thumbnail': 'https://www.svtstatic.se/image/custom/1144/55037207/1790262963?format=auto&chromaSubSampling=false&enableAvif=true&quality=85',
            'series': 'Anders Hansen möter',
            'episode': 'Anders Tegnell',
            'timestamp': 1791244800,
            'upload_date': '20261006',
        },
        'params': {'skip_download': 'dash fragment too small'},
    }, {
        # Video, short url
        'url': 'https://www.svtplay.se/video/86dbVEq',
        'info_dict': {
            'id': '86dbVEq',
            'ext': 'mp4',
            'title': 'Anders Tegnell',
            'description': 'md5:05431a9636c9058f16385142611dcf75',
            'age_limit': 0,
            'duration': 1080,
            'thumbnail': 'https://www.svtstatic.se/image/custom/1144/55037207/1790262963?format=auto&chromaSubSampling=false&enableAvif=true&quality=85',
            'series': 'Anders Hansen möter',
            'episode': 'Anders Tegnell',
            'timestamp': 1791244800,
            'upload_date': '20261006',
        },
        'params': {'skip_download': 'dash fragment too small'},
    }, {
        # Video, protocol url
        'url': 'svt:86dbVEq',
        'info_dict': {
            'id': '86dbVEq',
            'ext': 'mp4',
            'title': 'Anders Tegnell',
            'description': 'md5:05431a9636c9058f16385142611dcf75',
            'age_limit': 0,
            'duration': 1080,
            'thumbnail': 'https://www.svtstatic.se/image/custom/1144/55037207/1790262963?format=auto&chromaSubSampling=false&enableAvif=true&quality=85',
            'series': 'Anders Hansen möter',
            'episode': 'Anders Tegnell',
            'timestamp': 1791244800,
            'upload_date': '20261006',
        },
        'params': {'skip_download': 'dash fragment too small'},
    }, {
        # Clip, full url
        'url': 'https://www.svtplay.se/klipp/KkAkXGY/trailer-for-arets-julkalender-den-ofrivillige-tomten',
        'info_dict': {
            'id': 'KkAkXGY',
            'ext': 'mp4',
            'title': 'Trailer för årets julkalender: Den ofrivillige tomten',
            'description': 'md5:678f0734f9b14a09c21c4cba2c89b9b5',
            'age_limit': 0,
            'duration': 127,
            'thumbnail': 'https://www.svtstatic.se/image/custom/1144/55440067/1795010547?format=auto&chromaSubSampling=false&enableAvif=true&quality=85',
            'series': 'Julkalendern: Den ofrivillige tomten',
            'episode': 'Trailer för årets julkalender: Den ofrivillige tomten',
            'timestamp': 1794841200,
            'upload_date': '20261116',
        },
        'params': {'skip_download': 'dash fragment too small'},
    }, {
        # Clip, short url
        'url': 'https://www.svtplay.se/klipp/KkAkXGY',
        'info_dict': {
            'id': 'KkAkXGY',
            'ext': 'mp4',
            'title': 'Trailer för årets julkalender: Den ofrivillige tomten',
            'description': 'md5:678f0734f9b14a09c21c4cba2c89b9b5',
            'age_limit': 0,
            'duration': 127,
            'thumbnail': 'https://www.svtstatic.se/image/custom/1144/55440067/1795010547?format=auto&chromaSubSampling=false&enableAvif=true&quality=85',
            'series': 'Julkalendern: Den ofrivillige tomten',
            'episode': 'Trailer för årets julkalender: Den ofrivillige tomten',
            'timestamp': 1794841200,
            'upload_date': '20261116',
        },
        'params': {'skip_download': 'dash fragment too small'},
    }, {
        # Clip, protocol url
        'url': 'svt:KkAkXGY',
        'info_dict': {
            'id': 'KkAkXGY',
            'ext': 'mp4',
            'title': 'Trailer för årets julkalender: Den ofrivillige tomten',
            'description': 'md5:678f0734f9b14a09c21c4cba2c89b9b5',
            'age_limit': 0,
            'duration': 127,
            'thumbnail': 'https://www.svtstatic.se/image/custom/1144/55440067/1795010547?format=auto&chromaSubSampling=false&enableAvif=true&quality=85',
            'series': 'Julkalendern: Den ofrivillige tomten',
            'episode': 'Trailer för årets julkalender: Den ofrivillige tomten',
            'timestamp': 1794841200,
            'upload_date': '20261116',
        },
        'params': {'skip_download': 'dash fragment too small'},
    }, {
        # Age-restricted video
        'url': 'https://www.svtplay.se/video/8Wv7wXp/gaslight/1-jag-alskar-dig',
        'info_dict': {
            'id': '8Wv7wXp',
            'ext': 'mp4',
            'title': '1. Jag älskar dig',
            'description': 'md5:7fb838f3bf43d7e9246c7b14df7a8ab0',
            'age_limit': 18,
            'duration': 2222,
            'thumbnail': 'https://www.svtstatic.se/image/custom/1144/50625252/1693903548?format=auto&chromaSubSampling=false&enableAvif=true&quality=85',
            'series': 'Gaslight',
            'episode': '1. Jag älskar dig',
            'timestamp': 1792368000,
            'upload_date': '20261019',
        },
        'params': {'skip_download': 'dash fragment too small'},
    }, {
        # Event live stream (geo-blocked, like all live streams)
        # Current and schedules line streams can be found via https://www.svtplay.se/kategori/sport?tab=schedule
        'url': 'https://www.svtplay.se/video/jVwRkGV/innebandy-vm-herrar/final',
        'info_dict': {
            'id': 'jVwRkGV',
            'ext': 'mp4',
            'title': r're:Final',
            'description': 'md5:da8893087fc7e0f5ac6384de00a64668',
            'age_limit': 0,
            'duration': 9600,
            'thumbnail': 'https://www.svtstatic.se/image/custom/1144/52182291/1732722364?format=auto&chromaSubSampling=false&enableAvif=true&quality=85',
            'series': 'Innebandy-VM: Herrar',
            'episode': 'Final',
            'timestamp': 1797174300,
            'upload_date': '20261213',
            'live_status': 'is_live',
        },
        'params': {'skip_download': True},
        'skip': 'Ended live stream, converted to a VOD',
    }, {
        # Channel live stream (geo-blocked, like all channels)
        'url': 'https://www.svtplay.se/kanaler/svt1',
        'info_dict': {
            'id': 'ch-svt1',
            'ext': 'mp4',
            'title': r're:svt1',
            'description': 'Alla SVT:s kanaler direktsända i SVT Play, med hela tv-tablån inom räckhåll.',
            'age_limit': 0,
            'thumbnail': 'https://australis.svtplay.se/bucket/play7/_next/static/media/fb_share.fcf35390.jpg',
            'series': 'Kanaler',
            'episode': 'svt1',
            'live_status': 'is_live',
        },
        'params': {'skip_download': True},
    }, {
        # SVT Barn video
        'url': 'https://www.svtbarn.se/lilla-aktuellt-och-lilla-aktuellt-skola/de-far-ny-hockeyserie/eakgJ6A',
        'info_dict': {
            'id': 'eakgJ6A',
            'ext': 'mp4',
            'title': 'De får ny hockeyserie',
            'description': 'md5:96615a5a46d737518095bd02d1e070b8',
            'age_limit': 0,
            'duration': 80,
            'thumbnail': 'https://www.svtstatic.se/image/wide/800/55624324/1796998104?quality=99&format=auto',
            'series': 'Lilla Aktuellt & Lilla Aktuellt skola',
            'episode': 'De får ny hockeyserie',
            'timestamp': 1797152404,
            'upload_date': '20261213',
        },
        'params': {'skip_download': 'dash fragment too small'},
    }]

    def _extract_video(self, video_info, video_id):
        is_live = dict_get(video_info, ('live', 'simulcast'), default=False)
        m3u8_protocol = 'm3u8' if is_live else 'm3u8_native'
        formats = []
        subtitles = {}
        for vr in video_info['videoReferences']:
            player_type = vr.get('playerType') or vr.get('format')
            vurl = vr['url']
            ext = determine_ext(vurl)
            if ext == 'm3u8':
                fmts, subs = self._extract_m3u8_formats_and_subtitles(
                    vurl, video_id,
                    ext='mp4', entry_protocol=m3u8_protocol,
                    m3u8_id=player_type, fatal=False)
                formats.extend(fmts)
                self._merge_subtitles(subs, target=subtitles)
            elif ext == 'f4m':
                formats.extend(self._extract_f4m_formats(
                    vurl + '?hdcore=3.3.0', video_id,
                    f4m_id=player_type, fatal=False))
            elif ext == 'mpd':
                fmts, subs = self._extract_mpd_formats_and_subtitles(
                    vurl, video_id, mpd_id=player_type, fatal=False)
                formats.extend(fmts)
                self._merge_subtitles(subs, target=subtitles)
            else:
                formats.append({
                    'format_id': player_type,
                    'url': vurl,
                })
        rights = try_get(video_info, lambda x: x['rights'], dict) or {}
        if not formats and rights.get('geoBlockedSweden'):
            self.raise_geo_restricted(
                'This video is only available in Sweden',
                countries=self._GEO_COUNTRIES, metadata_available=True)

        subtitle_references = dict_get(video_info, ('subtitles', 'subtitleReferences'))
        if isinstance(subtitle_references, list):
            for sr in subtitle_references:
                subtitle_url = sr.get('url')
                subtitle_lang = sr.get('language', 'sv')
                if subtitle_url:
                    sub = {
                        'url': subtitle_url,
                    }
                    if determine_ext(subtitle_url) == 'm3u8':
                        # XXX: no way of testing, is it ever hit?
                        sub['ext'] = 'vtt'
                    subtitles.setdefault(subtitle_lang, []).append(sub)

        title = video_info.get('title')

        series = video_info.get('programTitle')
        season_number = int_or_none(video_info.get('season'))
        episode = video_info.get('episodeTitle')
        episode_number = int_or_none(video_info.get('episodeNumber'))

        timestamp = unified_timestamp(rights.get('validFrom'))
        duration = int_or_none(dict_get(video_info, ('materialLength', 'contentDuration')))
        age_limit = None
        adult = dict_get(
            video_info, ('inappropriateForChildren', 'blockedForChildren'),
            skip_false_values=False)
        if adult is not None:
            age_limit = 18 if adult else 0

        return {
            'id': video_id,
            'title': title,
            'formats': formats,
            'subtitles': self._fixup_subtitles(subtitles),
            'duration': duration,
            'timestamp': timestamp,
            'age_limit': age_limit,
            'series': series,
            'season_number': season_number,
            'episode': episode,
            'episode_number': episode_number,
            'is_live': is_live,
        }

    @staticmethod
    def _fixup_subtitles(subtitles):
        # See: https://github.com/yt-dlp/yt-dlp/issues/14020
        fixed_subtitles = {}
        for lang, subs in subtitles.items():
            for sub in subs:
                fixed_lang = f'{lang}-forced' if 'text-open' in sub['url'] else lang
                fixed_subtitles.setdefault(fixed_lang, []).append(sub)
        return fixed_subtitles

    def _extract_by_video_id(self, video_id):
        data = self._download_json(
            f'https://api.svt.se/videoplayer-api/video/{video_id}',
            video_id, headers=self.geo_verification_headers())
        info_dict = self._extract_video(data, video_id)

        if not info_dict.get('title'):
            info_dict['title'] = traverse_obj(info_dict, 'episode', 'series')

        return info_dict

    def _real_extract(self, url):
        video_id, is_svt_proto, is_channel = self._match_valid_url(url).group(
            'id', 'is_svt_proto', 'is_channel')
        if is_channel:
            video_id = f'ch-{video_id}'
        if is_svt_proto:
            url = f'https://www.svtplay.se/video/{video_id}'
        webpage = self._download_webpage(url, video_id, fatal=False) or ''

        info_dict = self._extract_by_video_id(video_id)
        if not info_dict.get('title'):
            info_dict['title'] = re.sub(r'\s*\|\s*.+?$', '', self._og_search_title(webpage))
        if not info_dict.get('description'):
            info_dict['description'] = self._og_search_description(webpage, default=None)
        info_dict['thumbnail'] = self._og_search_thumbnail(webpage)

        return info_dict


class SVTSeriesIE(InfoExtractor):
    IE_NAME = 'svt:play:series'
    _VALID_URL = r'https?://(?:www\.)?svtplay\.se/(?P<id>[^/?&#]+)(?:.+?\btab=(?P<season_slug>[^&#]+))?'
    _TESTS = [{
        'url': 'https://www.svtplay.se/rederiet',
        'info_dict': {
            'id': 'jpmQYgn',
            'title': 'Rederiet',
            'description': 'md5:f71122f7cf2e52b643e75915e04cb83d',
        },
        'playlist_mincount': 318,
    }, {
        'url': 'https://www.svtplay.se/rederiet?tab=season-2-jpmQYgn',
        'info_dict': {
            'id': 'season-2-jpmQYgn',
            'title': 'Rederiet - Säsong 2',
            'description': 'md5:f71122f7cf2e52b643e75915e04cb83d',
        },
        'playlist_mincount': 12,
    }]

    @classmethod
    def suitable(cls, url):
        return False if SVTPlayIE.suitable(url) else super().suitable(url)

    def _real_extract(self, url):
        series_slug, season_id = self._match_valid_url(url).groups()

        series = self._download_json(
            'https://api.svt.se/contento/graphql', series_slug,
            'Downloading series page', query={
                'query': '''{
  listablesBySlug(slugs: ["%s"]) {
    associatedContent(include: [productionPeriod, season]) {
      items {
        item {
          ... on Episode {
            videoSvtId
          }
        }
      }
      id
      name
    }
    id
    longDescription
    name
    shortDescription
  }
}''' % series_slug,  # noqa: UP031
            })['data']['listablesBySlug'][0]

        season_name = None

        entries = []
        for season in series['associatedContent']:
            if not isinstance(season, dict):
                continue
            if season_id:
                if season.get('id') != season_id:
                    continue
                season_name = season.get('name')
            items = season.get('items')
            if not isinstance(items, list):
                continue
            for item in items:
                video = item.get('item') or {}
                content_id = video.get('videoSvtId')
                if not content_id or not isinstance(content_id, str):
                    continue
                entries.append(self.url_result(
                    'svt:' + content_id, SVTPlayIE.ie_key(), content_id))

        title = series.get('name')
        season_name = season_name or season_id

        if title and season_name:
            title = f'{title} - {season_name}'
        elif season_id:
            title = season_id

        return self.playlist_result(
            entries, season_id or series.get('id'), title,
            dict_get(series, ('longDescription', 'shortDescription')))


class SVTPageIE(InfoExtractor):
    IE_NAME = 'svt:page'
    _VALID_URL = r'https?://(?:www\.)?svt\.se(?P<path>/(?:[^/?#]+/)*(?P<id>[^/?&#]+))?'
    _TESTS = [{
        # Article with top video and inline video
        'url': 'https://www.svt.se/nyheter/lokalt/skane/viktor-18-forlorade-armar-och-ben-i-sepsis-vill-ateruppta-karaten-och-bli-svetsare',
        'info_dict': {
            'id': 'viktor-18-forlorade-armar-och-ben-i-sepsis-vill-ateruppta-karaten-och-bli-svetsare',
            'title': 'Viktor, 18, förlorade armar och ben i sepsis – vill återuppta karaten och bli svetsare',
        },
        'playlist_count': 2,
    }, {
        # Article with just top video
        'url': 'https://www.svt.se/nyheter/lokalt/skane/forsvarsmakten-om-trafikkaoset-pa-e22-kunde-inte-varit-dar-snabbare',
        'info_dict': {
            'id': 'forsvarsmakten-om-trafikkaoset-pa-e22-kunde-inte-varit-dar-snabbare',
            'title': 'Försvarsmakten om trafikkaoset på E22: Kunde inte varit där snabbare',
        },
        'playlist_count': 1,
    }, {
        # Article with just inline video
        'url': 'https://www.svt.se/nyheter/utrikes/granspolis-atalad-for-dodskjutningen-av-alex-pretti-i-minneapolis',
        'info_dict': {
            'id': 'granspolis-atalad-for-dodskjutningen-av-alex-pretti-i-minneapolis',
            'title': 'Gränspolis åtalad för dödskjutningen av Alex Pretti i Minneapolis',
        },
        'playlist_count': 1,
    }, {
        # Article with multiple inline videos
        'url': 'https://www.svt.se/nyheter/lokalt/ost/nyheter-fran-dagen-14-december-zt5ez7',
        'info_dict': {
            'id': 'nyheter-fran-dagen-14-december-zt5ez7',
            'title': 'Nyheter från dagen: 14 december',
        },
        'playlist_count': 3,
    }, {
        # Article with no videos
        'url': 'https://www.svt.se/sport/ishockey/bakom-masken-lehners-kamp-mot-mental-ohalsa',
        'info_dict': {
            'id': 'bakom-masken-lehners-kamp-mot-mental-ohalsa',
            'title': 'Bakom masken – Lehners kamp mot mental ohälsa',
        },
        'playlist_count': 0,
    }, {
        # Feed page
        'url': 'https://www.svt.se/sport/',
        'info_dict': {
            'id': 'sport',
            'title': 'Sport',
        },
        'playlist_mincount': 50,
    }, {
        # Main page
        'url': 'https://www.svt.se',
        'info_dict': {
            'id': 'nyheter',
            'title': 'Nyheter',
        },
        'playlist_mincount': 50,
    }, {
        # Main page with trailing slash
        'url': 'https://www.svt.se/',
        'only_matching': True,
    }]

    @classmethod
    def suitable(cls, url):
        return False if SVTPageVideoPlaylistIE.suitable(url) else super().suitable(url)

    def _real_extract(self, url):
        display_id, path = self._match_valid_url(url).group('id', 'path')
        if not display_id:
            # Main page is secretly a feed page
            return self.url_result('https://www.svt.se/nyheter', self)

        data = self._download_json(
            f'https://australis.svt.se/newsapps/bff-v12/content{path}', display_id)

        def entries():
            for video_id in set(traverse_obj(data, (
                'items', ..., ('video', ('videos', ...)), 'svtId', {str},
            ))):
                yield self.url_result(
                    f'svt:{video_id}', SVTPlayIE, video_id,
                    # Prior versions extracted videos directly rather than delegating to svt:play
                    _old_archive_ids=[make_archive_id(self, video_id)])

        return self.playlist_result(
            entries(), display_id, traverse_obj(
                data, ('metadata', (('saveArticleModel', 'title'), 'pageTitle'), {str}, any)))


class SVTPageVideoPlaylistIE(InfoExtractor):
    IE_NAME = 'svt:page:playlist'
    _VALID_URL = r'https?://(?:www\.)?svt\.se(?P<path>/(?:[^/?#]+/)video/(?:[^/?#]+/)(?P<id>[^/?#]+))'
    _TESTS = [{
        'url': 'https://www.svt.se/nyheter/video/7fa065e7711b1b62-personal-pa-hunddagis-larmar-skulle-ljuga-for-agarna/46axpn',
        'info_dict': {
            'id': '46axpn',
        },
        'playlist_mincount': 80,
    }]

    def _real_extract(self, url):
        display_id, path = self._match_valid_url(url).group('id', 'path')
        data = self._download_json(
            'https://australis.svt.se/newsapps/bff-v12/videoArticlePlaylist/'
            f'{display_id}/{urllib.parse.quote(path, safe="")}', display_id)

        def entries():
            for item in traverse_obj(data, ('videoPlaylistItems', lambda _, v: v['svtId'])):
                yield self.url_result(
                    f'svt:{item["svtId"]}', SVTPlayIE, item['svtId'], **traverse_obj(item, {
                        'title': ('title', 'text', {str}),
                        'description': ('description', 'text', {str}),
                    }))

        return self.playlist_result(entries(), display_id)
