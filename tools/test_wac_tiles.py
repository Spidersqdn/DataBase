import tempfile
import unittest
from pathlib import Path

import pymupdf
from pmtiles.reader import MmapSource, Reader

import wac_tiles


class TestWacTiles(unittest.TestCase):
    def test_parse_enr6_wac_links(self):
        html = """
        <table>
          <tr><td><p>Enroute Chart - ICAO</p></td><td><a href="../../graphics/319122.pdf">ENR 6-3</a></td></tr>
          <tr><td><p>WORLD AERONAUTICAL CHART-WAC-2677</p></td><td><a href="../../graphics/283086.pdf">ENR 6-5</a></td></tr>
          <tr><td><p>WORLD AERONAUTICAL CHART-WAC 2678</p></td><td><a href="../../graphics/283087.pdf">ENR 6-7</a></td></tr>
          <tr><td><p>WORLD AERONAUTICAL CHART-WAC 2799</p></td><td><a href="../../graphics/283088.pdf">ENR 6-9</a></td></tr>
          <tr><td><p>WOLRD AERONAUTICAL CHART-WAC- 2617</p></td><td><a href="../../graphics/289479.pdf">ENR 6-11</a></td></tr>
          <tr><td><p>WOLRD AERONAUTICAL CHART-WAC-2738</p></td><td><a href="../../graphics/291548.pdf">ENR 6-13</a></td></tr>
        </table>
        """
        base = "https://aip.caat.or.th/2026-12-24-AIRAC/html/eAIP/VT-ENR-6-en-GB.html"
        links = wac_tiles.parse_enr6_wac_links(html, base)
        self.assertEqual(set(links), set(wac_tiles.SHEET_IDS))
        self.assertEqual(links["2677"], "https://aip.caat.or.th/2026-12-24-AIRAC/graphics/283086.pdf")
        self.assertEqual(links["2738"], "https://aip.caat.or.th/2026-12-24-AIRAC/graphics/291548.pdf")

    def test_sheet_models_hit_verified_airports(self):
        checks = [
            ("2677", 98.9626, 18.7668, True),   # VTCC Chiang Mai inside 2677
            ("2678", 100.6069, 13.9126, True),  # VTBD Don Mueang inside 2678
            ("2799", 98.3169, 8.1132, True),    # VTSP Phuket inside 2799
            ("2617", 102.7883, 17.3864, True),  # VTUD Udon Thani inside 2617
            ("2738", 104.8703, 15.2513, True),  # VTUU Ubon Ratchathani inside 2738
            ("2738", 98.9626, 18.7668, False),  # Chiang Mai outside 2738
        ]
        for sid, lon, lat, expected in checks:
            spec = wac_tiles.SHEET_SPECS[sid]
            fx0, fy0, fx1, fy1 = spec["neatline"]
            x, y = spec["fn"](lon, lat)
            inside = (fx0 <= x <= fx1) and (fy0 <= y <= fy1)
            self.assertEqual(inside, expected, f"{sid} check failed for ({lon}, {lat}): ({x}, {y})")

    def test_build_synthetic_mosaic_pmtiles(self):
        pdfs = {}
        colors = {
            "2617": (0.2, 0.7, 0.3),
            "2738": (0.3, 0.6, 0.4),
            "2799": (0.4, 0.7, 0.9),
            "2678": (0.5, 0.8, 0.4),
            "2677": (0.7, 0.7, 0.3),
        }
        for sid in wac_tiles.SHEET_IDS:
            doc = pymupdf.open()
            page = doc.new_page(width=842, height=595)
            page.draw_rect(page.rect, color=colors[sid], fill=colors[sid])
            pdfs[sid] = doc.tobytes()
            doc.close()

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "wac.pmtiles"
            wac_tiles.build_wac_pmtiles(pdfs, out, zmin=5, zmax=6, dpi_scale=0.25, cycle="2026-12-24")
            self.assertTrue(out.is_file() and out.stat().st_size > 1000)
            with open(out, "rb") as fh:
                reader = Reader(MmapSource(fh))
                header = reader.header()
                self.assertEqual(header["min_zoom"], 5)
                self.assertEqual(header["max_zoom"], 6)
                meta = reader.metadata()
                self.assertIn("WAC", meta["attribution"])
                # Bangkok tile at z=6 (x=49, y=29) must exist
                tile = reader.get(6, 49, 29)
                self.assertIsNotNone(tile)
                self.assertEqual(tile[:4], b"RIFF")


if __name__ == "__main__":
    unittest.main()
