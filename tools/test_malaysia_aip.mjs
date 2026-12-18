import test from 'node:test';
import assert from 'node:assert/strict';
import { dms, readAirport, pdfCandidates } from './malaysia_aip.mjs';

const url='https://aip.caam.gov.my/aip/eAIP/2026-11-03/html/eAIP/WM-AD-2.WMXX-en-MS.html';
const fixture='<h3>WMXX &mdash; Sample airport</h3><table>'+
  '<tr><td>1</td><td>ARP coordinates</td><td>024436N <span>TAD_HP;GEO_LAT;1</span> 1014153E</td></tr>'+
  '<tr><td>3</td><td>Elevation / Reference temperature</td><td>4 m (14 ft) / 30 C</td></tr></table>';
test('DMS conversion and validation',()=>{
  assert.equal(dms('024436N'),2.74333333);
  assert.equal(dms('1014153E'),101.69805556);
  assert.throws(()=>dms('026036N'));
  assert.throws(()=>dms('900001N'));
});
test('extract only AD 2.2 fields; use source feet when displayed',()=>{
  assert.deepEqual(readAirport(fixture,'WMXX',url),{icao:'WMXX',name:'Sample airport',
    arpDms:['024436N','1014153E'],latitude:2.74333333,longitude:101.69805556,elevationFt:14,source:url});
  assert.throws(()=>readAirport(fixture.replace('024436N','024436N 024437N'),'WMXX',url));
  assert.throws(()=>readAirport(fixture.replace('14 ft','14 ft or 15 ft'),'WMXX',url));
});
test('only list issue-local PDF links, no download',()=>{
  assert.deepEqual(pdfCandidates('<a href="../../pdf/chart.pdf#page=1">Chart</a>'+
    '<a href="https://example.com/chart.pdf">external</a><a href="https://aip.caam.gov.my/aip/eAIP/2025-01-01/pdf/old.pdf">old</a>',url),
    ['https://aip.caam.gov.my/aip/eAIP/2026-11-03/pdf/chart.pdf']);
});
