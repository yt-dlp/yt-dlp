import base64
import datetime as dt
import json
import re
import time
import urllib.parse

from .common import InfoExtractor
from ..utils import (
    ExtractorError,
    clean_html,
    extract_attributes,
    parse_iso8601,
    try_call,
    url_or_none,
)
from ..utils.traversal import (
    find_element,
    require,
    traverse_obj,
)


class ZaikoBaseIE(InfoExtractor):
    def _download_real_webpage(self, url, video_id):
        webpage, urlh = self._download_webpage_handle(url, video_id)
        final_url = urlh.url
        if 'zaiko.io/login' in final_url:
            self.raise_login_required()
        elif '/_buy/' in final_url:
            raise ExtractorError('No ticket for this event', expected=True)
        return webpage


class ZaikoIE(ZaikoBaseIE):
    IE_NAME = 'zaiko'
    IE_DESC = 'ZAIKO'

    _HEADERS = {
        'Origin': 'https://live.zaiko.services',
        'Referer': 'https://live.zaiko.services/',
    }
    _VALID_URL = r'https?://(?:[\w-]+\.)?zaiko\.io/event/(?P<event_id>\d+)/stream/\d+/(?P<id>\d+)'
    _TESTS = [{
        'url': 'https://zaiko.io/event/369121/stream/153826/156172',
        'info_dict': {
            'id': '156172',
            'ext': 'mp4',
            'title': '【ZAIKO】視聴テスト用イベント',
            'alt_title': 'ZAIKO STREAMING TEST',
            'live_status': 'was_live',
            'release_date': '20250106',
            'release_timestamp': 1736132400,
            'series': '【ZAIKO】視聴テスト用イベント',
            'series_id': '369121',
            'thumbnail': r're:https?://.+',
            'uploader': 'ZCS_Ops',
            'uploader_id': 'cs-strmngopstest',
        },
        'params': {'skip_download': 'm3u8'},
    }, {
        'url': 'https://zaiko.io/event/387059/stream/216509/172102',
        'info_dict': {
            'id': '172102',
            'ext': 'mp4',
            'title': '天音ゆかりと小鹿なおのTAI GAME!!',
            'alt_title': '配信',
            'genres': 'count:1',
            'live_status': 'was_live',
            'release_date': '20261211',
            'release_timestamp': 1796983200,
            'series': '天音ゆかりと小鹿なおのTAI GAME!!',
            'series_id': '387059',
            'thumbnail': r're:https?://.+',
            'uploader': 'ボイスガレッジチャンネル',
            'uploader_id': 'voicegarage',
        },
        'params': {'skip_download': 'm3u8'},
        'skip': 'Paid video',
    }]

    def _real_extract(self, url):
        event_id, video_id = self._match_valid_url(url).group('event_id', 'id')
        webpage = self._download_real_webpage(url, video_id)
        props = traverse_obj(webpage, (
            {find_element(tag='script', attr='data-page', value='app')},
            {json.loads}, 'props', {dict}, {require('page data')}))

        player_url = traverse_obj(props, (
            'streamAccess', 'videoSource', {url_or_none}, {require('player URL')}))
        player_page = self._download_webpage(
            player_url, video_id, headers={'Referer': 'https://zaiko.io/'})
        player_data = traverse_obj(player_page, (
            {find_element(tag='script', id='player-data')},
            {json.loads}, {dict}, {require('player data')}))

        event_info = traverse_obj(player_data, (
            'event_info', {dict}, {require('event info')}))
        status = traverse_obj(event_info, ('status', {str}))
        live_status = {
            'live': 'is_live',
            'vod': 'was_live',
            'waiting': 'is_upcoming',
        }.get(status)

        release_timestamp = traverse_obj(props, ('stream', 'start', 'iso', {parse_iso8601}))
        if live_status == 'is_upcoming':
            msg = 'This livestream has not started yet'
            if release_timestamp and time.time() < release_timestamp:
                start_time = dt.datetime.fromtimestamp(
                    release_timestamp, dt.UTC,
                ).astimezone().strftime('%Y-%m-%d %H:%M:%S %Z')
                msg = f'This livestream is scheduled to start at {start_time}'
            self.raise_no_formats(msg, expected=True)

            return {
                'id': video_id,
                'live_status': live_status,
                'release_timestamp': release_timestamp,
            }

        if live_status not in ('is_live', 'was_live'):
            err_msg = {
                'archiving': 'VOD is still being processed',
                'cancelled': 'Event has been cancelled',
                'deleted': 'Event has ended',
                'deleting': 'Event has ended',
                'disconnected': 'Stream has been disconnected',
                'error': 'Event has ended',
                'live_to_disconnected': 'Stream has been disconnected',
            }.get(status)

            raise ExtractorError(
                err_msg or f'Unknown status: {status}', expected=err_msg is not None)

        playback_api_url = None
        if traverse_obj(event_info, ('is_jwt_protected', {bool})):
            playback_api_url = traverse_obj(event_info, (
                'jwt_token_url', {url_or_none}, {require('playback API URL')}))
            playback_data = self._download_json(
                playback_api_url, video_id, headers=self._HEADERS)
            m3u8_url = traverse_obj(playback_data, (
                'playback_url', {url_or_none}, {require('signed m3u8 URL')}))
        else:
            m3u8_url = traverse_obj(event_info, (
                'endpoint', {url_or_none}, {require('m3u8 URL')}))

        formats = self._extract_m3u8_formats(
            m3u8_url, video_id, 'mp4',
            entry_protocol='zaiko' if playback_api_url else 'm3u8_native',
            live=live_status == 'is_live', headers=self._HEADERS)
        for fmt in formats:
            if fmt.get('width') and fmt.get('height'):
                fmt['format_id'] = f'{min(fmt["width"], fmt["height"])}p'

        return {
            'id': video_id,
            'downloader_options': {
                'playback_api_url': playback_api_url,
                'playback_url': m3u8_url,
            } if playback_api_url else {},
            'formats': formats,
            'http_headers': self._HEADERS,
            'live_status': live_status,
            'release_timestamp': release_timestamp,
            'series_id': event_id,
            **traverse_obj(props, {
                'alt_title': ('stream', 'name', {clean_html}, filter),
                'uploader': ('profile', ('brandName', 'name'), {clean_html}, filter, any),
            }),
            **traverse_obj(props, ('event', {
                'genres': ('genres', ..., {clean_html}, filter, all, filter),
                'series': ('name', {clean_html}, filter),
                'uploader_id': (
                    'itemUrl', {url_or_none}, {lambda url: re.fullmatch(
                        r'([\w-]+)\.zaiko\.io', urllib.parse.urlsplit(url).hostname or '',
                    )}, 1,
                ),
            })),
            **traverse_obj(event_info, {
                'title': ('title', {clean_html}, filter),
                'thumbnail': ('poster_url', {url_or_none}),
            }),
        }


class ZaikoETicketIE(ZaikoBaseIE):
    _VALID_URL = r'https?://(?:www\.)?zaiko\.io/account/eticket/(?P<id>[\w=-]{49})(?:[/?#]|$)'
    _TESTS = [{
        'url': 'https://zaiko.io/account/eticket/TZjMwMzQ2Y2EzMXwyMDIzMDYwNzEyMTMyNXw1MDViOWU2Mw==',
        'only_matching': True,
    }]

    def _real_extract(self, url):
        ticket_id = self._match_id(url)
        ticket_id = try_call(
            lambda: base64.urlsafe_b64decode(ticket_id[1:]).decode().replace('|', '-')) or ticket_id

        webpage = self._download_real_webpage(url, ticket_id)
        eticket = extract_attributes(self._search_regex(
            r'(<eticket\b[^>]+>)', webpage, 'eticket'))

        return self.playlist_result([
            self.url_result(stream, ZaikoIE)
            for stream in traverse_obj(eticket, (
                ':streams', {json.loads}, ..., 'url', {url_or_none},
            ))
        ], ticket_id, **traverse_obj(eticket, (':ticket-details', {json.loads}, {
            'title': ('event_name', {clean_html}, filter),
            'thumbnail': ('event_img_url', {url_or_none}),
        })))
