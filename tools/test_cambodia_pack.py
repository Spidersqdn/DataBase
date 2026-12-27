import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KH_DIR = ROOT / "AirNavFlow/packs/KH"


class CambodiaPackTests(unittest.TestCase):
    def test_database_schema_and_counts(self):
        db = json.loads((KH_DIR / "database.review.json").read_text(encoding="utf-8"))
        self.assertEqual(db["code"], "KH")
        self.assertEqual(db["name"], "ANF-Cambodia")
        self.assertEqual(db["effectiveDate"], "2026-10-29")
        self.assertTrue(db["notForNavigation"])

        provs = db["provinces"]
        self.assertEqual(provs["type"], "FeatureCollection")
        self.assertEqual(len(provs["features"]), 25)
        for feat in provs["features"]:
            self.assertEqual(feat["type"], "Feature")
            self.assertIn(feat["geometry"]["type"], ("Polygon", "MultiPolygon"))
            self.assertTrue(feat["properties"].get("name"))

        aps = db["airports"]["airports"]
        self.assertEqual(len(aps), 8)
        icaos = {a[0] for a in aps}
        self.assertEqual(icaos, {"VDBG", "VDDS", "VDKK", "VDPP", "VDSA", "VDST", "VDSV", "VDTI"})
        for a in aps:
            self.assertTrue(10.0 <= a[4] <= 14.5, a)
            self.assertTrue(102.5 <= a[5] <= 107.0, a)
            self.assertTrue(a[3], f"Missing province for {a[0]}")

        self.assertIn("VDTI | TWR | 118.000", db["airports"]["ad"])
        self.assertIn("VDTI | 05 |", db["airports"]["rwy"])

        zones = db["airspace"]["airspace"]
        self.assertEqual(len(zones), 3)
        self.assertEqual({z["id"] for z in zones}, {"VDP1", "VDP2", "VDR3"})
        for z in zones:
            self.assertIn(z["type"], ("P", "R", "D"))
            self.assertEqual(z["shape"], "circle")
            self.assertEqual(z["radiusNM"], 2.5)

    def test_garmin_pack(self):
        g = json.loads((KH_DIR / "garmin.json").read_text(encoding="utf-8"))
        self.assertEqual(g["v"], "2026-10-29")
        self.assertEqual(len(g["ap"]), 8)
        prd = [z for z in g["as"] if z[0] in ("P", "R", "D")]
        ct = [z for z in g["as"] if z[0] in ("C", "T")]
        self.assertEqual(len(prd), 3)
        self.assertEqual(len(ct), 10)

    def test_cambodia_georef_module(self):
        import py_compile
        py_compile.compile(str(ROOT / "tools/cambodia_georef.py"), doraise=True)
        py_compile.compile(str(ROOT / "tools/build_cambodia_charts.py"), doraise=True)


if __name__ == "__main__":
    unittest.main()
