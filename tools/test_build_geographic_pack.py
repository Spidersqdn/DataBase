import json
import tempfile
import unittest
from pathlib import Path
from build_geographic_pack import assemble

class GeographicPackTest(unittest.TestCase):
    def test_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ref, osm, terrain, out = [root/name for name in ("ref.json","osm","terrain","test.airnavpack")]
            ref.write_text(json.dumps({"format":"AirNavFlow geographic reference","code":"LA","notForNavigation":True,
                         "releaseReady":False,"provinces":{"features":[{}]*18}}))
            for path, zoom, tile_type in ((osm, 13, 1), (terrain, 10, 2)):
                header = bytearray(127)
                header[:8] = b"PMTiles\x03"
                header[99], header[101] = tile_type, zoom
                path.write_bytes(header+b"test")
            assemble("LA",ref,osm,terrain,out)
            with out.open("rb") as f:
                manifest = json.loads(f.readline())
                self.assertEqual(manifest["scope"],"geographic")
                self.assertEqual([e["kind"] for e in manifest["entries"]],["reference","osm","terrain"])
                for e, p in zip(manifest["entries"],(ref,osm,terrain)):
                    self.assertEqual(f.read(e["size"]),p.read_bytes())
                self.assertEqual(f.read(),b"")
            with self.assertRaises(ValueError):
                assemble("MM",ref,osm,terrain,root/"wrong.airnavpack")
