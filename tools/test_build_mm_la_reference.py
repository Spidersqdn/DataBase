import unittest
from build_mm_la_reference import assemble

class TestReference(unittest.TestCase):
    def test_geographic_only(self):
        features = [{"type":"Feature","properties":{"name":str(i)},"geometry":{"type":"Polygon",
                    "coordinates":[[[i,0],[i+0.5,0],[i+0.5,0.5],[i,0.5],[i,0]]]}} for i in range(18)]
        checklist = {"code":"LA","provinceCount":18,"boundaryYear":"2019","boundaryLicense":"CC BY",
                     "sources":{},"airportReview":[{"name":"Example","icao":"TEST","latitude":10,"longitude":20}]}
        metadata = {"boundarySource":"Test","datasetUrl":"https://example.org"}
        result = assemble("LA",{"features":features},checklist,metadata)
        self.assertTrue(result["notForNavigation"])
        self.assertFalse(result["releaseReady"])
        self.assertEqual(len(result["provinces"]["features"]),18)
        self.assertEqual(set(result["airportNamesReference"][0]),{"name","icao","officialConfirmation"})
        self.assertNotIn("airports",result)
        self.assertNotIn("airspace",result)
        with self.assertRaises(ValueError):
            assemble("MM",{"features":features},checklist,metadata)
