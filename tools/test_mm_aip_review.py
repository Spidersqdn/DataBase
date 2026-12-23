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
 def test_display_candidates(self):
  d=self.read('database.review.json');g=self.read('garmin.review.json');ats=self.read('ats-airspace.review.json')
  a=d['airports'];qa=d['displayReview'];c=qa['counts']
  self.assertEqual(len(a['airports']),qa['provinceAssignments'])
  self.assertEqual(d['geographicArtifact']['provinceCount'],15)
  self.assertEqual(len(a['ad'].splitlines()),c['communication']+c['navigationAid'])
  self.assertEqual(len(a['rwy'].splitlines()),c['runway'])
  self.assertEqual(c['runway']%2,0)
  self.assertEqual(next(x[2] for x in a['airports'] if x[0]=='VYMD'),'MANDALAY INTERNATIONAL')
  self.assertTrue(all(len(x.split('|'))==6 for x in a['rwy'].splitlines()))
  self.assertTrue(any(x[5] for x in g['ap']))
  self.assertTrue(all(x['reviewRequired'] for x in ats['entries']))
  self.assertTrue(qa['issues'])
 def test_enroute_review(self):
  d=self.read('enroute-georef.review.json')
  self.assertEqual({c['label'] for c in d['charts']},{'ENR 3.1-INTL','ENR 3.1-DOM'})
  for c in d['charts']:
   self.assertGreaterEqual(len(c['edgeObservations']),120)
   self.assertLess(c['edgeHoldout']['rmsNM'],.2)
   self.assertLess(c['edgeHoldout']['maxNM'],.5)
   self.assertLess(c['interiorValidation']['maxNM'],1.2)
   t=c['pmtiles'];self.assertEqual((t['minZoom'],t['maxZoom']),(5,10))
   self.assertEqual(sum(t['countsByZoom'].values()),t['tileCount'])
   self.assertTrue(t['allTileLookupsVerified'])
   self.assertEqual(len(t['sha256']),64)
 def test_cross_section_inventory(self):
  d=self.read('airspace-cross-section-findings.review.json')
  db=self.read('database.review.json')
  cov=self.read('coverage.review.json')
  a=db['airspace']['airspace']
  g=self.read('garmin.review.json')
  rows=d['inventory']
  self.assertEqual(len(rows),55)
  self.assertEqual(len({r['id'] for r in rows}),55)
  self.assertEqual(sum(bool(r['enr51StartingPages']) for r in rows),53)
  self.assertEqual(sum(bool(r['enr52StartingPages']) for r in rows),52)
  self.assertEqual(sum(r['status']=='withheld' for r in rows),12)
  self.assertEqual(sum(r['status']=='candidate' for r in rows),43)
  self.assertEqual(len(a),98)
  self.assertEqual(cov['candidateGeometries'],len(a))
  self.assertEqual({z['id'] for z in a},{r for x in rows for r in x['candidateRecords']})
  self.assertEqual([z['id'] for z in a],[z[1] for z in g['as']])
  self.assertTrue(all(x['reason'] and not x['candidateRecords'] for x in rows if x['status']=='withheld'))
  self.assertIsNone(d['vyd9LateralOnly']['verticalLimits'])
  self.assertGreater(d['boundaryEvidence']['VYD10']['maxBoundaryResidualNM'],1)
 def test_dated_withheld_remarks(self):
  d=self.read('airspace-cross-section-findings.review.json')
  db=self.read('database.review.json')
  ats=self.read('ats-airspace.review.json')
  src=self.read('source.json')
  self.assertIs(src['releaseReady'],False)
  self.assertIs(src['publication']['allowed'],False)
  self.assertEqual(src['lastReview']['lastReviewedAt'],'2026-12-23')
  withheld=[x for x in d['inventory'] if x['status']=='withheld']
  self.assertEqual(len(withheld),12)
  for x in withheld:
   self.assertEqual(x['sourcePrintedDate'],'2025-07-10')
   self.assertEqual(x['lastReviewedAt'],'2026-12-23')
   self.assertTrue(x['remark'])
   self.assertTrue(any(z['id']==x['id'] and z.get('remark') for z in db['omittedAirspace']))
  k=[x for x in ats['entries'] if x['icao']=='VYKI' and x['row'][0].startswith('KANTI ATZ')]
  self.assertEqual(len(k),1)
  self.assertTrue(k[0]['withheld'])
  self.assertEqual(k[0]['sourcePrintedDate'],'2017-09-14')
  self.assertEqual(k[0]['lastReviewedAt'],'2026-12-23')
 def test_release_block(self):
  d=self.read('coverage.review.json')
  self.assertTrue(d['unresolved']);self.assertTrue(d['numericChecklist']['unmatched'])
  self.assertTrue(d['airspaceSourceInvalidPolygons'])
if __name__=='__main__':unittest.main()


