import unittest
from vietnam_aip_review import parse
from vietnam_pack_review import runways, reciprocal, comms, navigation, expanded_rows, ctr_candidates
from vietnam_charts_review import allowed, inventory, BASE

class Tests(unittest.TestCase):
    def test_rwy_pair(self):
        self.assertEqual(reciprocal("15R"),"33L")
        self.assertEqual(reciprocal("36"),"18")
        p=parse(b'<table><tr><th>RWY</th><th>TRUE BRG</th><th>DIM</th><th>PCN</th><th>THR coordinates</th><th>ELEV</th></tr><tr><td>15R</td><td>150.3</td><td>3 000 x 45</td><td>PCN</td><td>120000.00N 1080000.00E</td><td>12</td></tr><tr><td>33L</td><td>330.3</td><td>3000 x 45</td><td>PCN</td><td>120100.00N 1080100.00E</td><td>12</td></tr></table>')
        ends,issues=runways(p)
        self.assertEqual(issues,[])
        self.assertEqual([e[0] for e in ends],["15R","33L"])
        self.assertEqual(ends[0][2],"3000x45")

    def test_rowspan_comms(self):
        p=parse(b'<table><tr><th>Service</th><th>Call sign</th><th>Frequency</th></tr><tr><td rowspan="2">TWR</td><td rowspan="2">Tower</td><td>118.100 MHZ</td></tr><tr><td>121.500 MHZ</td></tr></table>')
        self.assertEqual(comms(p),([("TWR","118.100 / 121.500")],[]))

    def test_nav(self):
        p=parse(b'<table><tr><th>Type of aid</th><th>ID</th><th>Frequency</th></tr><tr><td>DVOR/DME</td><td>ABC</td><td>112.100 MHZ CH 58X</td></tr></table>')
        self.assertEqual(navigation(p)[0],[("VOR","112.100 MHZ / CH 58X [ABC]"),("MORSE","ABC")])

    def test_local_comms_and_joined_frequency(self):
        p=parse(b'<table><tr><th>Service</th><th>Call sign</th><th>Frequency</th></tr><tr><td>CTL</td><td>Control</td><td>125.300 MHZ</td></tr><tr><td>GCU</td><td>Ground</td><td>121.925 MHZ</td></tr></table>')
        self.assertEqual(comms(p),([("CTL","125.300"),("GCU","121.925")],[]))
        p=parse(b'<table><tr><th>Type of aid</th><th>ID</th><th>Frequency</th></tr><tr><td>ILS/GP-DME</td><td>IHA</td><td>330.5 MHzCH 24X</td></tr></table>')
        self.assertEqual(navigation(p),([("GP","330.5 MHz / CH 24X [IHA]"),("DME","CH 24X [IHA]"),("MORSE","IHA")],[]))

    def test_chart_dedupe_and_rejection(self):
        a={"group":"VVZZ","url":BASE+"graphics/123","page":"AD 2-VVZZ-2-1","title":"Test"}
        b={**a,"page":"AD 2-VVZZ-2-2"}
        self.assertEqual(len(inventory({"charts":[a,b]},"VVZZ")),1)
        with self.assertRaises(ValueError):inventory({"charts":[a,{**a,"url":BASE+"graphics/124"}]},"VVZZ")
        with self.assertRaises(ValueError):allowed("https://example.org/chart.pdf")
        variants=inventory({"charts":[a,{**a,"url":BASE+"graphics/124"}]},"VVZZ",allow_conflicts=True)
        self.assertEqual(len(variants),2)
        self.assertTrue(all(v["conflicts"]==[a["page"]] for v in variants))

    def test_ctr_geometry(self):
        ap=[["VVZZ","","Test","",12.0,108.0,0,""]]
        rows=[["1","Lateral","Test CTR: A circle, radius 30 KM centred at ARP"],["2","Vertical","SFC to 2000 M"],["3","Class","D"]]
        detail={"VVZZ":{"sourceUrl":BASE,"AD2.19":[]}}
        a,b=ctr_candidates({"VVZZ":rows},ap,detail)
        self.assertEqual(b,{})
        self.assertEqual(a[0]["lat"],12.0)
        self.assertAlmostEqual(a[0]["radiusNM"],30/1.852,places=5)
        rows[0][2]+=" (except adjacent CTA)"
        a,b=ctr_candidates({"VVZZ":rows},ap,detail)
        self.assertFalse(a)
        self.assertIn("VVZZ",b)

if __name__=="__main__":
    unittest.main()
