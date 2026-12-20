import unittest
from check_country_map_pages import validate

class HeaderTest(unittest.TestCase):
    def setUp(self):
        self.header = bytearray(127)
        self.header[:8] = b"PMTiles\x03"
        self.header[99] = 1
        self.header[101] = 13

    def test_valid(self):
        self.assertEqual(validate(206, "bytes 0-126/1000000", self.header, 13, 1), 1000000)

    def test_invalid(self):
        for status, content_range, header, zoom, tile_type in (
                (200, "bytes 0-126/1000000", self.header, 13, 1),
                (206, "bytes 0-125/1000000", self.header, 13, 1),
                (206, "bytes 0-126/1000000", self.header[:7], 13, 1),
                (206, "bytes 0-126/1000000", self.header, 10, 1),
                (206, "bytes 0-126/1000000", self.header, 13, 2)):
            with self.subTest(status=status, content_range=content_range, zoom=zoom, tile_type=tile_type):
                with self.assertRaises(ValueError):
                    validate(status, content_range, header, zoom, tile_type)
