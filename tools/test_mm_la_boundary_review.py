import unittest
from mm_la_boundary_review import MM_NAMES, normalize

def fixture(names):
    return {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"ADM1_PCODE": f"fixture{i}", "ADM1_EN": n},
         "geometry": {"type":"Polygon","coordinates":[[[i,0],[i+0.5,0],[i+0.5,0.5],[i,0]]]}}
        for i,n in enumerate(names)]}

class BoundaryTests(unittest.TestCase):
    def test_mm_combines_split_units(self):
        names = sorted(MM_NAMES - {"Bago", "Shan"}) + ["Bago (East)", "Bago (West)", "Shan (North)", "Shan (East)", "Shan (South)"]
        result = normalize("MM",fixture(names))
        self.assertEqual(len(result["features"]),15)
        self.assertEqual(sum(len(f["properties"]["sourceUnits"]) for f in result["features"]),18)

    def test_mm_missing_rejected(self):
        with self.assertRaises(ValueError):
            normalize("MM", fixture(sorted(MM_NAMES - {"Shan"})))

    def test_la_count(self):
        self.assertEqual(len(normalize("LA",fixture([f"Fixture {i}" for i in range(18)]))["features"]),18)
        with self.assertRaises(ValueError):
            normalize("LA",fixture(["Fixture"]*18))

    def test_repair_is_logged(self):
        data = fixture([f"Fixture {i}" for i in range(18)])
        data["features"][0]["geometry"] = {"type": "MultiPolygon", "coordinates": [
            [[[0,0],[1,0],[1,1],[0,1],[0,0]]],
            [[[1,0],[2,0],[2,1],[1,1],[1,0]]]
        ]}
        result = normalize("LA", data)
        self.assertEqual(len(result["topologyRepairs"]), 1)
        self.assertEqual(result["topologyRepairs"][0]["relativeAreaChange"], 0)
