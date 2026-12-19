import json
import tempfile
import unittest
from pathlib import Path
from preflight_country_pack import preflight

class PreflightTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.p = Path(self.temp.name)
        self.code = "MM"
        self.json("source-approval.json", {"country": "MM", "localUseAuthorized": True, "source": "fixture", "edition": "fixture", "permissionReference": "fixture", "reviewedBy": "fixture"})
        self.db = {"code": "MM", "releaseReady": True, "provinces": {"type": "FeatureCollection", "features": [{"type":"Feature","geometry":{"type":"Polygon","coordinates":[]}} for _ in range(15)]},
                   "airports": {"airports": [["ZZZZ", "", "Synthetic fixture", "", 0, 0]], "ad": "", "rwy": ""}, "airspace": {"airspace": []}}
        self.json("database.json", self.db)
        for name, typ, zoom in [("MM.pmtiles", 1, 13), ("MM-terrain.pmtiles", 2, 10), ("enroute.pmtiles", 2, 10)]:
            header = bytearray(127)
            header[:8] = b"PMTiles\x03"
            header[99], header[101] = typ, zoom
            (self.p / name).write_bytes(header)
        (self.p / "charts").mkdir()
        self.json("charts/index.json", [{"f": "fixture.pdf"}])
        (self.p / "charts/fixture.pdf").write_bytes(b"%PDF-fixture")

    def json(self, name, value):
        (self.p / name).write_text(json.dumps(value))

    def test_complete_structure_only(self):
        report = preflight(self.p, self.code)
        self.assertEqual(report["chartCount"], 1)
        self.assertFalse(report["publicationAllowed"])

    def test_missing_component_and_draft(self):
        self.db["releaseReady"] = False
        self.json("database.json", self.db)
        with self.assertRaises(ValueError):
            preflight(self.p, self.code)

    def test_missing_enroute(self):
        (self.p / "enroute.pmtiles").unlink()
        with self.assertRaises(ValueError):
            preflight(self.p, self.code)

    def test_wrong_boundary_count(self):
        self.db["provinces"]["features"].pop()
        self.json("database.json", self.db)
        with self.assertRaises(ValueError):
            preflight(self.p, self.code)

    def test_wrong_tile_type(self):
        (self.p / "MM.pmtiles").write_bytes(b"wrong")
        with self.assertRaises(ValueError):
            preflight(self.p, self.code)

    def test_chart_mismatch(self):
        (self.p / "charts/fixture.pdf").unlink()
        with self.assertRaises(ValueError):
            preflight(self.p, self.code)

    def test_reject_git_folder(self):
        (self.p / ".git").mkdir()
        with self.assertRaises(ValueError):
            preflight(self.p, self.code)
