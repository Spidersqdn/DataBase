import json
import math
import tempfile
import unittest
from pathlib import Path

import build_garmin_pack as bgp


class TestBuildGarminPack(unittest.TestCase):
    def test_convert_database_airports_and_airspace(self):
        # Build a 36-vertex tessellated circle around (3.0, 101.5) radius 2.0 NM
        cos_lat = math.cos(math.radians(3.0))
        circle_pts = [
            [
                3.0 + (2.0 / 60.0) * math.cos(math.radians(a)),
                101.5 + (2.0 / 60.0) * math.sin(math.radians(a)) / cos_lat,
            ]
            for a in range(0, 360, 10)
        ]
        # Build a dense non-circular polygon (> 32 pts)
        poly_pts = [[2.0 + i * 0.01, 102.0] for i in range(20)] + [
            [2.2, 102.0 + i * 0.01] for i in range(20)
        ] + [[2.0, 102.2]]

        db = {
            "code": "MY",
            "effectiveDate": "2026-11-03",
            "airports": {
                "airports": [
                    ["WMKK", "", "KUALA LUMPUR INTL", "Selangor", 2.74558, 101.70992, 69, ""],
                    ["wmkk", "", "DUPLICATE", "Selangor", 2.74558, 101.70992, 69, ""],
                ],
                "ad": "WMKK | TWR | 118.5\nWMKK | MORSE | VKL\n",
                "rwy": "WMKK | 14L | 145 | 4000x60 | | \nWMKK | 32R | 325 | 4000x60 | | \n",
            },
            "airspace": {
                "airspace": [
                    {"id": "WMP220", "type": "P", "shape": "polygon", "limits": "2000 FT / GND", "points": circle_pts},
                    {"id": "WMR104", "type": "R", "shape": "polygon", "limits": "10000 FT", "points": poly_pts},
                    {"id": "KL CTR", "type": "CTR", "shape": "polygon", "limits": "3000 FT", "points": poly_pts},
                ]
            },
        }
        out = bgp.convert_database(db, date_str="2026-12-19")
        self.assertEqual(out["v"], "2026-12-19")
        self.assertEqual(len(out["ap"]), 1)
        ap = out["ap"][0]
        self.assertEqual(ap[0], "WMKK")
        self.assertEqual(ap[4], 69)
        self.assertEqual(ap[5], [["RWY", "14L/32R 4000x60"], ["TWR", "118.5"]])

        # CTR is ignored; circle detected as 'C'; polygon simplified <= 32 pts
        self.assertEqual(len(out["as"]), 2)
        self.assertEqual(out["as"][0][3], "C")
        self.assertAlmostEqual(out["as"][0][4][2], 2.0, places=1)
        self.assertEqual(out["as"][1][3], "P")
        self.assertLessEqual(len(out["as"][1][4]) // 2, bgp.MAX_POLY_PTS)

    def test_cli_writes_compact_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "database.review.json"
            dst = Path(tmp) / "garmin.json"
            src.write_text(json.dumps({"airports": {"airports": []}, "airspace": {"airspace": []}}), encoding="utf-8")
            payload = bgp.convert_database(json.loads(src.read_text(encoding="utf-8")), date_str="2026-12-19")
            dst.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
            self.assertEqual(json.loads(dst.read_text(encoding="utf-8")), {"v": "2026-12-19", "ap": [], "as": []})

    def test_convert_ctr_tma(self):
        poly_pts = [[2.0 + i * 0.01, 102.0] for i in range(15)] + [
            [2.15, 102.0 + i * 0.01] for i in range(15)
        ] + [[2.0, 102.15]]
        db = {
            "airports": {"airports": []},
            "airspace": {
                "airspace": [],
                "ctrTma": [
                    {"id": "WMKK-CTR", "kind": "CTR", "limits": "2500 FT / GND", "shape": "circle", "lat": 2.7456, "lng": 101.7099, "radiusNM": 10},
                    {"id": "WMKK-TMA", "kind": "TMA", "limits": "FL145 / 2500 FT", "shape": "polygon", "points": poly_pts},
                ],
            },
        }
        out = bgp.convert_database(db, date_str="2026-12-27")
        self.assertEqual(len(out["as"]), 2)
        self.assertEqual(out["as"][0], ["C", "WMKK-CTR", "2500 FT / GND", "C", [2.7456, 101.7099, 10.0]])
        self.assertEqual(out["as"][1][0], "T")
        self.assertEqual(out["as"][1][1], "WMKK-TMA")
        self.assertEqual(out["as"][1][3], "P")
        self.assertLessEqual(len(out["as"][1][4]) // 2, 24)


if __name__ == "__main__":
    unittest.main()
