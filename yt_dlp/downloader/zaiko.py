import http.server
import json
import re
import secrets
import threading
import time
import urllib.parse

from .common import FileDownloader
from .external import FFmpegFD
from ..networking import Request
from ..networking.exceptions import HTTPError, RequestError
from ..utils import (
    ReExtractInfo,
    int_or_none,
    jwt_decode_hs256,
    try_call,
    url_or_none,
)
from ..utils.traversal import traverse_obj


class ZaikoFD(FileDownloader):
    @staticmethod
    def _playback_source(url):
        parts = urllib.parse.urlsplit(url)
        if parts.scheme not in ('http', 'https') or not parts.hostname:
            raise ValueError('Invalid playback URL')

        for match in re.finditer(r'/(?:[^/.]+\.)?([^/.]+\.[^/.]+\.[^/.]+)(?=/)', parts.path):
            payload = try_call(jwt_decode_hs256, args=(match[1],), expected_type=dict)
            if payload is not None:
                end = match.end() + 1
                root = parts._replace(path=parts.path[:end], query='', fragment='').geturl()
                master = urllib.parse.urlunsplit(('', '', parts.path[end:], parts.query, ''))
                return root, master, int_or_none(payload.get('exp'))
        raise ValueError('Missing or invalid playback JWT')

    @staticmethod
    def _refresh_deadline(expires, *, unchanged=False):
        if expires is None:
            return float('inf')
        remaining = expires - time.time()
        if unchanged:
            return time.monotonic() + max(30, remaining - 120)
        return time.monotonic() + min(remaining / 2, max(10, remaining - 120))

    def real_download(self, filename, info_dict):
        opts = info_dict.get('downloader_options') or {}
        api_url = opts.get('playback_api_url')
        playback_url = opts.get('playback_url')
        if not api_url or not playback_url:
            raise ReExtractInfo('Missing playback or refresh URL', expected=True)

        video_url = info_dict['url']
        source = try_call(self._playback_source, args=(playback_url,))
        if not source or not video_url.startswith(source[0]):
            self.report_error('Invalid playback URL')
            return False

        headers = {**(info_dict.get('http_headers') or {}), 'Accept-Encoding': 'identity'}
        root, master, expires = source
        media = video_url.removeprefix(root)
        refresh_at = self._refresh_deadline(expires)
        retry_at = float('-inf')
        refresh_lock = threading.Lock()
        failed_lock = threading.Lock()
        failed = set()
        prefix = f'/{secrets.token_urlsafe(12)}/'

        def refresh(reason):
            nonlocal root, expires, refresh_at, retry_at
            try:
                with self.ydl.urlopen(Request(api_url, headers=headers)) as response:
                    new_url = traverse_obj(response, (
                        {json.load}, 'playback_url', {url_or_none}))
                if not new_url:
                    raise ValueError('No playback URL in response')
                new_root, new_master, new_exp = self._playback_source(new_url)
                if new_master != master or (
                    new_exp is not None and new_exp <= time.time()
                ):
                    raise ValueError('Invalid refreshed playback URL')
            except (RequestError, ValueError) as err:
                if isinstance(err, HTTPError):
                    err.close()
                self.report_warning(f'Failed to refresh playback URL ({reason})')
                refresh_at = time.monotonic() + 30
            else:
                self.write_debug(
                    f'ZAIKO refresh: reason={reason}, '
                    f'URL changed={new_root != root}, expiry changed={new_exp != expires}')
                refresh_at = self._refresh_deadline(new_exp, unchanged=new_exp == expires)
                root, expires = new_root, new_exp
            retry_at = time.monotonic() + 10

        def open_resource(resource):
            with refresh_lock:
                if time.monotonic() >= refresh_at:
                    refresh('scheduled')
                current = root

            try:
                return self.ydl.urlopen(Request(current + resource, headers=headers))
            except HTTPError as err:
                if err.status not in (401, 403):
                    raise
                with refresh_lock:
                    if current == root and time.monotonic() >= retry_at:
                        refresh(f'HTTP {err.status}')
                    if current == root:
                        raise
                    current = root
                err.close()
            return self.ydl.urlopen(Request(current + resource, headers=headers))

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'

            def log_message(self, *args):
                pass

            def do_GET(self):
                target = self.path.removeprefix(local_url).partition('#')[0]
                if not target.startswith(prefix):
                    return self.send_error(404)
                resource = target[len(prefix):]
                path = urllib.parse.unquote(resource.partition('?')[0])
                if not path or '\\' in path or '..' in path.split('/'):
                    return self.send_error(404)

                self.sent_headers = False
                try:
                    with open_resource(resource) as response:
                        self.forward(response, resource)
                except (RequestError, ValueError) as err:
                    with failed_lock:
                        failed.add(resource)
                    self.close_connection = True
                    status = 502
                    if isinstance(err, HTTPError):
                        status = err.status
                        err.close()
                    if not self.sent_headers:
                        self.send_error(status)
                except ConnectionError:
                    self.close_connection = True

            def forward(self, response, resource):
                length = int_or_none(response.headers.get('Content-Length'))
                if length == 0:
                    if response.read(1):
                        raise RequestError('Response body length mismatch')
                    with failed_lock:
                        failed.discard(resource)
                self.send_response(response.status)
                if content_type := response.headers.get('Content-Type'):
                    self.send_header('Content-Type', content_type)
                if length is None:
                    self.send_header('Connection', 'close')
                else:
                    self.send_header('Content-Length', str(length))
                self.end_headers()
                self.sent_headers = True
                if length == 0:
                    return

                written = 0
                while chunk := response.read(128 * 1024):
                    written += len(chunk)
                    if length is not None and written >= length:
                        break
                    self.wfile.write(chunk)
                if length is not None and (
                    written != length or (chunk and response.read(1))
                ):
                    raise RequestError('Response body length mismatch')

                with failed_lock:
                    failed.discard(resource)
                if chunk:
                    self.wfile.write(chunk)

        hook_progress = self._hook_progress

        class RelayFD(FFmpegFD):
            get_basename = FFmpegFD.get_basename

            def _hook_progress(self, status, _):
                hook_progress(status, info_dict)

            def _call_downloader(self, tmpfilename, info_dict):
                result = super()._call_downloader(tmpfilename, info_dict)
                if result is False:
                    return 1
                with failed_lock:
                    if result or not failed:
                        return result
                self.report_error('Incomplete stream download')
                return 1

        with http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server:
            local_url = f'http://127.0.0.1:{server.server_port}'
            threading.Thread(target=server.serve_forever, args=(0.1,), daemon=True).start()
            try:
                return RelayFD(
                    self.ydl, {**self.params, 'proxy': local_url},
                ).real_download(filename, {
                    **info_dict,
                    'url': f'{local_url}{prefix}{media}',
                    'protocol': 'm3u8',
                    'http_headers': None,
                    'requested_formats': None,
                })
            finally:
                server.shutdown()
