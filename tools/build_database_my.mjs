// Assemble a review-only ANF-Malaysia database.json in AirNavFlow Pack schema.
// Output retains reviewRequired=true on airspace so malaysia_pack.mjs blocks release until human review.
import { readFile, writeFile, mkdir } from 'node:fs/promises';
import { dirname, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const COLORS = { P: '#ff1a1a', R: '#ff944d', D: '#ffcc00' };

function inRing(lon, lat, ring) {
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i], [xj, yj] = ring[j];
    if (((yi > lat) !== (yj > lat)) && (lon < ((xj - xi) * (lat - yi)) / (yj - yi) + xi)) inside = !inside;
  }
  return inside;
}

function inGeometry(lon, lat, geom) {
  const polys = geom?.type === 'Polygon' ? [geom.coordinates] : geom?.type === 'MultiPolygon' ? geom.coordinates : [];
  for (const poly of polys) {
    if (poly.length && inRing(lon, lat, poly[0]) && !poly.slice(1).some(h => inRing(lon, lat, h))) return true;
  }
  return false;
}

function findState(lon, lat, provinces) {
  for (const f of provinces?.features || []) {
    if (inGeometry(lon, lat, f.geometry)) return f.properties?.name || f.properties?.shapeName || '';
  }
  return '';
}

function ringToLatLon(ring) {
  const pts = ring.map(([lon, lat]) => [Number(lat.toFixed(6)), Number(lon.toFixed(6))]);
  if (pts.length > 1 && pts[0][0] === pts.at(-1)[0] && pts[0][1] === pts.at(-1)[1]) pts.pop();
  return pts;
}

export function buildDatabase({ sourceReview, provinces, airspaceInventory, airspaceCandidate, ctrTma }) {
  if (provinces?.type !== 'FeatureCollection' || provinces.features?.length !== 16)
    throw new Error('Expected 16-feature ADM1 provinces FeatureCollection');
  const sortedAirports = (sourceReview?.airports || [])
    .slice()
    .sort((a, b) => a.icao.localeCompare(b.icao));
  const apRows = sortedAirports.map(a => [
      a.icao,
      '',
      a.name,
      findState(a.longitude, a.latitude, provinces),
      a.latitude,
      a.longitude,
      a.elevationFt,
      ''
    ]);
  if (!apRows.length) throw new Error('No airports in source review');

  const adLines = [];
  const rwyLines = [];
  for (const a of sortedAirports) {
    for (const [k, v] of a.comms || []) adLines.push(`${a.icao} | ${k} | ${v}`);
    const navIds = [];
    for (const [k, v, id] of a.navaids || []) {
      adLines.push(`${a.icao} | ${k} | ${v}`);
      if (id && !navIds.includes(id)) navIds.push(id);
    }
    if (navIds.length) adLines.push(`${a.icao} | MORSE | ${navIds.join(' ')}`);
    const ends = a.runways || [];
    for (let i = 0; i + 1 < ends.length; i += 2) {
      for (const e of [ends[i], ends[i + 1]]) {
        rwyLines.push(`${a.icao} | ${e.id} | ${e.brg || ''} | ${e.dim || ''} | ${e.thrLat || ''} | ${e.thrLon || ''}`);
      }
    }
  }

  const invById = new Map((airspaceInventory?.inventory || []).map(r => [r.id, r]));
  const zones = [];
  for (const f of airspaceCandidate?.features || []) {
    const id = f?.properties?.id;
    const type = f?.properties?.type;
    if (!['P', 'R', 'D'].includes(type)) continue;
    const rec = invById.get(id) || {};
    const polys = f.geometry?.type === 'Polygon'
      ? [f.geometry.coordinates]
      : f.geometry?.type === 'MultiPolygon'
        ? f.geometry.coordinates
        : [];
    polys.forEach((poly, idx) => {
      if (!poly.length) return;
      const points = ringToLatLon(poly[0]);
      if (points.length < 3) return;
      zones.push({
        id: polys.length > 1 ? `${id}#${idx + 1}` : id,
        type,
        shape: 'polygon',
        color: COLORS[type],
        limits: rec.limits || 'Review required',
        activity: rec.activityCandidate || 'Review required',
        points,
        reviewRequired: true,
        geometryStatus: 'candidate',
        geometryConfidence: f.properties?.geometryConfidence || rec.geometryConfidence || 'source-derived-preview'
      });
    });
  }
  if (!zones.length) throw new Error('No candidate P/R/D airspace polygons');

  const prdTotal = (airspaceInventory?.inventory || []).filter(r => ['P', 'R', 'D'].includes(r.type)).length;
  const prdCandidate = (airspaceInventory?.inventory || []).filter(r => ['P', 'R', 'D'].includes(r.type) && r.geometryStatus === 'candidate').length;
  const airspaceObj = { airspace: zones };
  if (Array.isArray(ctrTma) && ctrTma.length) airspaceObj.ctrTma = ctrTma;
  return {
    database: {
      code: 'MY',
      name: 'ANF-Malaysia',
      effectiveDate: sourceReview.effectiveDate || airspaceInventory?.effectiveDate || null,
      releaseReady: false,
      provinces,
      airports: { airports: apRows, ad: adLines.join('\n'), rwy: rwyLines.join('\n') },
      airspace: airspaceObj
    },
    summary: {
      provinces: provinces.features.length,
      airports: apRows.length,
      airportsWithState: apRows.filter(r => r[3]).length,
      adRows: adLines.length,
      rwyEnds: rwyLines.length,
      airspacePolygons: zones.length,
      ctrTmaZones: Array.isArray(ctrTma) ? ctrTma.length : 0,
      prdCandidate,
      prdTotal,
      prdManualReview: prdTotal - prdCandidate,
      releaseReady: false
    }
  };
}

async function main() {
  const [srcPath, provPath, outPath = 'malaysia-review/database.review.json'] = process.argv.slice(2);
  if (!srcPath || !provPath) {
    console.error('Usage: node tools/build_database_my.mjs <source-review.json> <provinces.json> [out-database.json]');
    process.exitCode = 1;
    return;
  }
  const [sourceReview, provinces, airspaceInventory, airspaceCandidate, ctrTma] = await Promise.all([
    readFile(resolve(srcPath), 'utf8').then(JSON.parse),
    readFile(resolve(provPath), 'utf8').then(JSON.parse),
    readFile(resolve(ROOT, 'AirNavFlow/packs/MY/review/airspace.inventory.json'), 'utf8').then(JSON.parse),
    readFile(resolve(ROOT, 'AirNavFlow/packs/MY/review/airspace.candidate.geojson'), 'utf8').then(JSON.parse),
    readFile(resolve(ROOT, 'AirNavFlow/packs/MY/ctr-tma.json'), 'utf8').then(JSON.parse).catch(() => [])
  ]);
  const { database, summary } = buildDatabase({ sourceReview, provinces, airspaceInventory, airspaceCandidate, ctrTma });
  const target = resolve(outPath);
  await mkdir(dirname(target), { recursive: true });
  await writeFile(target, JSON.stringify(database) + '\n');
  console.log(JSON.stringify(summary));
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  main().catch(e => { console.error(e.message); process.exitCode = 1; });
}
