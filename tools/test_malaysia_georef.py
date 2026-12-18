import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pymupdf
from malaysia_georef import _extract_grid_labels, _fit_page, my_page_geo


def _make_grid_page(lat_labels, lon_labels, width=600, height=800, title='INSTRUMENT APPROACH CHART'):
    doc = pymupdf.open()
    page = doc.new_page(width=width, height=height)
    page.insert_text((40, 40), title, fontsize=10)
    for y, text in lat_labels:
        page.insert_text((20, y), text, fontsize=8)
        page.draw_line((65, y - 3), (85, y - 3))
    for x, text in lon_labels:
        page.insert_text((x - 15, 90), text, fontsize=8)
        page.draw_line((x, 95), (x, 115))
    return doc, page


class MalaysiaGeorefTest(unittest.TestCase):
    def test_text_layer_grid_fit_and_arp_guard(self):
        # Conformal scale at ~3°N: 10' lat (~0.1667°) ~ 10' lon (~0.1667° / cos(3°)) -> ~100 pt
        doc, page = _make_grid_page(
            lat_labels=[(200, "03°00'N"), (300, "02°50'N"), (400, "02°40'N")],
            lon_labels=[(200, "101°40'E"), (300, "101°50'E"), (400, "102°00'E")],
        )
        try:
            raw_lat, raw_lon = _extract_grid_labels(page.get_text('words'))
            self.assertEqual(len(raw_lat), 3)
            self.assertEqual(len(raw_lon), 3)
            geo, nts = my_page_geo(page, title='ILS RWY 32R', arp=(2.7456, 101.7099), ocr=False)
            self.assertIsNotNone(geo)
            self.assertIsNone(nts)
            self.assertEqual(len(geo), 4)
            # Far-away ARP (Kota Kinabalu ~5.94N, 116.05E) must reject this WMKK grid fit.
            geo_bad, _ = my_page_geo(page, title='ILS RWY 32R', arp=(5.9372, 116.0512), ocr=False)
            self.assertIsNone(geo_bad)
        finally:
            doc.close()

    def test_skip_tabular_and_obstacle_pages(self):
        doc, page = _make_grid_page(
            lat_labels=[(200, "03°00'N"), (300, "02°50'N")],
            lon_labels=[(200, "101°40'E"), (300, "101°50'E")],
        )
        try:
            self.assertEqual(my_page_geo(page, title='AERODROME OBSTACLE CHART', ocr=False), (None, None))
            self.assertEqual(my_page_geo(page, title='TABULAR DESCRIPTION', ocr=False), (None, None))
        finally:
            doc.close()


if __name__ == '__main__':
    unittest.main()
