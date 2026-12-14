from .common import InfoExtractor
from ..utils import int_or_none, unified_timestamp, url_or_none
from ..utils.traversal import traverse_obj
import re

class SnapchatSpotlightIE(InfoExtractor):
    _VALID_URL = r'https?://(?:www\.)?snapchat\.com/(?:@[^/]+/)?spotlight/(?P<id>\w+)'

    _TESTS = [{
        'url': 'https://www.snapchat.com/@noe1-9/spotlight/W7_EDlXWTBiXAEEniNoMPwAAYcXpzc2t0Znh1AaCMwrDiAaCMwrDHAAAAAQ',
        'md5': 'e9d4ef0c2868dca6f112883936a79870',
        'info_dict': {
            'id': 'W7_EDlXWTBiXAEEniNoMPwAAYcXpzc2t0Znh1AaCMwrDiAaCMwrDHAAAAAQ',
            'ext': 'mp4',
            'title': 'Reaching the Summit Together',
            'description': "A heartwarming family moment captured at sunset. A man and woman sit on a grassy hilltop, celebrating with their young daughter after reaching 'The final goal.' The child runs towards them, and they embrace joyfully, sharing a tender moment against a breathtaking mountain backdrop.",
            'thumbnail': r're:https://bolt-gcdn.sc-cdn\.net/x/XPu2JQIKzvrUBhRuG6HwR\.256\.IRZXSOY',
            'duration': 8,
            'timestamp': 1789067964,
            'upload_date': '20260910',
            'width': 540,
            'height': 960,
            'like_count': int,
            'view_count': int,
            'comment_count': int,
        },
    }, {
        'url': 'https://www.snapchat.com/spotlight/W7_EDlXWTBiXAEEniNoMPwAAYcW5iYWZpbndqAZy8Lk5cAZy8Lj8_AAAAAQ',
        'md5': '0c4d1393feda3d2bef8540ace1d5f204',
        'info_dict': {
            'id': 'W7_EDlXWTBiXAEEniNoMPwAAYcW5iYWZpbndqAZy8Lk5cAZy8Lj8_AAAAAQ',
            'ext': 'mp4',
            'title': "Emmie Reacts to Rick Astley's 'Never Gonna Give You Up'",
            'description': "This video features a reaction from Emmie to the classic Rick Astley music video for 'Never Gonna Give You Up'. The screen is split, showing Emmie's real-time facial expressions in a circular frame at the top while the full music video plays in a larger square below. The iconic 'YOU'VE BEEN RICK-ROLLED' text overlay appears during the clip. The visual style includes dynamic transitions and a textured purple background, creating an engaging and nostalgic viewing experience.",
            'thumbnail': r're:https://cf-st.sc-cdn\.net/d/aDspa8lriZb1m6Wbc60kk\.256\.IRZXSOY',
            'duration': 21,
            'timestamp': 1772683673,
            'upload_date': '20260305',
            'width': 540,
            'height': 960,
            'view_count': int,
            'like_count': int,
            'comment_count': int,
        },
    }]

    def _real_extract(self, url):
        video_id = self._match_id(url)
        webpage = self._download_webpage(url, video_id)

        next_f_data = ''.join(
            self._search_json(
            r'self\.__next_f\.push\(\[\s*1\s*,', script, 'next_f chunk',
            video_id, fatal=False, default='')
            for script in re.findall(r'<script[^>]*>(.*?)</script>', webpage, re.S)
            if 'self.__next_f.push([1,' in script)
        video = self._search_json(
            r'"video"\s*:', next_f_data, 'video', video_id, default={})
        
        json_ld = self._search_json_ld(webpage, video_id, expected_type='VideoObject', default={})

        info = traverse_obj(video, {
            'url': ('videoUrl', {url_or_none}),
            'thumbnail': ('posterUrl', {url_or_none}),
            'timestamp': ('uploadTimestampMs', {int_or_none}, {lambda x: x // 1000 if x is not None else None}),
            'uploader': ('postingUsername', {str}),
            'uploader_id': ('postingBusinessProfileId', {str}),
            'creator': ('creatorName', {str}),
            'view_count': ('viewCount', {int_or_none}),
            'like_count': ('likeCount', {int_or_none}),
            'comment_count': ('commentCount', {int_or_none}),
            'repost_count': ('shareCount', {int_or_none}),
        })

        
        return {
            **json_ld,
            **info,
            'id': video_id,
            'ext': 'mp4',
        }
