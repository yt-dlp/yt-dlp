import re

from .common import InfoExtractor


class EteatruIE(InfoExtractor):
    _VALID_URL = r'https?://eteatru\.ro/spectacole/.*-id(?P<id>[0-9]+).html'
    _TESTS = [{
        'url': 'https://eteatru.ro/spectacole/peripetiile-soldatului-vejk-id119.html',
        'md5': '286a3a9a740f1f1b2060ed10b3559b24',
        'info_dict': {
            'id': '119',
            'ext': 'mp3',
            'title': 'Peripeţiile soldatului Švejk',
            'description': 'Cu o minte simplă și un curaj nebănuit, Švejk înfruntă războiul râzând. Dar cine e, de fapt — un idiot autentic sau cel mai isteț dintre toți?',
        },
    }, {
        'url': 'https://eteatru.ro/spectacole/boemii-id502.html',
        'md5': '34fe1e438b95d83b0899e9140d06ed16',
        'info_dict': {
            'id': '502',
            'ext': 'mp3',
            'title': 'Boemii',
            'description': '',
        },
    }, {
        'url': 'https://eteatru.ro/spectacole/thaliafest-imagini-sonore-de-la-sectiunea-spectacole-lectura-fits-2024-id430.html',
        'info_dict': {
            'id': '430',
            'title': 'Thaliafest Imagini sonore de la secțiunea spectacole lectura FITS 2024',
            'description': '',
        },
        'playlist_count': 7,
    }, {
        'url': 'https://eteatru.ro/spectacole/patimile-dupa-iov-id183.html',
        'info_dict': {
            'id': '183',
            'title': 'Patimile după Iov',
            'description': 'Saga unei familii de basarabeni, pe fundalul istoriei Basarabiei. Sunt prezentate câteva generații ale dinastiei Iovilor: de la stră-străbunicul Ioan Iov, care a votat Unirea Principatelor in 1859, până la ultimul vlăstar, Mitru, ziarist care transmite știri pentru Europa Liberă, în toiul luptelor cu separatiștii transnistreni.',
        },
        'playlist_count': 3,
    }]

    def _real_extract(self, url):
        audio_id = self._match_id(url)
        webpage = self._download_webpage(url, audio_id)
        title = self._html_search_regex(r'<h1 class="player__titlu">(.+?)</h1>', webpage, 'title')
        urls = []
        regex = re.compile(r'player__btn.*data-id="([0-9]+)".*data-src="(.+\.mp3)".*data-title="([^"]*)"')
        base_url = 'https://eteatru.ro'

        for url in regex.findall(webpage):
            urls.append(url)

        if len(urls) == 2:
            # There is a trailer we do not need.
            del urls[1]
        elif len(urls) > 1 and urls[0][0] == urls[1][0]:
            # This is a playlist with no trailer. The first audio URL is duplicated.
            del urls[0]
        elif len(urls) > 2 and urls[0][0] == urls[2][0]:
            # This is a playlist with a trailer.
            del urls[0]
            del urls[0]

        info = {
            'id': audio_id,
            'title': title,
            'description': self._html_search_regex(r'<p class="player__descriere">(.+?)</p>', webpage, 'description', ''),
        }

        if len(urls) == 1:
            info['url'] = base_url + urls[0][1]
        elif len(urls) > 1:
            info['_type'] = 'playlist'
            info['entries'] = [
                {
                    'id': url[0],
                    'url': base_url + url[1],
                    'title': url[2],
                    'ext': 'mp3',
                } for url in urls]

        return info
