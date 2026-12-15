#!/usr/bin/env python3

# Allow direct execution
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from yt_dlp.webvtt import Magic, parse_fragment


class TestWebVtt(unittest.TestCase):
    def test_partial_timestamp_map(self):
        # X-TIMESTAMP-MAP may carry only one of LOCAL and MPEGTS; the other
        # defaults to None (see Magic.write_into). Parsing such a header must
        # not leak an UnboundLocalError.
        for header, local, mpegts in (
            ('X-TIMESTAMP-MAP=LOCAL:00:00:01.000', 90000, None),
            ('X-TIMESTAMP-MAP=MPEGTS:900000', None, 900000),
        ):
            with self.subTest(header=header):
                content = (
                    f'WEBVTT\n{header}\n\n'
                    '00:00:00.000 --> 00:00:01.000\nhi\n'
                ).encode()
                blocks = list(parse_fragment(content))
                self.assertIsInstance(blocks[0], Magic)
                self.assertEqual(blocks[0].local, local)
                self.assertEqual(blocks[0].mpegts, mpegts)


if __name__ == '__main__':
    unittest.main()
