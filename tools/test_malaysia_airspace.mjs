import test from 'node:test';
import assert from 'node:assert/strict';
import { parseArea, readAirspaceReview } from './malaysia_airspace.mjs';
const src='https://aip.caam.gov.my/fixture';
test('explicit circle: convert metres to NM, retain source limits',()=>{
  const r=parseArea('WMR999 Circle of 1852 M radius centred on 033259N 1015255E','3000 FT / GND',src);
  assert.equal(r.geometryStatus,'candidate');
  assert.equal(r.geometry.radiusNM,1);
  assert.equal(r.verticalLimitCandidate,'3000 FT / GND');
  assert.equal(r.reviewRequired,true);
});
test('reject external boundaries, arc, missing closure or unpaired coordinate',()=>{
  for(const text of [
    'WMR999 2 NM radius centred on 033259N 1015255E except coastline',
    'WMR999 arc 2 NM radius centred on 033259N 1015255E',
    'WMR999 033259N 1015255E 033300N 1015300E 033301N 1015400E',
    'WMR999 Area within 033259N 1015255E 033300N 1015300E 033301N',
  ])assert.equal(parseArea(text,'',src).geometryStatus,'manual-review');
});
test('closed polygon preserves exact vertices; unresolved rows are preserved',()=>{
  const row=parseArea('WMR998 Area bounded by 033259N 1015255E, 033300N 1015300E, 033301N 1015400E, 033259N 1015255E','5000 FT / SEA',src);
  assert.equal(row.geometry.points.length,3);
  assert.equal(row.geometry.points[0][0],3.54972222);
  const data=readAirspaceReview('<tr><td>WMR997 Area along coastline</td><td>GND</td></tr><tr><td>LINK ROUTE ECHO 1</td><td>GND</td></tr>',src,s=>s);
  assert.equal(data.length,2);
  assert.ok(data.every(r=>r.geometryStatus==='manual-review'));
});
