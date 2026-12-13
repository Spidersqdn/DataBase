"""Fine position check for georeferenced chart pages: the drawn runway rectangle must sit on the runway
thresholds from CoWork/RWY.txt (surveyed WGS-84, AIP AD 2.12). The grid labels give scale and north;
a small offset left by label/tick placement is removed by moving the georeference onto the runway.
Only a shift is applied, and only when the drawn runway matches the real one in direction (±3°)
and length (0.85-1.2x), so magnified runway symbols on SID/STAR pages are left alone."""
import math
import os

_RWY = None


def _dms(s, dd):
    s = s.strip()[:-1]
    return int(s[:dd]) + int(s[dd:dd + 2]) / 60 + float(s[dd + 2:]) / 3600


def runways(icao):
    """[(lat1, lon1, lat2, lon2), ...] for the airport (thresholds of both ends)."""
    global _RWY
    if _RWY is None:
        _RWY = {}
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'CoWork', 'RWY.txt')
        ends = {}
        try:
            with open(path, encoding='utf-8') as fh:
                for line in fh:
                    if line.startswith('#') or '|' not in line:
                        continue
                    c = [x.strip() for x in line.split('|')]
                    if len(c) >= 6 and c[4] and c[5]:
                        ends.setdefault(c[0], []).append((_dms(c[4], 2), _dms(c[5], 3)))
        except OSError:
            pass
        for k, e in ends.items():
            _RWY[k] = [(e[i][0], e[i][1], e[i + 1][0], e[i + 1][1]) for i in range(0, len(e) - 1, 2)]
    return _RWY.get((icao or '').upper(), [])


def _rects(page):
    out = []
    for dr in page.get_drawings():
        its = dr['items']
        pts = None
        if len(its) == 1 and its[0][0] == 're':
            r = its[0][1]
            pts = [(r.x0, r.y0), (r.x1, r.y0), (r.x1, r.y1), (r.x0, r.y1)]
        elif len(its) == 1 and its[0][0] == 'qu':
            q = its[0][1]
            pts = [(q.ul.x, q.ul.y), (q.ur.x, q.ur.y), (q.lr.x, q.lr.y), (q.ll.x, q.ll.y)]
        elif 3 <= len(its) <= 5 and all(i[0] == 'l' for i in its):
            pts = [(i[1].x, i[1].y) for i in its][:4]
        if not pts or len(pts) < 4:
            continue
        s = [math.hypot(pts[(k + 1) % 4][0] - pts[k][0], pts[(k + 1) % 4][1] - pts[k][1]) for k in range(4)]
        L, Wd = max(s), min(s)
        if Wd < 0.3 or L / Wd < 4:
            continue
        k = s.index(L)
        a, b = pts[k], pts[(k + 1) % 4]
        ang = math.degrees(math.atan2(b[0] - a[0], -(b[1] - a[1]))) % 180
        out.append((sum(p[0] for p in pts) / 4, sum(p[1] for p in pts) / 4, ang, L))
    return out


def _affine(geo):
    """lat/lon -> page pt (x, y) from [[u, v, lat, lon], ...] (least squares)."""
    n = len(geo)
    A = [[g[3], g[2], 1.0] for g in geo]
    def solve(col):
        # normal equations 3x3
        M = [[sum(A[i][r] * A[i][c] for i in range(n)) for c in range(3)] for r in range(3)]
        b = [sum(A[i][r] * col[i] for i in range(n)) for r in range(3)]
        def det(m):
            return (m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1]) - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0])
                    + m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0]))
        D = det(M)
        if abs(D) < 1e-12:
            return None
        out = []
        for k in range(3):
            Mk = [row[:] for row in M]
            for r in range(3):
                Mk[r][k] = b[r]
            out.append(det(Mk) / D)
        return out
    return solve([g[0] for g in geo]), solve([g[1] for g in geo])


def refine(page, geo, icao):
    """geo = [[u, v, lat, lon], ...] (page fractions). Returns (geo, shift in metres or None)."""
    rws = runways(icao)
    if not geo or not rws:
        return geo, None
    W, H = page.rect.width, page.rect.height
    pg = [[u * W, v * H, la, lo] for u, v, la, lo in geo]
    fx, fy = _affine(pg)
    if not fx or not fy:
        return geo, None
    P = lambda la, lo: (fx[0] * lo + fx[1] * la + fx[2], fy[0] * lo + fy[1] * la + fy[2])
    la0, lo0 = geo[0][2], geo[0][3]
    p1, p2 = P(la0, lo0), P(la0 + 0.01, lo0)
    mpp = 1105.7 / max(math.hypot(p2[0] - p1[0], p2[1] - p1[1]), 1e-9)   # metres per point
    rects = _rects(page)
    shifts = []
    for la1, lo1, la2, lo2 in rws:
        a, b = P(la1, lo1), P(la2, lo2)
        m = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        L = math.hypot(b[0] - a[0], b[1] - a[1])
        if L < 8 or not (0 <= m[0] <= W and 0 <= m[1] <= H):
            continue
        ang = math.degrees(math.atan2(b[0] - a[0], -(b[1] - a[1]))) % 180
        best = None
        for cx, cy, ra, rl in rects:
            if min(abs(ra - ang), 180 - abs(ra - ang)) > 3 or not 0.85 <= rl / L <= 1.2:
                continue
            d = math.hypot(cx - m[0], cy - m[1])
            if d * mpp < 2500 and d < 0.6 * L + 15 and (best is None or d < best[0]):
                best = (d, cx - m[0], cy - m[1])
        if best:
            shifts.append(best[1:])
    if not shifts:
        return geo, None
    dx = sum(s[0] for s in shifts) / len(shifts)
    dy = sum(s[1] for s in shifts) / len(shifts)
    if len(shifts) > 1 and max(math.hypot(s[0] - dx, s[1] - dy) for s in shifts) * mpp > 150:
        return geo, None     # runways disagree: leave the grid fit as it is
    out = [[round(u + dx / W, 5), round(v + dy / H, 5), la, lo] for u, v, la, lo in geo]
    return out, round(math.hypot(dx, dy) * mpp)
