#!/usr/bin/env python3
"""Build the ANF-Cambodia (KH) country pack database, Garmin pack, and source metadata.

Primary source: Owner-provided CATS eAIP Kingdom of Cambodia (AMDT 01/26, eff. 2026-10-29)
and ENR 6-3 Enroute Chart (AIRAC AMDT 09/25, eff. 2025-09-04).
Province boundaries: geoBoundaries gbOpen KHM ADM1 (25 units, ODbL 1.0).

Usage:
    python3 tools/build_cambodia_pack.py --provinces <khm_adm1.geojson> [--out-dir AirNavFlow/packs/KH]
"""
import argparse
import hashlib
import json
import math
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

EFFECTIVE_DATE = "2026-10-29"
PUBLICATION_DATE = "2026-10-29"
AMENDMENT = "AIP AMDT 01/26"
SOURCE_NAME = "Cambodia Air Traffic Services (CATS), under SSCA"
SOURCE_URL = "https://aim.cats.com.kh/eaip.html"

COLORS = {"P": "#ff1a1a", "R": "#ff944d", "D": "#ffcc00"}


def dms_to_deg(dms: str) -> float:
    """Parse compact AIP DMS like 112136N, 1045516E, 112051.94N, 1045427.95E."""
    s = dms.strip().upper()
    hemi = s[-1]
    body = s[:-1]
    if hemi in ("N", "S"):
        deg, mins, secs = int(body[:2]), int(body[2:4]), float(body[4:])
    elif hemi in ("E", "W"):
        deg, mins, secs = int(body[:3]), int(body[3:5]), float(body[5:])
    else:
        raise ValueError(f"Invalid DMS hemisphere: {dms}")
    val = deg + mins / 60.0 + secs / 3600.0
    if hemi in ("S", "W"):
        val = -val
    return round(val, 6)


def geodesic_bearing(lat1_dms: str, lon1_dms: str, lat2_dms: str, lon2_dms: str) -> float:
    """Initial true bearing (degrees 0-360) from THR1 to THR2."""
    lat1 = math.radians(dms_to_deg(lat1_dms))
    lon1 = math.radians(dms_to_deg(lon1_dms))
    lat2 = math.radians(dms_to_deg(lat2_dms))
    lon2 = math.radians(dms_to_deg(lon2_dms))
    dlon = lon2 - lon1
    y = math.sin(dlon) * math.cos(lat2)
    x = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(dlon)
    return round((math.degrees(math.atan2(y, x)) + 360.0) % 360.0, 2)


def point_in_ring(lon: float, lat: float, ring: list) -> bool:
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        if ((yi > lat) != (yj > lat)) and (lon < ((xj - xi) * (lat - yi)) / (yj - yi) + xi):
            inside = not inside
        j = i
    return inside


def point_in_geom(lon: float, lat: float, geom: dict) -> bool:
    gtype = geom.get("type")
    polys = [geom["coordinates"]] if gtype == "Polygon" else geom["coordinates"] if gtype == "MultiPolygon" else []
    for poly in polys:
        if poly and point_in_ring(lon, lat, poly[0]) and not any(point_in_ring(lon, lat, h) for h in poly[1:]):
            return True
    return False


def find_province(lon: float, lat: float, provinces: dict, fallback: str) -> str:
    for feat in provinces.get("features", []):
        if point_in_geom(lon, lat, feat.get("geometry", {})):
            return feat.get("properties", {}).get("name") or fallback
    return fallback


# Verified from CATS eAIP Kingdom of Cambodia (AD 1.3 & AD 2, AMDT 01/26)
AERODROMES = [
    {
        "icao": "VDBG",
        "iata": "BBM",
        "name": "Battambang Airport",
        "provinceFallback": "Battambang",
        "latDms": "130544N",
        "lonDms": "1031327E",
        "elevFt": 59,
        "note": "CATS AD 2.2 · NTL VFR · SR-SS",
        "comms": [
            ("TWR", "122.400"),
            ("ACC", "127.500 / 132.400"),
        ],
        "navaids": [],
        "runways": [
            ("07", "1600x34m", "130535.06N", "1031303.11E"),
            ("25", "1600x34m", "130553.59N", "1031352.28E"),
        ],
    },
    {
        "icao": "VDDS",
        "iata": "DSY",
        "name": "Dara Sakor Airport",
        "provinceFallback": "Koh Kong",
        "latDms": "105452N",
        "lonDms": "1031336E",
        "elevFt": 60,
        "note": "CATS AD 2.2 · NTL IFR/VFR · 0200-1000 UTC",
        "comms": [
            ("TWR", "118.850"),
            ("APP", "124.000 (Sihanouk)"),
            ("ATIS", "128.150"),
        ],
        "navaids": [
            ("VOR", "112.800 (DSK CH 75X)", "DSK"),
            ("ILS", "21 111.500 (IDSK CH 52X)", "IDSK"),
        ],
        "runways": [
            ("03", "3200x45m", "105405.81N", "1031312.13E"),
            ("21", "3200x45m", "105538.40N", "1031400.35E"),
        ],
    },
    {
        "icao": "VDKK",
        "iata": "KKZ",
        "name": "Koh Kong Airport",
        "provinceFallback": "Koh Kong",
        "latDms": "113647N",
        "lonDms": "1025951E",
        "elevFt": 16,
        "note": "CATS AD 2.2 · NTL VFR · Laterite · SR-SS",
        "comms": [
            ("TWR", "125.000"),
            ("ACC", "127.500 / 132.400"),
        ],
        "navaids": [],
        "runways": [
            ("12", "1300x30m", "113658.81N", "1025933.40E"),
            ("30", "1300x30m", "113636.47N", "1030009.83E"),
        ],
    },
    {
        "icao": "VDPP",
        "iata": "PNH",
        "name": "Phnom Penh International Airport",
        "provinceFallback": "Phnom Penh",
        "latDms": "113248N",
        "lonDms": "1045039E",
        "elevFt": 40,
        "note": "CATS AD 2.2 · INTL IFR/VFR · 2300-2000 UTC",
        "comms": [
            ("TWR", "118.000"),
            ("APP", "123.800"),
            ("ATIS", "127.250"),
            ("D-ATIS", "131.450"),
        ],
        "navaids": [
            ("VOR", "114.300 (PNH CH 90X)", "PNH"),
            ("ILS", "23 109.700 (PNP CH 34X)", "PNP"),
        ],
        "runways": [
            ("05", "3000x45m", "113213.46N", "1045003.40E"),
            ("23", "3000x45m", "113321.56N", "1045114.30E"),
        ],
    },
    {
        "icao": "VDSA",
        "iata": "SAI",
        "name": "Siem Reap Angkor International Airport",
        "provinceFallback": "Siem Reap",
        "latDms": "132209N",
        "lonDms": "1041323E",
        "elevFt": 191,
        "note": "CATS AD 2.2 · INTL IFR/VFR · 2300-2000 UTC",
        "comms": [
            ("TWR", "118.800"),
            ("GND", "121.900"),
            ("APP", "123.900"),
            ("ATIS", "129.450"),
            ("D-ATIS", "131.450"),
        ],
        "navaids": [
            ("VOR", "112.000 (REP CH 57X)", "REP"),
            ("ILS", "05 108.900 (ISAA CH 26X)", "ISAA"),
            ("ILS", "23 110.900 (ISAI CH 46X)", "ISAI"),
        ],
        "runways": [
            ("05", "3600x45m", "132130.02N", "1041239.00E"),
            ("23", "3600x45m", "132248.68N", "1041407.71E"),
        ],
    },
    {
        "icao": "VDST",
        "iata": "TNX",
        "name": "Stung Treng Airport",
        "provinceFallback": "Stung Treng",
        "latDms": "133153N",
        "lonDms": "1060051E",
        "elevFt": 197,
        "note": "CATS AD 2.2 · NTL VFR · SR-SS",
        "comms": [
            ("TWR", "122.800"),
            ("ACC", "127.500 / 132.400"),
        ],
        "navaids": [],
        "runways": [
            ("02", "1300x29m", "133133.53N", "1060044.88E"),
            ("20", "1300x29m", "133213.62N", "1060058.72E"),
        ],
    },
    {
        "icao": "VDSV",
        "iata": "KOS",
        "name": "Sihanouk International Airport",
        "provinceFallback": "Preah Sihanouk",
        "latDms": "103429N",
        "lonDms": "1033803E",
        "elevFt": 10,
        "note": "CATS AD 2.2 · INTL IFR/VFR · 2300-1700 UTC",
        "comms": [
            ("TWR", "118.200"),
            ("APP", "124.000"),
            ("ATIS", "128.500"),
        ],
        "navaids": [
            ("VOR", "116.000 (KOS CH 107X)", "KOS"),
            ("ILS", "21 109.100 (IKOS CH 28X)", "IKOS"),
        ],
        "runways": [
            ("03", "3300x45m", "103333.45N", "1033733.24E"),
            ("21", "3300x45m", "103504.72N", "1033822.15E"),
        ],
    },
    {
        "icao": "VDTI",
        "iata": "KTI",
        "name": "Techo International Airport",
        "provinceFallback": "Kandal",
        "latDms": "112136N",
        "lonDms": "1045516E",
        "elevFt": 22,
        "note": "CATS AD 2.2 · INTL IFR/VFR · 2300-2000 UTC",
        "comms": [
            ("TWR", "118.000"),
            ("GND", "121.900"),
            ("APP", "123.800"),
            ("ATIS", "127.250"),
            ("D-ATIS", "131.450"),
        ],
        "navaids": [
            ("VOR", "111.000 (TIA CH 47X)", "TIA"),
            ("ILS", "05 108.750 (IKTA CH 24Y)", "IKTA"),
            ("ILS", "23 110.100 (IKTI CH 38X)", "IKTI"),
        ],
        "runways": [
            ("05", "4000x60m", "112051.94N", "1045427.95E"),
            ("23", "4000x60m", "112220.08N", "1045605.11E"),
        ],
    },
]

# Verified from CATS eAIP ENR 5.1 (02 November 23, AIRAC AMDT 11/23; ENR 5.2 NIL)
ENR51_AIRSPACE = [
    {
        "id": "VDP1",
        "type": "P",
        "name": "PHNOM PENH",
        "color": COLORS["P"],
        "limits": "UNL / GND",
        "activity": "H24",
        "desc": "Royal Palace, Phnom Penh City. Exempt: aircraft operating in accordance with IFR, ATC clearance. CATS ENR 5.1; planning only.",
        "shape": "circle",
        "lat": dms_to_deg("113336N"),
        "lng": dms_to_deg("1045500E"),
        "radiusNM": 2.5,
    },
    {
        "id": "VDP2",
        "type": "P",
        "name": "SIEM REAP",
        "color": COLORS["P"],
        "limits": "UNL / GND",
        "activity": "H24",
        "desc": "Angkor Wat Temple. CATS ENR 5.1; planning only.",
        "shape": "circle",
        "lat": dms_to_deg("132618N"),
        "lng": dms_to_deg("1035242E"),
        "radiusNM": 2.5,
    },
    {
        "id": "VDR3",
        "type": "R",
        "name": "KANDAL",
        "color": COLORS["R"],
        "limits": "10000 FT / GND",
        "activity": "H24",
        "desc": "Head of State Residence. CATS ENR 5.1; planning only.",
        "shape": "circle",
        "lat": dms_to_deg("112657N"),
        "lng": dms_to_deg("1045726E"),
        "radiusNM": 2.5,
    },
]


def load_provinces(path: Path) -> tuple[dict, str]:
    raw = path.read_bytes()
    sha256 = hashlib.sha256(raw).hexdigest()
    gj = json.loads(raw.decode("utf-8"))
    assert gj.get("type") == "FeatureCollection", "Expected GeoJSON FeatureCollection"
    features = []
    for feat in gj.get("features", []):
        props = dict(feat.get("properties") or {})
        name = (props.get("shapeName") or props.get("name") or "").strip()
        if name.endswith(" Province"):
            name = name[: -len(" Province")].strip()
        features.append({
            "type": "Feature",
            "properties": {
                "name": name,
                "shapeName": props.get("shapeName", name),
                "shapeISO": props.get("shapeISO", ""),
            },
            "geometry": feat["geometry"],
        })
    assert len(features) == 25, f"Expected 25 Cambodia ADM1 units, got {len(features)}"
    return {"type": "FeatureCollection", "features": features}, sha256


def build_database(provinces: dict, provinces_sha256: str) -> dict:
    ap_rows = []
    ad_lines = ["# Cambodia AD details from CATS eAIP AMDT 01/26 (eff. 2026-10-29)"]
    rwy_lines = ["# Cambodia RWY details from CATS eAIP AD 2.12 (eff. 2026-10-29)"]

    for ad in sorted(AERODROMES, key=lambda x: x["icao"]):
        lat = dms_to_deg(ad["latDms"])
        lon = dms_to_deg(ad["lonDms"])
        prov = find_province(lon, lat, provinces, ad["provinceFallback"])
        ap_rows.append([
            ad["icao"],
            ad["iata"],
            ad["name"],
            prov,
            lat,
            lon,
            ad["elevFt"],
            ad["note"],
        ])
        for k, v in ad["comms"]:
            ad_lines.append(f"{ad['icao']} | {k} | {v}")
        morse_ids = []
        for k, v, ident in ad["navaids"]:
            ad_lines.append(f"{ad['icao']} | {k} | {v}")
            if ident and ident not in morse_ids:
                morse_ids.append(ident)
        if morse_ids:
            ad_lines.append(f"{ad['icao']} | MORSE | {' '.join(morse_ids)}")
        r1, r2 = ad["runways"]
        brg1 = geodesic_bearing(r1[2], r1[3], r2[2], r2[3])
        brg2 = geodesic_bearing(r2[2], r2[3], r1[2], r1[3])
        rwy_lines.append(f"{ad['icao']} | {r1[0]} | {brg1} | {r1[1]} | {r1[2]} | {r1[3]}")
        rwy_lines.append(f"{ad['icao']} | {r2[0]} | {brg2} | {r2[1]} | {r2[2]} | {r2[3]}")

    return {
        "code": "KH",
        "name": "ANF-Cambodia",
        "effectiveDate": EFFECTIVE_DATE,
        "publicationDate": PUBLICATION_DATE,
        "amendment": AMENDMENT,
        "source": SOURCE_NAME,
        "sourceUrl": SOURCE_URL,
        "releaseReady": False,
        "notForNavigation": True,
        "status": "owner-supplied-aip-review",
        "enr51RecordsComplete": True,
        "omittedAirspace": [],
        "geographicSource": {
            "boundarySource": "geoBoundaries gbOpen KHM ADM1 (OpenStreetMap / Wambacher)",
            "boundaryLicense": "Open Data Commons Open Database License 1.0",
            "boundaryYear": "2017",
            "admUnitCount": 25,
            "sha256": provinces_sha256,
        },
        "provinces": provinces,
        "airports": {
            "airports": ap_rows,
            "ad": "\n".join(ad_lines),
            "rwy": "\n".join(rwy_lines),
        },
        "airspace": {
            "airspace": ENR51_AIRSPACE,
        },
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--provinces", required=True, help="Path to geoBoundaries-KHM-ADM1_simplified.geojson")
    ap.add_argument("--out-dir", default=str(ROOT / "AirNavFlow/packs/KH"))
    args = ap.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    provinces, prov_sha = load_provinces(Path(args.provinces))
    db = build_database(provinces, prov_sha)

    db_path = out_dir / "database.review.json"
    db_path.write_text(json.dumps(db, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {db_path} ({db_path.stat().st_size} bytes): {len(db['airports']['airports'])} airports, {len(db['airspace']['airspace'])} airspaces, {len(db['provinces']['features'])} provinces")

    garmin_path = out_dir / "garmin.json"
    subprocess.run(
        [sys.executable, str(ROOT / "tools/build_garmin_pack.py"), str(db_path), str(garmin_path), "--date", EFFECTIVE_DATE],
        check=True,
    )
    print(f"Wrote {garmin_path} ({garmin_path.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
