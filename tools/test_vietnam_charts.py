"""Unit tests for Vietnam airport chart builder and graticule georeferencer."""
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from vietnam_georef import load_vn_arps, vn_page_geo  # noqa: E402
from build_vietnam_charts import _build_one_airport  # noqa: E402


def _make_sample_chart_pdf(path: Path, stacked=False):
    doc = pymupdf.open()
    pg = doc.new_page(width=500, height=700)
    pg.insert_text((150, 30), "STANDARD DEPARTURE CHART - INSTRUMENT (SID) - ICAO", fontsize=9)
    # Top/bottom longitude labels: 105°40'E .. 106°00'E
    for idx, mn in enumerate((40, 50, 60)):
        deg = 105 if mn < 60 else 106
        m = mn % 60
        x = 100 + idx * 150
        pg.insert_text((x, 60), f"{deg}°{m:02d}'E", fontsize=8)
        pg.insert_text((x, 650), f"{deg}°{m:02d}'E", fontsize=8)
    # Left/right latitude labels: 21°20'N, 21°10'N, 21°00'N
    for idx, mn in enumerate((20, 10, 0)):
        y = 140 + idx * 161  # ~150 / cos(21.2 deg)
        if stacked:
            pg.insert_text((25, y - 5), "21°", fontsize=8)
            pg.insert_text((25, y + 4), f"{mn:02d}'", fontsize=8)
            pg.insert_text((455, y - 5), "21°", fontsize=8)
            pg.insert_text((455, y + 4), f"{mn:02d}'", fontsize=8)
        else:
            pg.insert_text((20, y), f"21°{mn:02d}'N", fontsize=8)
            pg.insert_text((450, y), f"21°{mn:02d}'N", fontsize=8)
    doc.save(str(path))
    doc.close()


class VietnamChartsTest(unittest.TestCase):
    def test_load_vn_arps_has_22_airports(self):
        arps = load_vn_arps()
        self.assertGreaterEqual(len(arps), 22)
        self.assertIn("VVNB", arps)
        self.assertIn("VVTS", arps)

    def test_georef_inline_and_stacked(self):
        arp = (21.2212, 105.8072)
        with tempfile.TemporaryDirectory() as td:
            for stacked in (False, True):
                pdf = Path(td) / f"chart_{stacked}.pdf"
                _make_sample_chart_pdf(pdf, stacked=stacked)
                with pymupdf.open(str(pdf)) as doc:
                    geo, nts = vn_page_geo(doc[0], arp=arp, allow_ocr=False)
                self.assertIsNotNone(geo, f"Expected geo for stacked={stacked}")
                self.assertIsNone(nts)
                self.assertEqual(len(geo), 4)
                lats = [p[2] for p in geo]
                lons = [p[3] for p in geo]
                self.assertTrue(min(lats) < arp[0] < max(lats))
                self.assertTrue(min(lons) < arp[1] < max(lons))

    def test_build_one_airport_excludes_enr_and_merges(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            p1 = td / "a.pdf"
            p2 = td / "b.pdf"
            _make_sample_chart_pdf(p1, stacked=False)
            _make_sample_chart_pdf(p2, stacked=True)
            zp = td / "VN-charts-compact-VVNB.zip"
            with zipfile.ZipFile(zp, "w") as zf:
                zf.write(p1, "base-VVNB-001.pdf")
                zf.write(p2, "base-VVNB-002.pdf")
                zf.write(p1, "ENR-6-1.pdf")
                zf.writestr("index.json", json.dumps({
                    "entries": [
                        {"file": "base-VVNB-001.pdf", "refs": ["AD 2-VVNB-9-1"]},
                        {"file": "ENR-6-1.pdf", "refs": ["ENR 6-1"]},
                        {"file": "base-VVNB-002.pdf", "refs": ["AD 2-VVNB-9-3"]},
                    ]
                }))
            out_dir = td / "out"
            out_dir.mkdir()
            res = _build_one_airport((zp, out_dir, (21.2212, 105.8072), 160_000, 1800, 140, 68, False))
            self.assertEqual(res["f"], "VVNB.pdf")
            self.assertEqual(res["pages"], 2)
            self.assertEqual(res["_geo_ok"], 2)
            self.assertTrue((out_dir / "VVNB.pdf").is_file())


if __name__ == "__main__":
    unittest.main()
