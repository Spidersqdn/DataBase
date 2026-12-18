import test from 'node:test';
import assert from 'node:assert/strict';
import { buildDatabase } from './build_database_my.mjs';
import { validateDatabase } from './malaysia_pack.mjs';

const makeProvinces = () => ({
  type: 'FeatureCollection',
  features: Array.from({ length: 16 }, (_, i) => ({
    type: 'Feature',
    properties: { name: `State-${i + 1}`, shapeName: `State-${i + 1}` },
    geometry: {
      type: 'Polygon',
      coordinates: [[[100 + i * 0.5, 2], [100.4 + i * 0.5, 2], [100.4 + i * 0.5, 4], [100 + i * 0.5, 4], [100 + i * 0.5, 2]]]
    }
  }))
});

test('buildDatabase converts GeoJSON lon/lat to AirNavFlow lat/lon and keeps reviewRequired', () => {
  const { database, summary } = buildDatabase({
    sourceReview: {
      effectiveDate: '2026-11-03',
      airports: [
        { icao: 'WMKK', name: 'KUALA LUMPUR INTL', latitude: 2.7456, longitude: 101.7099, elevationFt: 71 },
        { icao: 'WBKK', name: 'KOTA KINABALU INTL', latitude: 5.9372, longitude: 116.0512, elevationFt: 10 }
      ]
    },
    provinces: makeProvinces(),
    airspaceInventory: {
      effectiveDate: '2026-11-03',
      inventory: [
        { id: 'WMP228', type: 'P', limits: '3000 FT / GND', activityCandidate: 'Permanent', geometryStatus: 'manual-review' },
        { id: 'WMR415', type: 'R', limits: '2000 FT / GND', activityCandidate: 'H24', geometryStatus: 'candidate', geometryConfidence: 'source-derived-preview' },
        { id: 'KUALA LUMPUR CTR', type: 'CTR', limits: '2500 FT / GND', geometryStatus: 'candidate' }
      ]
    },
    airspaceCandidate: {
      type: 'FeatureCollection',
      features: [
        {
          type: 'Feature',
          properties: { id: 'WMR415', type: 'R', geometryConfidence: 'source-derived-preview' },
          geometry: { type: 'Polygon', coordinates: [[[100.1, 5.2], [100.2, 5.2], [100.2, 5.3], [100.1, 5.2]]] }
        },
        {
          type: 'Feature',
          properties: { id: 'KUALA LUMPUR CTR', type: 'CTR' },
          geometry: { type: 'Polygon', coordinates: [[[101.5, 2.5], [101.8, 2.5], [101.8, 3.0], [101.5, 2.5]]] }
        }
      ]
    }
  });

  assert.equal(summary.airports, 2);
  assert.equal(summary.airspacePolygons, 1);
  assert.equal(summary.prdCandidate, 1);
  assert.equal(summary.prdTotal, 2);
  assert.equal(summary.prdManualReview, 1);
  assert.equal(database.airports.airports[0][0], 'WBKK');
  assert.equal(database.airports.airports[1][0], 'WMKK');
  assert.equal(database.airports.airports[1][3], 'State-4');
  assert.deepEqual(database.airspace.airspace[0].points, [[5.2, 100.1], [5.2, 100.2], [5.3, 100.2]]);
  assert.equal(database.airspace.airspace[0].reviewRequired, true);
  // Must still be rejected by release pack validator until human removes review flags.
  assert.throws(() => validateDatabase(database), /still marked for review/);
  // Once human clears review flags, schema matches malaysia_pack.mjs.
  delete database.airspace.airspace[0].reviewRequired;
  delete database.airspace.airspace[0].geometryStatus;
  assert.doesNotThrow(() => validateDatabase(database));
});
