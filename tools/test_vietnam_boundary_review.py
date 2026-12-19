import io
import json
import unittest
import zipfile
from vietnam_boundary_review import DATASET, EXPECTED, resource_from, normalize_geojson, read_zip

def fixture():
    return {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"ADM1_PCODE": f"VNM.{i:03}", "ADM1_NAME": EXPECTED[i]},
         "geometry": {"type": "Polygon", "coordinates": [[[1,1],[2,1],[2,2],[1,1]]]}}
        for i in range(1, 35)]}

class VietnamReviewTests(unittest.TestCase):
    def test_license_gate(self):
        metadata = {"id": DATASET, "private": False, "license_id": "cc-by", "license_title": "CC BY",
                    "resources": [{"name": "fixture.geojson.zip", "url": "https://data.humdata.org/example"}]}
        self.assertEqual(resource_from(metadata)["name"], "fixture.geojson.zip")
        for licence in ("", "unknown", "cc-by-nc"):
            with self.assertRaises(ValueError):
                resource_from({**metadata, "license_id": licence})
        with self.assertRaises(ValueError):
            resource_from({**metadata, "private": True})

    def test_count_and_duplicates(self):
        data = fixture()
        self.assertEqual(len(normalize_geojson(data)["features"]), 34)
        data["features"].pop()
        with self.assertRaises(ValueError):
            normalize_geojson(data)
        data = fixture()
        data["features"][1]["properties"] = data["features"][0]["properties"]
        with self.assertRaises(ValueError):
            normalize_geojson(data)

    def test_nonprovince_features_are_explicitly_reported(self):
        data = fixture()
        for code, name in [("XPI", "Paracel Islands"), ("XSI", "Spratly Islands")]:
            data["features"].append({"type": "Feature", "properties": {"ADM1_PCODE": code, "ADM1_NAME": name}})
        result = normalize_geojson(data)
        self.assertEqual(len(result["features"]), 34)
        self.assertEqual(set(result["excludedNonProvinceFeatures"]), {"XPI", "XSI"})
        data["features"][-1]["properties"]["ADM1_NAME"] = "Unknown"
        with self.assertRaises(ValueError):
            normalize_geojson(data)

    def test_zip(self):
        raw = io.BytesIO()
        with zipfile.ZipFile(raw, "w") as z:
            z.writestr("vnm_adm1.geojson", json.dumps(fixture()))
            z.writestr("vnm_adm0.geojson", "{}")
        self.assertEqual(len(read_zip(raw.getvalue())["features"]), 34)
        with self.assertRaises(ValueError):
            normalize_geojson({"type": "FeatureCollection", "features": []})
