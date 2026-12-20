import unittest
from country_reference_review import build_reference

def feature(name, x):
    return {"type":"Feature","properties":{"name":name},"geometry":{"type":"Polygon",
        "coordinates":[[[x,0],[x+1,0],[x+1,1],[x,1],[x,0]]]}}

class ReferenceTests(unittest.TestCase):
    def test_overlap_and_outside_are_not_guessed(self):
        p = {"features":[feature(str(i),i) for i in range(15)]}
        airports = [{"icao":"ZZZZ","name":"A","sourceId":"a","longitude":0.5,"latitude":0.5},
                    {"icao":"ZZZY","name":"B","sourceId":"b","longitude":1,"latitude":0.5},
                    {"icao":"ZZZX","name":"C","sourceId":"c","longitude":30,"latitude":0.5}]
        result = build_reference("MM",p,airports,{"sources":{},"boundaryLicense":"fixture","boundaryYear":"fixture"})
        self.assertEqual(result["matches"],{"matched":1,"ambiguous":1,"outside":1})
        self.assertFalse(result["releaseReady"])
        self.assertTrue(result["notForNavigation"])
        self.assertNotIn("airspace",result)
