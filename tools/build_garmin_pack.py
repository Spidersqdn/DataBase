"""Convert a country pack database.json / database.review.json into a compact
garmin.json for the AirNavFlow Garmin Connect IQ watch app.

Usage:
    python3 tools/build_garmin_pack.py <input-database.json> <output-garmin.json> [--date YYYY-MM-DD]

Output schema (matches AirNavFlow/data/garmin-airports.json):
    {
      "v": "YYYY-MM-DD",
      "ap": [[icao, name, lat, lon, elev_ft, [[key, val], ...]], ...],
      "as": [[type(P/R/D/C/T), id, limits, shape(C|S|P), data], ...]
    }
"""
import argparse
import datetime
import json
import math
import os
import sys
from pathlib import Path

MAX_POLY_PTS = 32


def parse_pipe_rows(text):
    rows = []
    for line in (text or "").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            rows.append([c.strip() for c in line.split("|")])
    return rows


def build_airport_info(ad_text, rwy_text):
    info = {}
    for r in parse_pipe_rows(ad_text):
        if len(r) >= 3 and r[1].upper() != "MORSE":
            info.setdefault(r[0].upper(), []).append([r[1], r[2]])
    rwy = {}
    for r in parse_pipe_rows(rwy_text):
        if len(r) >= 2:
            rwy.setdefault(r[0].upper(), []).append(r)
    for icao, ends in rwy.items():
        txt = []
        for i in range(0, len(ends) - 1, 2):
            a, b = ends[i], ends[i + 1]
            dim = (" " + a[3]) if len(a) > 3 and a[3] else ""
            txt.append(a[1] + "/" + b[1] + dim)
        if txt:
            info.setdefault(icao, []).insert(0, ["RWY", ", ".join(txt)])
    return info


def detect_circle(pts):
    """If a polygon is a tessellated circle (>= 24 pts, uniform radius within 3%),
    return (center_lat, center_lon, radius_nm); otherwise None."""
    n = len(pts)
    if n < 24:
        return None
    clat = sum(p[0] for p in pts) / n
    clon = sum(p[1] for p in pts) / n
    cos_lat = max(0.1, math.cos(math.radians(clat)))
    radii = []
    angles = []
    for lat, lon in pts:
        dy = (lat - clat) * 60.0
        dx = (lon - clon) * 60.0 * cos_lat
        radii.append(math.hypot(dx, dy))
        angles.append(math.degrees(math.atan2(dy, dx)) % 360.0)
    mean_r = sum(radii) / n
    if mean_r < 0.05:
        return None
    if (max(radii) - min(radii)) / mean_r > 0.03:
        return None
    angles.sort()
    max_gap = max((angles[(i + 1) % n] - angles[i]) % 360.0 for i in range(n))
    if max_gap > 20.0:
        return None
    return (round(clat, 4), round(clon, 4), round(mean_r, 2))


def _perp_dist(pt, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    if dx == 0.0 and dy == 0.0:
        return math.hypot(pt[0] - a[0], pt[1] - a[1])
    t = max(0.0, min(1.0, ((pt[0] - a[0]) * dx + (pt[1] - a[1]) * dy) / (dx * dx + dy * dy)))
    return math.hypot(pt[0] - (a[0] + t * dx), pt[1] - (a[1] + t * dy))


def _rdp(pts, eps):
    if len(pts) <= 2:
        return pts
    max_d = -1.0
    idx = 0
    for i in range(1, len(pts) - 1):
        d = _perp_dist(pts[i], pts[0], pts[-1])
        if d > max_d:
            max_d = d
            idx = i
    if max_d > eps:
        left = _rdp(pts[: idx + 1], eps)
        right = _rdp(pts[idx:], eps)
        return left[:-1] + right
    return [pts[0], pts[-1]]


def simplify_ring(pts, max_pts=MAX_POLY_PTS):
    """Simplify a closed polygon ring (without duplicate closing vertex) so it fits
    safely within Garmin watch polygon/storage budgets."""
    ring = list(pts)
    if len(ring) > 1 and ring[0][0] == ring[-1][0] and ring[0][1] == ring[-1][1]:
        ring.pop()
    if len(ring) <= max_pts:
        return ring
    eps = 0.002
    while eps <= 0.2:
        # Split at the two farthest vertices so closed rings simplify symmetrically.
        closed = ring + [ring[0]]
        simp = _rdp(closed, eps)
        if len(simp) > 1 and simp[0] == simp[-1]:
            simp.pop()
        if 3 <= len(simp) <= max_pts:
            return simp
        eps *= 1.5
    # Fallback uniform decimation if ring is still too dense.
    step = len(ring) / float(max_pts)
    return [ring[int(i * step)] for i in range(max_pts)]


def convert_airspace(zones):
    asp = []
    for zone in zones or []:
        ztype = (zone.get("type") or "").upper()
        if ztype not in ("P", "R", "D"):
            continue
        head = [ztype, str(zone.get("id") or ""), str(zone.get("limits") or "")]
        shape = zone.get("shape")
        if shape in ("circle", "sector"):
            data = [round(float(zone["lat"]), 4), round(float(zone["lng"]), 4), round(float(zone["radiusNM"]), 2)]
            if shape == "sector":
                data.extend([zone.get("startBearing", 0), zone.get("endBearing", 360)])
            asp.append(head + ["C" if shape == "circle" else "S", data])
        elif zone.get("points"):
            pts = [[float(p[0]), float(p[1])] for p in zone["points"] if len(p) >= 2]
            if len(pts) < 3:
                continue
            circ = detect_circle(pts)
            if circ is not None:
                asp.append(head + ["C", [circ[0], circ[1], circ[2]]])
            else:
                simp = simplify_ring(pts)
                if len(simp) < 3:
                    continue
                asp.append(head + ["P", [round(v, 4) for p in simp for v in p[:2]]])
    return asp


def convert_ctr_tma(zones, max_pts=24):
    asp = []
    for zone in zones or []:
        kind = (zone.get("kind") or "").upper()
        if kind not in ("CTR", "TMA"):
            continue
        ztype = "C" if kind == "CTR" else "T"
        head = [ztype, str(zone.get("id") or ""), str(zone.get("limits") or "")]
        shape = zone.get("shape")
        if shape == "circle":
            asp.append(
                head
                + [
                    "C",
                    [round(float(zone["lat"]), 4), round(float(zone["lng"]), 4), round(float(zone["radiusNM"]), 2)],
                ]
            )
        elif zone.get("points"):
            pts = [[float(p[0]), float(p[1])] for p in zone["points"] if len(p) >= 2]
            if len(pts) < 3:
                continue
            circ = detect_circle(pts)
            if circ is not None:
                asp.append(head + ["C", [circ[0], circ[1], circ[2]]])
            else:
                simp = simplify_ring(pts, max_pts=max_pts)
                if len(simp) < 3:
                    continue
                asp.append(head + ["P", [round(v, 4) for p in simp for v in p[:2]]])
    return asp


def convert_database(db, date_str=None):
    ap_block = db.get("airports") or {}
    ap_rows = ap_block.get("airports") if isinstance(ap_block, dict) else ap_block
    info = build_airport_info(
        ap_block.get("ad", "") if isinstance(ap_block, dict) else "",
        ap_block.get("rwy", "") if isinstance(ap_block, dict) else "",
    )
    out, seen = [], set()
    for a in ap_rows or []:
        if len(a) < 7:
            continue
        icao = str(a[0]).strip().upper()
        if not icao or icao in seen:
            continue
        seen.add(icao)
        name = str(a[2] or "").strip()
        lat = round(float(a[4]), 5)
        lon = round(float(a[5]), 5)
        elev = int(round(float(a[6] or 0)))
        out.append([icao, name, lat, lon, elev, info.get(icao, [])])

    as_block = db.get("airspace") or {}
    zones = as_block.get("airspace") if isinstance(as_block, dict) else as_block
    ctr_tma = as_block.get("ctrTma") if isinstance(as_block, dict) else []
    asp = convert_airspace(zones) + convert_ctr_tma(ctr_tma)

    stamp = date_str or datetime.date.today().isoformat()
    return {"v": stamp, "ap": out, "as": asp}


def main():
    parser = argparse.ArgumentParser(description="Build compact garmin.json from a country pack database JSON.")
    parser.add_argument("input", help="Path to database.json or database.review.json")
    parser.add_argument("output", help="Path to output garmin.json")
    parser.add_argument("--date", default=None, help="Override version date (YYYY-MM-DD)")
    args = parser.parse_args()

    src = Path(args.input)
    dst = Path(args.output)
    db = json.loads(src.read_text(encoding="utf-8"))
    payload = convert_database(db, date_str=args.date)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(
        f"{dst.name}: {len(payload['ap'])} airports, {len(payload['as'])} airspaces, {os.path.getsize(dst)} bytes",
        file=sys.stderr,
    )


if __name__ == "__main__":
    main()
