from .common import InfoExtractor
from ..utils import (
    ExtractorError,
    url_or_none,
)
from ..utils.traversal import traverse_obj
import json


class HypnotubeIE(InfoExtractor):
    _VALID_URL = r"https?://(?:www\.)?hypnotube\.com/video/(?P<id>[^/?#]+)\.html"
    _TESTS = [
        {
            "url": "https://hypnotube.com/video/you-still-think-you-can-escape-13031.html",
            "info_dict": {
                "id": "you-still-think-you-can-escape-13031",
                "ext": "mp4",
                "title": "You Still Think You Can Escape",
                "description": "You Still Think You Can Escape: New video I found. 6 min video. Tags: Escape",
            },
        }
    ]

    def _real_extract(self, url):
        video_id = self._match_id(url)
        payload = {
            "languages": ["en-US"],
            "timeZone": "America/Los_Angeles",
        }

        self._request_webpage(
            "https://hypnotube.com/age-gate",
            video_id,
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
        )
        webpage = self._download_webpage(url, video_id)

        json_ld = self._search_json_ld(webpage, video_id, expected_type="VideoObject")
        info = traverse_obj(
            json_ld,
            {
                "title": ("title", {str}),
                "description": ("description", {str}),
                "url": ("url", {url_or_none}),
            },
        )
        print(info["description"])
        return {
            "id": video_id,
            "title": info["title"],
            "description": info["description"],
            "formats": [
                {
                    "format_id": "http",
                    "url": info["url"],
                    "ext": "mp4",
                }
            ],
        }
