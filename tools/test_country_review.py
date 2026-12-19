import unittest
from country_review import airports, provinces, review_warnings

def csv(rows):
    return ("id,type,iso_country,scheduled_service,icao_code,iata_code,name,latitude_deg,longitude_deg\n"
            + "\n".join(rows)+"\n").encode()

def sample(group="VNM"):
    return {"type":"FeatureCollection","features":[{"type":"Feature",
        "properties":{"shapeGroup":group,"shapeType":"ADM1","shapeID":"fixture","shapeName":"Fixture"},
        "geometry":{"type":"Polygon","coordinates":[[[1,1],[2,1],[2,2],[1,1]]]}}]}

class CandidateTests(unittest.TestCase):
    def test_filter_country_and_public_scheduled(self):
        rows = ["1,medium_airport,VN,yes,ZZZZ,AAA,Fixture,1,2",
                "2,small_airport,VN,yes,ZZZY,BBB,Fixture,1,2",
                "3,large_airport,MY,yes,ZZZX,CCC,Fixture,1,2",
                "4,large_airport,VN,no,ZZZW,DDD,Fixture,1,2",
                "5,medium_airport,VN,yes,,EEE,Fixture,1,2"]
        candidates, excluded = airports(csv(rows),"VN")
        self.assertEqual(len(candidates),1)
        self.assertTrue(candidates[0]["reviewRequired"])
        self.assertEqual(len(excluded),1)

    def test_invalid_coordinate_rejected(self):
        with self.assertRaises(ValueError):
            airports(csv(["1,large_airport,VN,yes,ZZZZ,AAA,Fixture,nan,2"]),"VN")

    def test_duplicate_rejected(self):
        with self.assertRaises(ValueError):
            airports(csv(["1,large_airport,VN,yes,ZZZZ,AAA,Fixture,1,2"]*2),"VN")

    def test_polygon_and_name(self):
        self.assertEqual(provinces(sample(),"VNM")["features"][0]["properties"]["name"],"Fixture")

    def test_wrong_country_and_invalid_ring_rejected(self):
        with self.assertRaises(ValueError):
            provinces(sample("MMR"),"VNM")
        p=sample()
        p["features"][0]["geometry"]["coordinates"][0][-1]=[1,2]
        with self.assertRaises(ValueError):
            provinces(p,"VNM")

    def test_vietnam_old_boundaries_flagged(self):
        self.assertTrue(any("DO NOT promote" in x for x in review_warnings("VN",{},63)))
        self.assertTrue(any("matches 2025 reform" in x for x in review_warnings("VN",{},34)))

if __name__=="__main__":
    unittest.main()
