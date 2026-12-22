"""Structural verification only (does not certify navigation data)."""
import json,sys,unittest
from pathlib import Path
from geometry_qa import valid_ring
base=Path(sys.argv.pop(1)) if len(sys.argv)>1 else Path("AirNavFlow/packs/MM")
class ReviewTests(unittest.TestCase):
 def read(self,n):return json.loads((base/n).read_text())
 def test_review_flags(self):
  for f in base.glob('*.review.json'):
   d=json.loads(f.read_text());self.assertIs(d.get('releaseReady'),False,f.name);self.assertIs(d.get('notForNavigation'),True,f.name)
 def test_geometry(self):
  d=self.read('database.review.json');g=self.read('garmin.review.json');a=d['airspace']['airspace']
  self.assertEqual(len(a),len(g['as']))
  self.assertEqual(len(a),len({v['id'] for v in a}))
  for z in a:
   self.assertTrue(z['reviewRequired'])
   if z['shape']=='polygon':self.assertTrue(valid_ring(z['points']),z['id'])
  for z in g['as']:
   if z[3]=='P':
    p=list(zip(z[4][::2],z[4][1::2]))
    self.assertTrue(valid_ring(p),z[1])
    self.assertLessEqual(len(p),32)
 def test_airport_count(self):
  d=self.read('database.review.json');g=self.read('garmin.review.json')
  self.assertEqual(len(d['airports']['airports']),len(g['ap']))
  self.assertEqual(len(g['ap']),len({v[0] for v in g['ap']}))
  self.assertTrue(all(v['checklistMatch'] for v in d['airportSourceReview']))
 def test_charts(self):
  d=self.read('chart-pages.review.json');z=self.read('chart-files.review.json')
  self.assertFalse(d['unmatchedChartRows'])
  self.assertEqual(len(d['matchedChartRows']),len(z['entries']))
  self.assertEqual(len(z['entries']),len({x['f'].casefold() for x in z['entries']}))
  self.assertTrue(all(len(x['sha256'])==64 for x in z['entries']))
 def test_release_block(self):
  d=self.read('coverage.review.json')
  self.assertTrue(d['unresolved']);self.assertTrue(d['numericChecklist']['unmatched'])
  self.assertTrue(d['airspaceSourceInvalidPolygons'])
if __name__=='__main__':unittest.main()
