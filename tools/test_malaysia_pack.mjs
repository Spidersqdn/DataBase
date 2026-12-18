import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, mkdir, writeFile, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createHash } from 'node:crypto';
import { assemble, validateDatabase, validateTiles } from './malaysia_pack.mjs';
test('reject incomplete database and unreviewed airspace',()=>{
  const db={provinces:{type:'FeatureCollection',features:Array.from({length:16},()=>({type:'Feature',geometry:{type:'Polygon'}}))},
    airports:{airports:[['WMXX','','Fixture','Region',3,101,10,'']]},
    airspace:{airspace:[{id:'WMR999',type:'R',shape:'circle',lat:3,lng:101,radiusNM:2,limits:'3000 FT / GND',activity:'Fixture'}]}};
  assert.doesNotThrow(()=>validateDatabase(db));
  db.airspace.airspace[0].reviewRequired=true;
  assert.throws(()=>validateDatabase(db),/review/);
  assert.throws(()=>validateDatabase({}));
});
test('reject wrong PMTiles types and truncated headers',()=>{
  const header=Buffer.alloc(127);
  header.write('PMTiles');header[7]=3;header[99]=1;
  assert.doesNotThrow(()=>validateTiles(header,'osm'));
  assert.throws(()=>validateTiles(header,'terrain'));
  header[99]=2;
  assert.doesNotThrow(()=>validateTiles(header,'terrain'));
  assert.doesNotThrow(()=>validateTiles(header,'enroute'));
  assert.throws(()=>validateTiles(header.slice(0,100),'terrain'));
});
test('assemble embeds chart geo, nts, pages and labels from charts/index.json',async()=>{
  const dir=await mkdtemp(join(tmpdir(),'anf-my-pack-'));
  try{
    await mkdir(join(dir,'charts'));
    const dbBuf=Buffer.from(JSON.stringify({
      provinces:{type:'FeatureCollection',features:Array.from({length:16},()=>({type:'Feature',geometry:{type:'Polygon'}}))},
      airports:{airports:[['WMKK','','KLIA','Selangor',2.7456,101.7099,71,'']]},
      airspace:{airspace:[{id:'WMR999',type:'R',shape:'circle',lat:3,lng:101,radiusNM:2,limits:'3000 FT / GND',activity:'Fixture'}]}
    }));
    const mkPm=t=>{const b=Buffer.alloc(127);b.write('PMTiles');b[7]=3;b[99]=t;return b;};
    const files={
      'database.json':dbBuf,
      'MY.pmtiles':mkPm(1),
      'MY-terrain.pmtiles':mkPm(2),
      'enroute.pmtiles':mkPm(4),
      'charts/WMKK.pdf':Buffer.from('%PDF-1.4\n%%EOF\n')
    };
    const sha256={};
    for(const [rel,buf] of Object.entries(files)){
      await writeFile(join(dir,rel),buf);
      sha256[rel]=createHash('sha256').update(buf).digest('hex');
    }
    const geo=[[[100,100,3.0,101.5],[900,100,3.0,102.0],[100,900,2.5,101.5],[900,900,2.5,102.0]]];
    await writeFile(join(dir,'charts/index.json'),JSON.stringify([
      {f:'WMKK.pdf',title:'WMKK',pages:1,labels:['ILS RWY 32R (AD 2-WMKK-8-1)'],geo,nts:[null]}
    ]));
    await writeFile(join(dir,'review.json'),JSON.stringify({
      code:'MY',status:'approved-for-planning',reviewedBy:'test',effectiveDate:'2026-11-03',
      checks:{airportCoverage:true,airspaceGeometryLimitsActivity:true,currentAipSupNotam:true,mapTerrainCoverage:true,enrouteGeoreference:true,chartLegibilityAndRights:true},
      sha256
    }));
    const out=join(dir,'ANF-Malaysia.airnavpack');
    await assemble(dir,out);
    const raw=await readFile(out);
    const nl=raw.indexOf(10);
    const manifest=JSON.parse(raw.subarray(0,nl).toString('utf8'));
    const chart=manifest.entries.find(e=>e.kind==='chart');
    assert.equal(chart.meta.pages,1);
    assert.deepEqual(chart.meta.labels,['ILS RWY 32R (AD 2-WMKK-8-1)']);
    assert.deepEqual(chart.meta.geo,geo);
    assert.deepEqual(chart.meta.nts,[null]);
  }finally{await rm(dir,{recursive:true,force:true});}
});
