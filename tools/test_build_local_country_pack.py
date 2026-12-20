import io
import json
import unittest
from pathlib import Path
from preflight_country_pack import digest
from build_local_country_pack import build, copy_verified
from test_preflight_country_pack import PreflightTest

class LocalArchiveTest(unittest.TestCase):
    def setUp(self):
        self.fixture = PreflightTest()
        self.fixture.setUp()
        self.addCleanup(self.fixture.temp.cleanup)
        self.p = self.fixture.p

    def test_archive_layout_and_metadata_scrubbing(self):
        self.fixture.json("charts/index.json", [{"f":"fixture.pdf","title":"fixture","u":"private-url","sourceFile":"/private/path","pages":1,"geo":[[[0,0,1,1]]]}])
        output = self.p / "fixture.airnavpack"
        report = build(self.p, "MM", output)
        self.assertFalse(report["publicationAllowed"])
        with output.open("rb") as f:
            manifest = json.loads(f.readline())
            self.assertEqual(manifest["format"], "AirNavFlow Country Pack")
            self.assertEqual(manifest["code"], "MM")
            names = ["database.json","MM.pmtiles","MM-terrain.pmtiles","enroute.pmtiles","charts/fixture.pdf"]
            for entry, name in zip(manifest["entries"], names):
                self.assertEqual(f.read(entry["size"]), (self.p / name).read_bytes())
            self.assertEqual(f.read(), b"")
        meta = manifest["entries"][-1]["meta"]
        self.assertNotIn("u",meta)
        self.assertEqual(meta["sourceFile"],"fixture.pdf")
        self.assertEqual(meta["geo"], [[[0,0,1,1]]])
        with self.assertRaises(ValueError):
            build(self.p,"MM",output)

    def test_draft_never_creates_archive(self):
        self.fixture.db["releaseReady"] = False
        self.fixture.json("database.json",self.fixture.db)
        output = self.p / "draft.airnavpack"
        with self.assertRaises(ValueError):
            build(self.p,"MM",output)
        self.assertFalse(output.exists())

    def test_same_size_input_mutation(self):
        src = self.p / "changes"
        src.write_bytes(b"one")
        expected = {"bytes":3,"sha256":digest(src)}
        src.write_bytes(b"two")
        with self.assertRaises(ValueError):
            copy_verified(src,io.BytesIO(),expected)
