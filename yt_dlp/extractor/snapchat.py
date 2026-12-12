from .common import InfoExtractor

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
            'width' : 540,
            'height' : 960,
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
            'width' : 540,
            'height' : 960,
            'view_count': int,
            'like_count': int,
            'comment_count' : int,
        },
    }]

    def _real_extract(self, url):
        video_id = self._match_id(url)
        webpage = self._download_webpage(url, video_id)
        video_data = self._search_json_ld(webpage, video_id, expected_type='VideoObject', default={})
        
        return {
            'id': video_id,
            **video_data,
            'ext': 'mp4',   
        }
