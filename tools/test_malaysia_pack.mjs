import test from 'node:test';
import assert from 'node:assert/strict';
import { validateDatabase, validateTiles } from './malaysia_pack.mjs';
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
