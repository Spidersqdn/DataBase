#!/usr/bin/env python3
"""Find the lat/long grid of a chart page from its labels ("14-00" = 14°00', "100-30" = 100°30')
and return control points [[u, v, lat, lon], ...] (u, v = fraction of page width / height).
Labels sit on the grid line or beside its tick mark: each label is snapped to the nearest
line segment across it, then lat(y) and lon(x) are fitted as straight lines (north-up chart).
Returns None when the page has no usable grid (NOT TO SCALE charts, text pages)."""
import math
import re

LBL = re.compile(r'^[NE]?(\d{2,3})-(\d{2}(?:\.\d+)?)$')



def _words(page):
    """page.get_text('words') without invisible text (alpha 0): Jeppesen plates carry a hidden copy of
    some grid labels about 10 pt off the visible one."""
    hidden = []
    try:
        for b in page.get_text('dict')['blocks']:
            for ln in b.get('lines', []):
                for sp in ln['spans']:
                    if sp.get('alpha', 255) == 0 and sp['text'].strip():
                        hidden.append(sp['bbox'])
    except Exception:
        hidden = []
    if not hidden:
        return page.get_text('words')
    def inside(w):   # the whole word lies in a hidden span
        return any(h[0] - 0.5 <= w[0] and w[2] <= h[2] + 0.5 and h[1] - 0.5 <= w[1] and w[3] <= h[3] + 0.5
                   for h in hidden)
    return [w for w in page.get_text('words') if not inside(w)]

def _segments(page):
    hs, vs = [], []
    for dr in page.get_drawings():
        for it in dr['items']:
            if it[0] != 'l':
                continue
            a, b = it[1], it[2]
            if abs(a.y - b.y) < 0.3 and abs(a.x - b.x) >= 3:
                hs.append((a.y, min(a.x, b.x), max(a.x, b.x)))
            elif abs(a.x - b.x) < 0.3 and abs(a.y - b.y) >= 3:
                vs.append((a.x, min(a.y, b.y), max(a.y, b.y)))
    return hs, vs


def _snap(c, lo, hi, segs, tol, reach, flag=False):
    """c = label centre across the line, lo..hi = label extent along it; nearest segment within tol.
    flag=True: returns (pos, snapped)."""
    best = None
    for pos, s0, s1 in segs:
        d = abs(pos - c)
        if d <= tol and s0 <= hi + reach and s1 >= lo - reach and (best is None or d < best[0]):
            best = (d, pos)
    pos = best[1] if best else c
    return (pos, best is not None) if flag else pos


def _lsq(pairs):
    """least squares val = a*pos + b"""
    n = len(pairs)
    mx = sum(p for p, _ in pairs) / n
    my = sum(v for _, v in pairs) / n
    sxx = sum((p - mx) ** 2 for p, _ in pairs)
    if sxx < 1e-6:
        return None
    a = sum((p - mx) * (v - my) for p, v in pairs) / sxx
    return a, my - a * mx


def _cands(pairs, tol=7.0):
    """grid fits val = a*pos + b from every pair of different labels; labels within tol pt of the
    line are inliers (a page may hold an inset with its own grid, or labels beside a tick).
    Returns [(score, a, b), ...] best first, one per inlier set."""
    out, seen = [], set()
    for i in range(len(pairs)):
        for j in range(i + 1, len(pairs)):
            (p1, v1), (p2, v2) = pairs[i], pairs[j]
            if v1 == v2 or abs(p1 - p2) < 10:
                continue
            a = (v2 - v1) / (p2 - p1)
            b = v1 - a * p1
            inl = tuple(k for k, (p, v) in enumerate(pairs) if abs((v - b) / a - p) <= tol)
            if inl in seen or len({pairs[k][1] for k in inl}) < 2:
                continue
            seen.add(inl)
            f = _lsq([pairs[k] for k in inl])
            if f:  # score = page span covered by the labels: the main diagram wins over an inset
                ps = [pairs[k][0] for k in inl]
                out.append((max(ps) - min(ps) + len(inl), f[0], f[1]))
    out.sort(key=lambda c: -c[0])
    return out[:12]


def _merge(pairs, gap=25):
    """same label printed on both sides of its tick (or repeated on one line): one point at the mean.
    pairs may carry a third item 'snapped to a tick': then a copy that found no tick is dropped
    (Jeppesen plates repeat some labels 10 pt off their tick)."""
    if pairs and len(pairs[0]) == 3:
        snapped = {v for _, v, s in pairs if s}
        pairs = [(p, v) for p, v, s in pairs if s or v not in snapped]
    out = []
    for p, v in sorted(pairs, key=lambda q: (q[1], q[0])):
        if out and out[-1][1] == v and p - out[-1][2] <= gap:
            g = out[-1]
            g[0].append(p)
            g[2] = p
        else:
            out.append([[p], v, p])
    return [(sum(g[0]) / len(g[0]), g[1]) for g in out]


def page_georef(page):
    W, H = page.rect.width, page.rect.height
    hs, vs = _segments(page)
    lat, lon = [], []
    for x0, y0, x1, y1, t, *_ in _words(page):
        m = LBL.match(t)
        if not m:
            continue
        deg, mn = int(m.group(1)), float(m.group(2))
        if mn >= 60:
            continue
        val = deg + mn / 60
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        if 0 <= deg <= 30 and len(m.group(1)) == 2:      # latitude label -> horizontal line
            pos, hit = _snap(cy, x0, x1, hs, 6, 14, True)
            lat.append((pos, val, hit))
        elif 90 <= deg <= 120:                            # longitude label -> vertical line
            pos, hit = _snap(cx, y0, y1, vs, 8, 14, True)
            lon.append((pos, val, hit))
    if not lat or not lon:
        return None
    lat, lon = _merge(lat), _merge(lon)
    latc = sorted(v for _, v in lat)[len(lat) // 2]
    cos = math.cos(math.radians(latc))
    cy, cx = _cands(lat), _cands(lon)
    best = None
    for ny, ay, by in cy:
        for nx, ax, bx in cx:
            if ay >= 0 or ax <= 0:        # north must be up, east to the right
                continue
            k = (1 / -ay) / (1 / ax / cos)  # conformal: 1' lat = 1' lon * cos(lat) on the page
            if 0.95 < k < 1.05 and (best is None or ny + nx > best[0]):
                best = (ny + nx, ay, by, ax, bx)
    if best:
        _, ay, by, ax, bx = best
    else:
        # only one label value on an axis: take its scale from the other axis
        if cy and not cx and len({v for _, v in lon}) == 1 and cy[0][1] < 0:
            ay, by = cy[0][1], cy[0][2]
            ax = -ay / cos
            bx = lon[0][1] - ax * lon[0][0]
        elif cx and not cy and len({v for _, v in lat}) == 1 and cx[0][1] > 0:
            ax, bx = cx[0][1], cx[0][2]
            ay = -ax * cos
            by = lat[0][1] - ay * lat[0][0]
        else:
            return None
    pts = []
    for u, v in ((0.1, 0.1), (0.9, 0.1), (0.1, 0.9), (0.9, 0.9)):
        x, y = u * W, v * H
        pts.append([round(u, 4), round(v, 4), round(ay * y + by, 6), round(ax * x + bx, 6)])
    return pts


def page_anchor(page):
    """NOT TO SCALE pages: one point whose lat/long is known from a single lat label and a single
    long label (crossing of the two grid lines). Returns [u, v, lat, lon] or None."""
    hs, vs = _segments(page)
    lat, lon = {}, {}
    for x0, y0, x1, y1, t, *_ in _words(page):
        m = LBL.match(t)
        if not m or float(m.group(2)) >= 60:
            continue
        deg, val = int(m.group(1)), int(m.group(1)) + float(m.group(2)) / 60
        if 0 <= deg <= 30 and len(m.group(1)) == 2:
            r = _snap((y0 + y1) / 2, x0, x1, hs, 6, 14, True)
            if val not in lat or (r[1] and not lat[val][1]):
                lat[val] = r
        elif 90 <= deg <= 120:
            r = _snap((x0 + x1) / 2, y0, y1, vs, 8, 14, True)
            if val not in lon or (r[1] and not lon[val][1]):
                lon[val] = r
    if not lat or not lon:
        return None
    la, (y, _) = sorted(lat.items())[0]
    lo, (x, _) = sorted(lon.items())[0]
    return [round(x / page.rect.width, 4), round(y / page.rect.height, 4), round(la, 6), round(lo, 6)]


def page_ruler(page):
    """Jeppesen plan views carry a NM ruler in the page margin (0, 5, 10, 15 ... evenly spaced, one column
    or one row). Returns points per NM, or None."""
    W, H = page.rect.width, page.rect.height
    nums = []
    for x0, y0, x1, y1, t, *_ in _words(page):
        if re.fullmatch(r'\d{1,3}', t) and int(t) % 5 == 0 and int(t) <= 200:
            nums.append(((x0 + x1) / 2, (y0 + y1) / 2, int(t), x1 - x0, y1 - y0))
    best = None
    for axis in (0, 1):   # 0: column (same x, values along y), 1: row (same y, values along x)
        groups = {}
        for n in nums:
            key = round(n[axis] / 3)
            groups.setdefault(key, []).append(n)
        merged = {}
        for k in sorted(groups):
            tgt = next((m for m in merged if abs(m - k) <= 1), None)
            merged.setdefault(tgt if tgt is not None else k, []).extend(groups[k])
        for g in merged.values():
            if len(g) < 3:
                continue
            pos = sorted(((n[1 - axis], n[2]) for n in g))
            # the ruler counts up from a 0 label; values on one side of 0 only (drop the mirrored side)
            zero = [p for p, v in pos if v == 0]
            if not zero:
                continue
            z = zero[0]
            for side in (-1, 1):
                pts = [(p, v) for p, v in pos if v == 0 or (p - z) * side > 0]
                if len(pts) < 3:
                    continue
                vs = [v for _, v in pts]
                if len(set(vs)) != len(vs):
                    continue
                n = len(pts)
                mx = sum(v for _, v in pts) / n
                my = sum(p for p, _ in pts) / n
                sxx = sum((v - mx) ** 2 for _, v in pts)
                a = sum((v - mx) * (p - my) for p, v in pts) / sxx
                res = max(abs(p - (my + a * (v - mx))) for p, v in pts)
                if abs(a) < 2 or res > 2.5:
                    continue
                if best is None or n > best[0]:
                    best = (n, abs(a))
    return best[1] if best else None


def page_ruler_georef(page):
    """NM ruler + one lat/long grid crossing (page_anchor) -> north-up georeference, or None.
    Returns [[u, v, lat, lon], ...] like page_georef."""
    a = page_anchor(page)
    k = page_ruler(page)
    if not a or not k:
        return None
    W, H = page.rect.width, page.rect.height
    x0, y0, la0, lo0 = a[0] * W, a[1] * H, a[2], a[3]
    kl = k * 60                                   # points per degree of latitude
    kx = kl * math.cos(math.radians(la0))         # points per degree of longitude
    pts = []
    for u, v in ((0.15, 0.2), (0.85, 0.2), (0.15, 0.85), (0.85, 0.85)):
        x, y = u * W, v * H
        pts.append([u, v, round(la0 - (y - y0) / kl, 6), round(lo0 + (x - x0) / kx, 6)])
    return pts
