from __future__ import annotations

import dataclasses
import enum
import importlib.util
import json

import pytest

from yt_dlp.extractor.youtube.jsc.provider import (
    JsChallengeRequest,
    JsChallengeType,
    JsChallengeProviderResponse,
    JsChallengeResponse,
    NChallengeInput,
    NChallengeOutput,
    SigChallengeInput,
    SigChallengeOutput,
)
from yt_dlp.extractor.youtube.jsc._builtin.bun import BunJCP
from yt_dlp.extractor.youtube.jsc._builtin.deno import DenoJCP
from yt_dlp.extractor.youtube.jsc._builtin.node import NodeJCP
from yt_dlp.extractor.youtube.jsc._builtin.quickjs import QuickJSJCP
from yt_dlp.extractor.youtube.jsc._builtin.javascriptcore import JavaScriptCoreJCP


_has_ejs = bool(importlib.util.find_spec('yt_dlp_ejs'))
pytestmark = pytest.mark.skipif(not _has_ejs, reason='yt-dlp-ejs not available')


class Variant(enum.Enum):
    main = 'player_ias.vflset/en_US/base.js'
    tcc = 'player_ias_tcc.vflset/en_US/base.js'
    tce = 'player_ias_tce.vflset/en_US/base.js'
    es6 = 'player_es6.vflset/en_US/base.js'
    es6_tcc = 'player_es6_tcc.vflset/en_US/base.js'
    es6_tce = 'player_es6_tce.vflset/en_US/base.js'
    tv = 'tv-player-ias.vflset/tv-player-ias.js'
    tv_tcc = 'tv-player-ias-tcc.vflset/tv-player-ias-tcc.js'
    tv_tce = 'tv-player-ias-tce.vflset/tv-player-ias-tce.js'
    tv_es6 = 'tv-player-es6.vflset/tv-player-es6.js'
    tv_es6_tcc = 'tv-player-es6-tcc.vflset/tv-player-es6-tcc.js'
    tv_es6_tce = 'tv-player-es6-tce.vflset/tv-player-es6-tce.js'
    phone = 'player-plasma-ias-phone-en_US.vflset/base.js'
    phone_tcc = 'player-plasma-ias-phone-tcc-en_US.vflset/base.js'
    phone_tce = 'player-plasma-ias-phone-tce-en_US.vflset/base.js'
    plasma_es6 = 'player-plasma-es6-en_US.vflset/base.js'
    plasma_es6_tcc = 'player-plasma-es6-tcc-en_US.vflset/base.js'
    plasma_es6_tce = 'player-plasma-es6-tce-en_US.vflset/base.js'
    embed = 'player_embed.vflset/en_US/base.js'
    embed_tcc = 'player_embed_tcc.vflset/en_US/base.js'
    embed_tce = 'player_embed_tce.vflset/en_US/base.js'
    embed_es6 = 'player_embed_es6.vflset/en_US/base.js'
    embed_es6_tcc = 'player_embed_es6_tcc.vflset/en_US/base.js'
    embed_es6_tce = 'player_embed_es6_tce.vflset/en_US/base.js'
    house = 'house_brand_player.vflset/en_US/base.js'
    house_es6 = 'house_brand_player_es6.vflset/en_US/base.js'
    tcl = 'player_ias_tcl.vflset/en_US/base.js'
    es6_tcl = 'player_es6_tcl.vflset/en_US/base.js'
    tv_tcl = 'tv-player-ias-tcl.vflset/tv-player-ias-tcl.js'
    tv_es6_tcl = 'tv-player-es6-tcl.vflset/tv-player-es6-tcl.js'
    phone_tcl = 'player-plasma-ias-phone-tcl-en_US.vflset/base.js'
    plasma_es6_tcl = 'player-plasma-es6-tcl-en_US.vflset/base.js'
    embed_tcl = 'player_embed_tcl.vflset/en_US/base.js'
    embed_es6_tcl = 'player_embed_es6_tcl.vflset/en_US/base.js'


@dataclasses.dataclass
class Challenge:
    player: str
    variant: Variant
    type: JsChallengeType
    values: dict[str, str] = dataclasses.field(default_factory=dict)

    def url(self, /):
        return f'https://www.youtube.com/s/player/{self.player}/{self.variant.value}'


def hex_to_sig(value):
    return bytes.fromhex(value).decode()


CHALLENGES: list[Challenge] = [
    # 20790
    Challenge('3661b2b3', Variant.tv, JsChallengeType.N, {
        'rYKKd90cGmViBQaX': 'tgcTVQWa8TJ',
    }),
    Challenge('3661b2b3', Variant.tv, JsChallengeType.SIG, {
        '000102030405060708090A0B0C0D0E0F101112131415161718191A1B1C1D1E1F202122232425262728292A2B2C2D2E2F303132333435363738393A3B3C3D3E3F404142434445464748494A4B4C4D4E4F505152535455565758595A5B5C5D5E5F606162636465666768696A':
            '696867666564636261605F5E5D5C5B5A595857565554535251504F4E4D4C4B4A494847464544434241403F3E3D023B3A393837363534333231302F2E2D2C2B2A292827262524232221201F1E1D1C1B1A191817161514131211100F0E0D0C0B0A0908070605',
    }),
    # 20790001 (*tcl)
    Challenge('3661b2b3', Variant.tcl, JsChallengeType.N, {
        'rYKKd90cGmViBQaX': '40yTxc5suauj',
    }),
    Challenge('3661b2b3', Variant.tcl, JsChallengeType.SIG, {
        '000102030405060708090A0B0C0D0E0F101112131415161718191A1B1C1D1E1F202122232425262728292A2B2C2D2E2F303132333435363738393A3B3C3D3E3F404142434445464748494A4B4C4D4E4F505152535455565758595A5B5C5D5E5F606162636465666768696A':
            '2E0102030405060708090A0B0C0D0E0F101112131415161718191A1B1C1D1E1F202122232425262728292A2B2C2D002F3031326A3435363738393A3B3C3D3E3F694142434445464748494A4B4C4D4E4F505152535455565758595A5B5C5D5E5F6061626364656667',
    }),
]

requests: list[JsChallengeRequest] = []
responses: list[JsChallengeProviderResponse] = []
for test in CHALLENGES:
    input_type, output_type = {
        JsChallengeType.N: (NChallengeInput, NChallengeOutput),
        JsChallengeType.SIG: (SigChallengeInput, SigChallengeOutput),
    }[test.type]

    if test.type == JsChallengeType.SIG:
        test.values = {hex_to_sig(k): hex_to_sig(v) for k, v in test.values.items()}

    request = JsChallengeRequest(test.type, input_type(test.url(), list(test.values.keys())), test.player)
    requests.append(request)
    responses.append(JsChallengeProviderResponse(request, JsChallengeResponse(test.type, output_type(test.values))))


@pytest.fixture(params=[BunJCP, DenoJCP, NodeJCP, QuickJSJCP, JavaScriptCoreJCP])
def jcp(request, ie, logger):
    obj = request.param(ie, logger, None)
    if not obj.is_available():
        pytest.skip(f'{obj.PROVIDER_NAME} is not available')
    obj.is_dev = True
    return obj


@pytest.mark.download
def test_bulk_requests(jcp):
    assert list(jcp.bulk_solve(requests)) == responses


@pytest.mark.download
def test_using_cached_player(jcp):
    first_player_requests = requests[:3]
    player = jcp._get_player(first_player_requests[0].video_id, first_player_requests[0].input.player_url)
    initial = json.loads(jcp._run_js_runtime(jcp._construct_stdin(player, False, first_player_requests)))
    preprocessed = initial.pop('preprocessed_player')
    result = json.loads(jcp._run_js_runtime(jcp._construct_stdin(preprocessed, True, first_player_requests)))

    assert initial == result
