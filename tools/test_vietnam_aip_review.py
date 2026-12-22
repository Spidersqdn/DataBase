import unittest
from vietnam_aip_review import dms, geometry, airport, parse, charts, BASE

class ReviewTests(unittest.TestCase):
    def test_dms(self):
        self.assertAlmostEqual(dms("124006N"), 12+40/60+6/3600, places=7)
        with self.assertRaises(ValueError):
            dms("126006N")

    def test_circle(self):
        g=geometry("VVR1 A circle, 15 KM radius, centred at 120000N 1080000E")
        self.assertEqual(g["shape"], "circle")
        self.assertAlmostEqual(g["radiusNM"], 15/1.852, places=5)

    def test_polygon(self):
        g=geometry("VVP1 EXAMPLE 120000N 1080000E - 120100N 1080000E - 120000N 1080100E - 120000N 1080000E")
        self.assertEqual(len(g["points"]),3)

    def test_compound_and_open(self):
        for text in ("A part of circle 15 KM radius centred at 120000N 1080000E",
                     "120000N 1080000E - 120100N 1080000E - 120000N 1080100E",
                     "120000N 1080000E along coast to 120100N 1080000E"):
            with self.assertRaises(ValueError):
                geometry(text)

    def test_hidden_amendment_deletions(self):
        page=parse(b'<div id="VVZZ-AD-2.24"><table><tr class="AmdtInsertedAIRAC"><td>Chart</td><td><a href="../../graphics/123">AD 2-VVZZ-1</a></td></tr><tr class="AmdtDeletedAIRAC"><td><a href="../../graphics/99">AD 2-VVZZ-1</a></td></tr><tr class="AmdtDeletedNon-AIRAC"><td><del>Old</del><a href="../../graphics/98">AD 2-VVZZ-1</a></td></tr></table></div>')
        result=charts(page,"VVZZ-AD-2.24",BASE+"html/eAIP/example.html","VVZZ")
        self.assertEqual([r["url"] for r in result],[BASE+"graphics/123"])

    def test_airport_and_charts(self):
        page=parse(b'<div id="VVZZ-AD-2.2"><table><tr><td>1</td><td>ARP coordinates</td><td>120000N<span class="sdParams" style="display:none">TAD_HP;GEO_LAT;123</span> - 1080000E<span class="sdParams">TAD_HP;GEO_LONG;123</span></td></tr><tr><td>3</td><td>Elevation/Reference temperature</td><td>100<span class="sdParams">TAD_HP;VAL_ELEV;123</span> M/30 C</td></tr></table></div><div id="VVZZ-AD-2.24"><table><tr><td>Chart example</td><td><a href="../../graphics/123">AD 2-VVZZ-1</a></td></tr></table></div>')
        url=BASE+"html/eAIP/example.html"
        self.assertEqual(airport(page,"VVZZ","REGION/EXAMPLE",url)["elevationFt"],328)
        self.assertEqual(charts(page,"VVZZ-AD-2.24",url,"VVZZ")[0]["url"],BASE+"graphics/123")

if __name__ == "__main__":
    unittest.main()
