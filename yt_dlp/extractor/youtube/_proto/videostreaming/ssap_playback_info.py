from __future__ import annotations

from yt_dlp.dependencies import protobug


class AdState(protobug.Enum, strict=False):
    UNKNOWN = 0
    TIMEOUT = 1
    RATECONTROL = 2
    SERVER_ERROR = 3
    DELETED = 4
    WAITING = 5
    READY = 6
    SSDISABLED = 7
    INACTIVE = 8
    SSDISABLED_USTREAMER = 9
    SSDISABLED_NO_CONFIG = 10
    RATECONTROL_CLIENT = 11
    NO_DAI_CONFIG_RETURNED_IN_GAB = 12
    CACHE_MISS = 13


@protobug.message
class SsapPlaybackInfo:
    cuepoint_id: protobug.String | None = protobug.field(7, default=None)
    state: AdState | None = protobug.field(8, default=None)
    start_time_ms: protobug.Int64 | None = protobug.field(10, default=None)
    duration_ms: protobug.Int64 | None = protobug.field(11, default=None)
