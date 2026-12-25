"""Georeference Vietnam VATM eAIP AD 2 chart pages (vector text layer + border-strip OCR fallback).

Handles VATM chart coordinate styles:
  - Inline DM/DMS: '106°40'E', '21°17'N', '21°12'48"N'
  - Stacked / split DD° + MM' or bare DD + MM' (where ° is drawn as a vector glyph):
    '09°' / "40'", '21' / "00’", '105' / "30’E"
  - Split DMS: '108' + "06'29''E", '20' + '49'41"N'
  - Rotated pages (page.rotation != 0) via page.rotation_matrix
  - North-up graticule fit (preferred) and 90-degree rotated graticule fit (fallback)
  - Optional border-strip OCR fallback on raster-only (no-text) pages

Returns (geo, nts) in AirNavFlow app-render pixels (long side 2600 px), matching
tools/charts_aip.py, tools/malaysia_georef.py, and tools/cambodia_georef.py.
"""
import json
import math
import os
import re
import sys
from pathlib import Path

os.environ.setdefault("OMP_THREAD_LIMIT", "1")

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from chart_georef import _cands, _merge  # noqa: E402

try:
    import pytesseract
    from PIL import Image
except ImportError:  # pragma: no cover
    pytesseract = None
    Image = None

VN_LAT = (7.0, 24.0)
VN_LON = (101.5, 112.0)

DEG = r"[°ºo]"
PRIME = r"[′'’‘´ʹ]"
DPRIME = r'(?:[″"”]|''|\'\')'
DMS_RE = re.compile(
    rf"^(\d{{1,3}})\s*{DEG}\s*(\d{{1,2}})\s*{PRIME}(?:\s*(\d{{1,2}}(?:\.\d+)?)\s*(?:{DPRIME})?)?\s*([NSEW])?$",
    re.I,
)
DEG_ONLY_RE = re.compile(rf"^(\d{{1,3}}){DEG}?$")
MIN_ONLY_RE = re.compile(rf"^(\d{{2}}){PRIME}([NSEW])?$", re.I)
MIN_SEC_RE = re.compile(rf"^(\d{{2}}){PRIME}(\d{{2}}(?:\.\d+)?)(?:{DPRIME})?([NSEW])?$", re.I)

HARD_SKIP_RE = re.compile(
    r"TABULAR\s+DESCRIPTION|CODING\s+TABLE|WAYPOINT\s+LIST|OPERATING\s+MINIMA|"
    r"INS\s+COORDINATES|OBSTACLE\s+CHART|PRECISION\s+APPROACH\s+TERRAIN|"
    r"AIRCRAFT\s+PARKING|DOCKING\s+CHART|CONNECTING\s+TRACK\s+SPECIFICATION",
    re.I,
)
NTS_RE = re.compile(r"NOT\s+TO\s+SCALE", re.I)
SCALE_RE = re.compile(r"SCALE\s*1\s*:\s*\d", re.I)


def load_vn_arps(db_path: Path | None = None) -> dict[str, tuple[float, float]]:
    path = db_path or (ROOT / "AirNavFlow/packs/VN/database.review.json")
    arps: dict[str, tuple[float, float]] = {}
    if path.is_file():
        data = json.loads(path.read_text(encoding="utf-8"))
        for row in (data.get("airports") or {}).get("airports") or []:
            if isinstance(row, list) and len(row) >= 6 and isinstance(row[0], str):
                arps[row[0].upper()] = (float(row[4]), float(row[5]))
    return arps


def _display_words(page):
    """Return words with bounding boxes transformed into displayed page.rect space."""
    ws = page.get_text("words")
    if page.rotation == 0:
        return ws
    m = page.rotation_matrix
    out = []
    for w in ws:
        r = pymupdf.Rect(w[0], w[1], w[2], w[3]) * m
        out.append((r.x0, r.y0, r.x1, r.y1, w[4], w[5], w[6], w[7]))
    return out


def _classify(deg: int, val: float, hemi: str) -> str | None:
    if VN_LAT[0] <= val <= VN_LAT[1] and (hemi == "N" or (not hemi and 7 <= deg <= 24)):
        return "lat"
    if VN_LON[0] <= val <= VN_LON[1] and (hemi == "E" or (not hemi and 102 <= deg <= 112)):
        return "lon"
    # Handle occasional VATM typo like '105 30'N' where 3-digit deg is clearly longitude
    if 102 <= deg <= 112 and VN_LON[0] <= val <= VN_LON[1]:
        return "lon"
    return None


def _extract_grid_labels(words):
    lat, lon, used = [], [], set()

    # 1) Inline or multi-word adjacent DM / DMS tokens
    for i, w in enumerate(words):
        if i in used:
            continue
        t0 = w[4]
        if not re.match(rf"^\d{{1,3}}(?:{DEG}|$)", t0):
            continue
        for n in (4, 3, 2, 1):
            if i + n > len(words):
                continue
            grp = words[i:i + n]
            x0 = min(g[0] for g in grp)
            y0 = min(g[1] for g in grp)
            x1 = max(g[2] for g in grp)
            y1 = max(g[3] for g in grp)
            if (x1 - x0) > 95 or (y1 - y0) > 55:
                continue
            m = DMS_RE.fullmatch("".join(g[4] for g in grp))
            if not m:
                continue
            deg, mn = int(m.group(1)), int(m.group(2))
            sec = float(m.group(3)) if m.group(3) else 0.0
            hemi = (m.group(4) or "").upper()
            if mn >= 60 or sec >= 60:
                continue
            val = deg + mn / 60.0 + sec / 3600.0
            kind = _classify(deg, val, hemi)
            if kind == "lat":
                lat.append(((x0, y0, x1, y1), val))
                used.update(range(i, i + n))
                break
            if kind == "lon":
                lon.append(((x0, y0, x1, y1), val))
                used.update(range(i, i + n))
                break

    # 2) Stacked or split DD[°] + MM'[SS"] pairs (handles vector-drawn ° and any word order)
    deg_toks, min_toks = [], []
    for i, w in enumerate(words):
        if i in used:
            continue
        md = DEG_ONLY_RE.fullmatch(w[4])
        if md:
            deg = int(md.group(1))
            if (7 <= deg <= 24) or (102 <= deg <= 112):
                deg_toks.append((i, w, deg))
                continue
        mm = MIN_ONLY_RE.fullmatch(w[4])
        if mm:
            min_toks.append((i, w, int(mm.group(1)), 0.0, (mm.group(2) or "").upper()))
            continue
        ms = MIN_SEC_RE.fullmatch(w[4])
        if ms:
            min_toks.append((i, w, int(ms.group(1)), float(ms.group(2)), (ms.group(3) or "").upper()))

    used_min = set()
    for _, dw, deg in deg_toks:
        dx, dy = (dw[0] + dw[2]) / 2, (dw[1] + dw[3]) / 2
        best_m = None
        for mi, mw, mn, sec, hemi in min_toks:
            if mi in used_min or mn >= 60 or sec >= 60:
                continue
            mx, my = (mw[0] + mw[2]) / 2, (mw[1] + mw[3]) / 2
            if abs(mx - dx) <= 28 and abs(my - dy) <= 24:
                dist = math.hypot(mx - dx, my - dy)
                if best_m is None or dist < best_m[0]:
                    best_m = (dist, mi, mw, mn, sec, hemi)
        if not best_m:
            continue
        _, mi, mw, mn, sec, hemi = best_m
        val = deg + mn / 60.0 + sec / 3600.0
        box = (min(dw[0], mw[0]), min(dw[1], mw[1]), max(dw[2], mw[2]), max(dw[3], mw[3]))
        kind = _classify(deg, val, hemi)
        if kind == "lat":
            lat.append((box, val))
            used_min.add(mi)
        elif kind == "lon":
            lon.append((box, val))
            used_min.add(mi)

    return lat, lon


def _border_segments(page, boxes):
    def overlaps(rect):
        rx0, ry0, rx1, ry1 = rect
        return any(rx1 >= bx0 and rx0 <= bx1 and ry1 >= by0 and ry0 <= by1 for bx0, by0, bx1, by1 in boxes)

    m = page.rotation_matrix if page.rotation != 0 else None
    hs, vs = [], []
    for dr in page.get_cdrawings():
        r = pymupdf.Rect(dr["rect"]) * m if m else pymupdf.Rect(dr["rect"])
        if not overlaps((r.x0, r.y0, r.x1, r.y1)):
            continue
        for it in dr["items"]:
            if it[0] != "l":
                continue
            a = pymupdf.Point(it[1]) * m if m else pymupdf.Point(it[1])
            b = pymupdf.Point(it[2]) * m if m else pymupdf.Point(it[2])
            if abs(a.y - b.y) < 0.35 and abs(a.x - b.x) >= 3:
                hs.append((a.y, min(a.x, b.x), max(a.x, b.x)))
            elif abs(a.x - b.x) < 0.35 and abs(a.y - b.y) >= 3:
                vs.append((a.x, min(a.y, b.y), max(a.y, b.y)))
    return hs, vs


def _snap_tick(c, lo, hi, segs, tol=3.5, reach=25.0):
    hits = []
    for pos, s0, s1 in segs:
        d = abs(pos - c)
        if d <= tol and s0 <= hi + reach and s1 >= lo - reach:
            hits.append((d, s1 - s0, pos))
    if not hits:
        return c
    close = [h for h in hits if h[0] <= 2.0]
    if close:
        close.sort(key=lambda h: (-h[1], h[0]))
        return close[0][2]
    hits.sort(key=lambda h: (h[0], -h[1]))
    return hits[0][2]


def _ocr_border_labels(page):
    """Lightweight border-strip OCR fallback for raster-only (no-text) pages."""
    if pytesseract is None or Image is None:
        return [], []
    W, H = page.rect.width, page.rect.height
    dpi = 220
    s = dpi / 72.0
    lat, lon = [], []

    def ocr_clip(rect, rot=0):
        pix = page.get_pixmap(matrix=pymupdf.Matrix(s, s), clip=rect, colorspace=pymupdf.csGRAY)
        im = Image.frombytes("L", [pix.width, pix.height], pix.samples)
        if rot:
            im = im.rotate(rot, expand=True)
        d = pytesseract.image_to_data(im, config="--psm 11", output_type=pytesseract.Output.DICT)
        words = []
        for i, t in enumerate(d["text"]):
            t = t.strip()
            if not t or float(d["conf"][i]) < 25:
                continue
            lx, ty, ww, hh = d["left"][i], d["top"][i], d["width"][i], d["height"][i]
            if rot == 90:
                px0 = rect.x0 + (im.height - (ty + hh)) / s
                px1 = rect.x0 + (im.height - ty) / s
                py0 = rect.y0 + lx / s
                py1 = rect.y0 + (lx + ww) / s
            elif rot == 270:
                px0 = rect.x0 + ty / s
                px1 = rect.x0 + (ty + hh) / s
                py0 = rect.y0 + (im.width - (lx + ww)) / s
                py1 = rect.y0 + (im.width - lx) / s
            else:
                px0 = rect.x0 + lx / s
                px1 = rect.x0 + (lx + ww) / s
                py0 = rect.y0 + ty / s
                py1 = rect.y0 + (ty + hh) / s
            words.append((px0, py0, px1, py1, t, 0, 0, i))
        return words

    top = pymupdf.Rect(0, 0, W, H * 0.16)
    bot = pymupdf.Rect(0, H * 0.84, W, H)
    left = pymupdf.Rect(0, 0, W * 0.16, H)
    right = pymupdf.Rect(W * 0.84, 0, W, H)
    for clip in (top, bot, left, right):
        la, lo = _extract_grid_labels(ocr_clip(clip, 0))
        lat.extend(la)
        lon.extend(lo)
    if len(lat) < 2:
        for clip in (left, right):
            la, _ = _extract_grid_labels(ocr_clip(clip, 270))
            lat.extend(la)
    return lat, lon


def _fit_from_labels(raw_lat, raw_lon, W, H, hs, vs, arp=None):
    lat_y = _merge([(_snap_tick((r[1] + r[3]) / 2, r[0], r[2], hs), v) for r, v in raw_lat], gap=20.0)
    lon_x = _merge([(_snap_tick((r[0] + r[2]) / 2, r[1], r[3], vs), v) for r, v in raw_lon], gap=20.0)
    cy = _cands(lat_y, tol=4.5)
    cx = _cands(lon_x, tol=4.5)

    ref_lat = arp[0] if arp else (sorted(v for _, v in lat_y)[len(lat_y) // 2] if lat_y else 16.0)
    cos = math.cos(math.radians(ref_lat))

    best = None
    # Orientation 0: north-up
    for ny, ay, by in cy:
        for nx, ax, bx in cx:
            if ay >= 0 or ax <= 0:
                continue
            k = (-ay) / (ax * cos)
            if 0.85 < k < 1.18:
                sc = (ny + nx,)
                if best is None or sc > best[1]:
                    best = ("nu", sc, ay, by, ax, bx)
    if not best and cx and not cy and len({round(v, 5) for _, v in lat_y}) == 1 and cx[0][1] > 0:
        ax, bx = cx[0][1], cx[0][2]
        ay = -ax * cos
        by = lat_y[0][1] - ay * lat_y[0][0]
        best = ("nu", (cx[0][0],), ay, by, ax, bx)
    elif not best and cy and not cx and len({round(v, 5) for _, v in lon_x}) == 1 and cy[0][1] < 0:
        ay, by = cy[0][1], cy[0][2]
        ax = -ay / cos
        bx = lon_x[0][1] - ax * lon_x[0][0]
        best = ("nu", (cy[0][0],), ay, by, ax, bx)

    # Orientation 1: 90-deg rotated chart
    if not best:
        lat_x = _merge([(_snap_tick((r[0] + r[2]) / 2, r[1], r[3], vs), v) for r, v in raw_lat], gap=20.0)
        lon_y = _merge([(_snap_tick((r[1] + r[3]) / 2, r[0], r[2], hs), v) for r, v in raw_lon], gap=20.0)
        clx = _cands(lat_x, tol=4.5)
        cly = _cands(lon_y, tol=4.5)
        for nx, ax, bx in clx:
            for ny, ay, by in cly:
                if not ((ax < 0 and ay < 0) or (ax > 0 and ay > 0)):
                    continue
                k = abs(ax) / (abs(ay) * cos)
                if 0.85 < k < 1.18:
                    sc = (nx + ny,)
                    if best is None or sc > best[1]:
                        best = ("rot", sc, ax, bx, ay, by)

    if not best:
        return None
    if best[0] == "nu":
        _, _, ay, by, ax, bx = best
        pts = [(u, v, ay * v * H + by, ax * u * W + bx)
               for u, v in ((0.1, 0.1), (0.9, 0.1), (0.1, 0.9), (0.9, 0.9))]
    else:
        _, _, ax, bx, ay, by = best
        pts = [(u, v, ax * u * W + bx, ay * v * H + by)
               for u, v in ((0.1, 0.1), (0.9, 0.1), (0.1, 0.9), (0.9, 0.9))]

    lats = [p[2] for p in pts]
    lons = [p[3] for p in pts]
    lat_span, lon_span = max(lats) - min(lats), max(lons) - min(lons)
    if not (0.005 <= lat_span <= 8.0 and 0.005 <= lon_span <= 8.0):
        return None
    if not (VN_LAT[0] - 1 <= min(lats) < max(lats) <= VN_LAT[1] + 1 and
            VN_LON[0] - 1 <= min(lons) < max(lons) <= VN_LON[1] + 1):
        return None
    if arp:
        if not (min(lats) - 0.15 <= arp[0] <= max(lats) + 0.15 and
                min(lons) - 0.15 <= arp[1] <= max(lons) + 0.15):
            return None

    scale = min(6, 2600 / max(W, H))
    return [[round(u * W * scale, 1), round(v * H * scale, 1), round(la, 6), round(lo, 6)]
            for u, v, la, lo in pts]


def vn_page_geo(page, arp=None, allow_ocr=True):
    """Return (geo, nts) in app-render pixels (long side 2600 px) for a Vietnam AIP chart page."""
    text = page.get_text("text")
    if HARD_SKIP_RE.search(text):
        return None, None
    if NTS_RE.search(text) and not SCALE_RE.search(text):
        return None, "Not to scale"

    W, H = page.rect.width, page.rect.height
    raw_lat, raw_lon = _extract_grid_labels(_display_words(page))
    if raw_lat and raw_lon:
        boxes = [(r[0] - 25, r[1] - 25, r[2] + 25, r[3] + 25) for r, _ in raw_lat + raw_lon]
        hs, vs = _border_segments(page, boxes)
        geo = _fit_from_labels(raw_lat, raw_lon, W, H, hs, vs, arp=arp)
        if geo:
            return geo, None

    if allow_ocr and len(text.strip()) < 30:
        o_lat, o_lon = _ocr_border_labels(page)
        if o_lat and o_lon:
            geo = _fit_from_labels(o_lat, o_lon, W, H, [], [], arp=arp)
            if geo:
                return geo, None

    return None, None
