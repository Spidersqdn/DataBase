"""Build non-operational review artifacts for four country packs (never deploy)."""
import argparse
import csv
import hashlib
import io
import json
import math
import re
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

COUNTRIES = {"MM": "MMR", "LA": "LAO", "KH": "KHM", "VN": "VNM"}
AIRPORTS_URL = "https://davidmegginson.github.io/ourairports-data/airports.csv"
GEO_API = "https://www.geoboundaries.org/api/current/gbOpen/{}/ADM1/"
ALLOWED_HOSTS = {"davidmegginson.github.io", "www.geoboundaries.org", "geoboundaries.org",
                 "raw.githubusercontent.com", "github.com", "media.githubusercontent.com"}

def fetch(url, attempts=4):
    def check(u):
        parsed = urlparse(u)
        if parsed.scheme != "https" or parsed.hostname not in ALLOWED_HOSTS:
            raise ValueError(f"Unexpected source host: {parsed.hostname}")
    check(url)
    last_err = None
    for attempt in range(attempts):
        try:
            with urlopen(Request(url, headers={"User-Agent": "AirNavFlow draft review"}), timeout=90) as res:
                check(res.geturl())
                data = res.read(40 * 1024 * 1024 + 1)
                if len(data) > 40 * 1024 * 1024:
                    raise ValueError("Source exceeds 40 MiB")
                return data, {"requestedUrl": url, "resolvedUrl": res.geturl(),
                              "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}
        except HTTPError as err:
            last_err = err
            if err.code not in (429, 500, 502, 503, 504) or attempt + 1 == attempts:
                raise
        except (URLError, TimeoutError, OSError) as err:
            last_err = err
            if attempt + 1 == attempts:
                raise
        time.sleep(2 ** attempt)
    raise last_err

def airports(data, code):
    rows = csv.DictReader(io.StringIO(data.decode("utf-8-sig")))
    required = {"id", "type", "iso_country", "scheduled_service", "icao_code", "iata_code",
                "name", "latitude_deg", "longitude_deg"}
    if not required <= set(rows.fieldnames or []):
        raise ValueError("Changed airport CSV schema")
    candidates, seen, errors = [], set(), []
    for row in rows:
        # Public scheduled passenger airports only; no military fields, frequencies, runway
        # or procedural data. Community records are NOT an authoritative aeronautical source.
        if (row["iso_country"] != code or row["scheduled_service"] != "yes" or
                row["type"] not in ("large_airport", "medium_airport")):
            continue
        icao = row["icao_code"]
        if not re.fullmatch(r"[A-Z]{4}", icao or ""):
            errors.append({"sourceId": row["id"], "issue": "missing or malformed ICAO"})
            continue
        if icao in seen:
            raise ValueError(f"Duplicate airport code: {icao}")
        try:
            lat, lon = float(row["latitude_deg"]), float(row["longitude_deg"])
        except (ValueError, TypeError):
            raise ValueError(f"Invalid airport location: {icao}")
        if not (math.isfinite(lat) and math.isfinite(lon) and -90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError(f"Invalid airport location: {icao}")
        if not row["name"].strip():
            raise ValueError(f"Missing airport name: {icao}")
        seen.add(icao)
        candidates.append({"icao": icao, "iata": row["iata_code"] or None,
                           "name": row["name"], "latitude": lat, "longitude": lon,
                           "sourceId": row["id"], "reviewRequired": True})
    if not candidates:
        raise ValueError(f"No scheduled airport seeds for {code}")
    return sorted(candidates, key=lambda a: a["icao"]), errors

def valid_ring(ring):
    return (isinstance(ring, list) and len(ring) >= 4 and ring[0] == ring[-1]
            and all(isinstance(p, list) and len(p) >= 2 and
                    all(isinstance(v, (int, float)) and math.isfinite(v) for v in p[:2])
                    and -180 <= p[0] <= 180 and -90 <= p[1] <= 90 for p in ring))

def provinces(data, iso):
    if data.get("type") != "FeatureCollection" or not data.get("features"):
        raise ValueError("Expected non-empty GeoJSON FeatureCollection")
    features, ids = [], set()
    for f in data["features"]:
        p = f.get("properties") or {}
        g = f.get("geometry") or {}
        if f.get("type") != "Feature" or p.get("shapeGroup") != iso or p.get("shapeType") != "ADM1":
            raise ValueError("Unexpected country or boundary level")
        key, name = p.get("shapeID"), p.get("shapeName")
        if not key or key in ids or not name:
            raise ValueError("Missing/duplicate geographic feature ID or name")
        poly = [g.get("coordinates")] if g.get("type") == "Polygon" else g.get("coordinates") if g.get("type") == "MultiPolygon" else None
        if not poly or not all(isinstance(rings, list) and rings and all(valid_ring(ring) for ring in rings) for rings in poly):
            raise ValueError(f"Invalid boundary rings for {key}")
        ids.add(key)
        features.append({"type": "Feature", "geometry": g, "properties": {**p, "name": name}})
    return {"type": "FeatureCollection", "features": features}

def review_warnings(code, boundary_meta, actual_count):
    flags = ["Independent AIP confirmation required", "No redistribution approval for official charts",
             "No topology/political boundary certification", "No runway/frequency/airspace/enroute data"]
    expected = {"MM": 15, "LA": 18, "KH": 25}
    if code in expected and actual_count != expected[code]:
        flags.append(f"{code}: expected {expected[code]} first-level units, found {actual_count}; DO NOT promote")
    if code == "VN":
        if actual_count != 34:
            flags.append(f"Vietnam 2025 reform: expected 34 ADM1 units, found {actual_count}; DO NOT promote")
        else:
            flags.append("Vietnam 34 ADM1 count matches 2025 reform; verify geometry and names independently")
    if not boundary_meta.get("boundaryYearRepresented"):
        flags.append("Missing boundary reference year")
    return flags

def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)+"\n", encoding="utf-8")

def build(code, output):
    iso = COUNTRIES[code]
    airport_data, airport_source = fetch(AIRPORTS_URL)
    seeds, excluded = airports(airport_data, code)
    if code in ("MM", "LA"):
        from mm_la_boundary_review import load_boundaries
        province_data, metadata, metadata_source, geo_source = load_boundaries(code)
    elif code == "VN":
        # The geoBoundaries ADM1 file predates the 2025 administrative reform.
        # Validate the current HDX candidate; fail closed rather than falling back.
        from vietnam_boundary_review import build as build_vietnam
        with tempfile.TemporaryDirectory() as temp:
            vn_dir = Path(temp) / "vn"
            build_vietnam(vn_dir)
            vn_report = json.loads((vn_dir / "review-report.json").read_text(encoding="utf-8"))
            province_data = json.loads((vn_dir / "provinces.candidate.geojson").read_text(encoding="utf-8"))
        if vn_report.get("provinceCandidates") != 34 or vn_report.get("status") != "draft":
            raise ValueError("Vietnam boundary review did not pass")
        metadata = {"boundaryYearRepresented": "2025", "boundaryLicense": vn_report["licenseTitle"],
                    "boundarySource": vn_report["attribution"], "datasetUrl": vn_report["datasetUrl"],
                    "licenseUrl": vn_report["licenseUrl"], "excludedNonProvinceFeatures": vn_report["excludedNonProvinceFeatures"]}
        metadata_source, geo_source = vn_report["metadataSource"], vn_report["source"]
    else:
        metadata_data, metadata_source = fetch(GEO_API.format(iso))
        metadata = json.loads(metadata_data)
        if metadata.get("boundaryISO") != iso or metadata.get("boundaryType") != "ADM1":
            raise ValueError("Wrong boundary metadata")
        # gbOpen carries source attribution and licence metadata. Never infer a right
        # to republish or rely on the currentness of a boundary from a filename.
        if not metadata.get("boundaryLicense") or not metadata.get("boundarySource"):
            raise ValueError("Missing boundary source or licence")
        url = metadata.get("simplifiedGeometryGeoJSON") or metadata.get("gjDownloadURL")
        if not isinstance(url, str) or not url:
            raise ValueError("No downloadable boundary GeoJSON")
        geo_data, geo_source = fetch(url)
        province_data = provinces(json.loads(geo_data), iso)
    count = len(province_data["features"])
    output.mkdir(parents=True, exist_ok=False)
    write_json(output/"airports.candidate.json", {"code": code, "source": "OurAirports",
               "releaseReady": False, "reviewRequired": True, "airports": seeds, "excluded": excluded})
    write_json(output/"provinces.candidate.geojson", province_data)
    write_json(output/"boundary-source.json", metadata)
    report = {"code": code, "generatedAt": datetime.now(timezone.utc).isoformat(),
              "status": "draft", "releaseReady": False, "airportCandidates": len(seeds),
              "excludedAirportCandidates": len(excluded), "provinceCandidates": count,
              "boundaryYear": metadata.get("boundaryYearRepresented"), "boundaryLicense": metadata["boundaryLicense"],
              "sources": {"airportCsv": airport_source, "boundaryMetadata": metadata_source, "boundaryGeoJSON": geo_source},
              "warnings": review_warnings(code, metadata, count)}
    write_json(output/"review-report.json", report)
    if code in ("MM", "LA"):
        from country_reference_review import build_reference
        reference = build_reference(code, province_data, seeds, report)
        write_json(output/"geographic-review-checklist.json", reference)
        print(json.dumps({"code": code, "geographicMatches": reference["matches"],
                          "reviewOnly": True}, ensure_ascii=False))
    print(json.dumps({k:v for k,v in report.items() if k!="sources"}, ensure_ascii=False))

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("country", choices=COUNTRIES)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.country, args.output)
