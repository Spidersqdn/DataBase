"""Georeference Cambodia CATS eAIP AD 2 chart pages (text layer + border-strip OCR).

Supports both CATS graticule styles:
  - Style A (VDSA, VDSV, VDDS): horizontal '103° 30E' top/bottom + stacked '10° / 50 / N' left/right
  - Style B (VDTI): horizontal '104°30' E' top/bottom + 90-deg CCW vertical '11°40' N' left/right

Returns (geo, nts) in AirNavFlow app-render pixels (long side 2600 px), matching
tools/charts_aip.py and tools/malaysia_georef.py.
"""
import math
import os
import re
import sys
from pathlib import Path

os.environ.setdefault("OMP_THREAD_LIMIT", "1")

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chart_georef import _cands, _merge

try:
    import pytesseract
    from PIL import Image
except ImportError:  # pragma: no cover
    pytesseract = None
    Image = None

import pymupdf

KH_LAT = (9, 16)
KH_LON = (101, 109)
KH_ARPS = {
    "VDDS": (10.903, 103.149),
    "VDKK": (11.613, 102.997),
    "VDSA": (13.369, 104.223),
    "VDSV": (10.580, 103.637),
    "VDTI": (11.380, 104.938),
}

SKIP_RE = re.compile(
    r"AERODROME\s+OBSTACLE|PRECISION\s+APPROACH\s+TERRAIN|"
    r"PATH\s+TERM|CODING\s+TABLE|TABULAR\s+DESCRIPTION|WAYPOINT\s+LIST|"
    r"AIRCRAFT\s+PARKING|DOCKING\s+CHART|HOT\s*SPOTS?|"
    r"NOT\s+TO\s+SCALE",
    re.I,
)

DPI = 300
S = DPI / 72.0


def _fix_digits(s):
    return s.translate(str.maketrans("OoQDlI|", "0000111"))


def _ocr_words(img, upscale=2):
    if pytesseract is None:
        return []
    work = img.resize((img.width * upscale, img.height * upscale)) if upscale > 1 else img
    d = pytesseract.image_to_data(work, config="--psm 11", output_type=pytesseract.Output.DICT)
    out = []
    for i, t in enumerate(d["text"]):
        t = t.strip()
        if t and float(d["conf"][i]) >= 15:
            out.append((
                d["left"][i] / upscale,
                d["top"][i] / upscale,
                (d["left"][i] + d["width"][i]) / upscale,
                (d["top"][i] + d["height"][i]) / upscale,
                t,
            ))
    return out


def _parse_lon_strip(img, x_off_px, y_off_px):
    """Parse horizontal longitude labels like '104° 10E', '104°30' E', '103° 40E'."""
    words = _ocr_words(img, upscale=2)
    out, used = [], set()
    for i, _ in enumerate(words):
        if i in used:
            continue
        for n in (3, 2, 1):
            if i + n > len(words):
                continue
            grp = words[i:i + n]
            if any(abs((g[1] + g[3]) / 2 - (grp[0][1] + grp[0][3]) / 2) > 25 for g in grp):
                continue
            x0, y0 = min(g[0] for g in grp), min(g[1] for g in grp)
            x1, y1 = max(g[2] for g in grp), max(g[3] for g in grp)
            if (x1 - x0) > 260:
                continue
            s = "".join(g[4] for g in grp)
            m = re.fullmatch(
                r"[^\d]{0,2}(10[1-8]|109)[°º*o\s'\"]*([0-5OoQDlI|][0-9OoQDlI|])['’´′‘\"°\s]*[Ee]?\W{0,2}",
                s,
            )
            if not m:
                continue
            deg = int(m.group(1))
            mn = int(_fix_digits(m.group(2)))
            if mn >= 60 or not (KH_LON[0] <= deg <= KH_LON[1]):
                continue
            val = deg + mn / 60.0
            cx = (x0 + x1) / 2 + x_off_px
            cy = (y0 + y1) / 2 + y_off_px
            out.append(((cx / S - 10, cy / S - 5, cx / S + 10, cy / S + 5), val))
            used.update(range(i, i + n))
            break
    return out


def _parse_lat_strip_stacked(img, x_off_px, y_off_px):
    """Parse stacked lat labels on left/right border: '13°' (or '13') / '30' / 'N'."""
    words = _ocr_words(img, upscale=2)
    out = []
    for i, (x0, y0, x1, y1, t) in enumerate(words):
        m = re.fullmatch(r"[^\d]{0,2}(9|1[0-5])[°º*o]?\W{0,2}", _fix_digits(t))
        if not m:
            continue
        deg = int(m.group(1))
        cx = (x0 + x1) / 2
        best_mn = None
        for j, (mx0, my0, mx1, my1, mt) in enumerate(words):
            if j == i:
                continue
            dy = my0 - y1
            if 1 <= dy <= 45 and abs((mx0 + mx1) / 2 - cx) <= 35:
                mm = re.fullmatch(r"([0-5OoQDlI|][0-9OoQDlI|])['’´′‘\"Nn]?", mt)
                if mm:
                    mn = int(_fix_digits(mm.group(1)))
                    if mn < 60:
                        best_mn = (dy, mn, my1)
                        break
        if best_mn is not None:
            val = deg + best_mn[1] / 60.0
            mid_y = (y0 + best_mn[2] + 15) / 2 + y_off_px
            mid_x = cx + x_off_px
            out.append(((mid_x / S - 8, mid_y / S - 10, mid_x / S + 8, mid_y / S + 10), val))
    return out


def _parse_lat_strip_rotated(img, x_off_px, y_off_px):
    """Parse 90-deg CCW vertical lat labels like '11°40' N' by rotating strip 90-deg CW."""
    rot = img.rotate(-90, expand=True)
    h_orig = img.height
    words = _ocr_words(rot, upscale=2)
    out, used = [], set()
    for i, _ in enumerate(words):
        if i in used:
            continue
        for n in (3, 2, 1):
            if i + n > len(words):
                continue
            grp = words[i:i + n]
            if any(abs((g[1] + g[3]) / 2 - (grp[0][1] + grp[0][3]) / 2) > 25 for g in grp):
                continue
            x0, y0 = min(g[0] for g in grp), min(g[1] for g in grp)
            x1, y1 = max(g[2] for g in grp), max(g[3] for g in grp)
            if (x1 - x0) > 240:
                continue
            s = "".join(g[4] for g in grp)
            m = re.fullmatch(
                r"[^\d]{0,2}(9|1[0-5])[°º*o\s'\"]*([0-5OoQDlI|][0-9OoQDlI|])['’´′‘\"°\s]*[Nn]?\W{0,2}",
                s,
            )
            if not m:
                continue
            deg = int(m.group(1))
            mn = int(_fix_digits(m.group(2)))
            if mn >= 60 or not (KH_LAT[0] <= deg <= KH_LAT[1]):
                continue
            val = deg + mn / 60.0
            rx = (x0 + x1) / 2
            ry = (y0 + y1) / 2
            orig_y = (h_orig - 1 - rx) + y_off_px
            orig_x = ry + x_off_px
            out.append(((orig_x / S - 8, orig_y / S - 10, orig_x / S + 8, orig_y / S + 10), val))
            used.update(range(i, i + n))
            break
    return out


def _snap_border_ticks(page, raw_lat, raw_lon):
    lat_boxes = [(r[0] - 35, r[1] - 12, r[2] + 35, r[3] + 12) for r, _ in raw_lat]
    lon_boxes = [(r[0] - 12, r[1] - 35, r[2] + 12, r[3] + 35) for r, _ in raw_lon]

    def overlaps(rect, boxes):
        rx0, ry0, rx1, ry1 = rect
        return any(rx1 >= bx0 and rx0 <= bx1 and ry1 >= by0 and ry0 <= by1 for bx0, by0, bx1, by1 in boxes)

    hs, vs = [], []
    for dr in page.get_cdrawings():
        rect = dr["rect"]
        in_lat = overlaps(rect, lat_boxes)
        in_lon = overlaps(rect, lon_boxes)
        if not in_lat and not in_lon:
            continue
        for it in dr["items"]:
            if it[0] != "l":
                continue
            a, b = it[1], it[2]
            if in_lat and abs(a[1] - b[1]) < 0.4 and 2 <= abs(a[0] - b[0]) <= 30:
                hs.append((a[1], min(a[0], b[0]), max(a[0], b[0])))
            elif in_lon and abs(a[0] - b[0]) < 0.4 and 2 <= abs(a[1] - b[1]) <= 30:
                vs.append((a[0], min(a[1], b[1]), max(a[1], b[1])))

    def snap(c, lo, hi, segs, tol=8.0, reach=35.0):
        best = None
        for pos, s0, s1 in segs:
            d = abs(pos - c)
            if d <= tol and s0 <= hi + reach and s1 >= lo - reach:
                if best is None or d < best[0]:
                    best = (d, pos)
        return best[1] if best else c

    lat_pts = _merge([(snap((r[1] + r[3]) / 2, r[0], r[2], hs), v) for r, v in raw_lat])
    lon_pts = _merge([(snap((r[0] + r[2]) / 2, r[1], r[3], vs), v) for r, v in raw_lon])
    return lat_pts, lon_pts


def kh_page_geo(page, arp=None):
    """Return (geo, nts) in AirNavFlow app-render px for a Cambodia CATS AD 2 chart page."""
    txt = page.get_text("text")
    if SKIP_RE.search(txt):
        return None, None
    if pytesseract is None or Image is None:
        return None, None

    W, H = page.rect.width, page.rect.height
    pix = page.get_pixmap(dpi=DPI, colorspace=pymupdf.csGRAY)
    img = Image.frombytes("L", (pix.width, pix.height), pix.samples)
    iw, ih = img.size

    raw_lon = []
    for f0, f1 in ((0.09, 0.21), (0.58, 0.72), (0.80, 0.94)):
        yb0, yb1 = int(ih * f0), int(ih * f1)
        raw_lon += _parse_lon_strip(img.crop((int(iw * 0.06), yb0, int(iw * 0.95), yb1)), int(iw * 0.06), yb0)

    raw_lat = []
    for x_f0, x_f1 in ((0.06, 0.20), (0.82, 0.96)):
        xl0, xl1 = int(iw * x_f0), int(iw * x_f1)
        yl0, yl1 = int(ih * 0.11), int(ih * 0.92)
        strip = img.crop((xl0, yl0, xl1, yl1))
        raw_lat += _parse_lat_strip_stacked(strip, xl0, yl0)
        raw_lat += _parse_lat_strip_rotated(strip, xl0, yl0)

    if not raw_lat or not raw_lon:
        return None, None

    lat_pts, lon_pts = _snap_border_ticks(page, raw_lat, raw_lon)
    if not lat_pts or not lon_pts:
        return None, None

    latc = sorted(v for _, v in lat_pts)[len(lat_pts) // 2]
    cos = math.cos(math.radians(latc))
    cy = _cands(lat_pts, tol=5.0)
    cx = _cands(lon_pts, tol=5.0)
    best = None
    for ny, ay, by in cy:
        for nx, ax, bx in cx:
            if ay >= 0 or ax <= 0:
                continue
            k = (-ay) / (ax * cos)
            if 0.85 < k < 1.18 and (best is None or ny + nx > best[0]):
                best = (ny + nx, ay, by, ax, bx)

    scale = min(6, 2600 / max(W, H))
    if best:
        _, ay, by, ax, bx = best
    elif cx and not cy and len({round(v, 4) for _, v in lat_pts}) == 1 and cx[0][1] > 0:
        ax, bx = cx[0][1], cx[0][2]
        ay = -ax * cos
        by = lat_pts[0][1] - ay * lat_pts[0][0]
    elif cy and not cx and len({round(v, 4) for _, v in lon_pts}) == 1 and cy[0][1] < 0:
        ay, by = cy[0][1], cy[0][2]
        ax = -ay / cos
        bx = lon_pts[0][1] - ax * lon_pts[0][0]
    else:
        return None, None

    lat_top, lat_bot = ay * (0.1 * H) + by, ay * (0.9 * H) + by
    lon_l, lon_r = ax * (0.1 * W) + bx, ax * (0.9 * W) + bx
    if not (7 <= lat_bot < lat_top <= 17 and 99 <= lon_l < lon_r <= 110):
        return None, None
    if arp and (abs((lat_top + lat_bot) / 2 - arp[0]) > 2.5 or abs((lon_l + lon_r) / 2 - arp[1]) > 2.5):
        return None, None

    geo = [
        [round(u * W * scale, 1), round(v * H * scale, 1),
         round(ay * v * H + by, 6), round(ax * u * W + bx, 6)]
        for u, v in ((0.1, 0.1), (0.9, 0.1), (0.1, 0.9), (0.9, 0.9))
    ]
    return geo, None
