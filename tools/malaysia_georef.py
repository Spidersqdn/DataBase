"""Georeference Malaysia CAAM eAIP AD 2 chart pages (text layer + OCR graticule).

Returns (geo, nts) in AirNavFlow app-render pixels (long side 2600 px), matching
tools/charts_aip.py and index.html chartPackMetadata().
"""
import math
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chart_georef import _cands, _merge
from chart_ocr import ocr_grid_labels

os.environ.setdefault('OMP_THREAD_LIMIT', '1')

DEG = r'[°º]'
PRIME = r"[′'’‘´ʹ]"
GRID = re.compile(rf'^(\d{{1,3}})\s*{DEG}\s*(\d{{1,2}}(?:\.\d+)?)\s*{PRIME}\s*([NE])?$', re.I)
SEC_NEXT = re.compile(r'^\d{1,2}(?:\.\d+)?[″"”]|^[″"”]')
SKIP_TITLE_RE = re.compile(
    r'TABULAR\s+DESCRIPTION|CODING\s+TABLE|WAYPOINT\s+LIST|PATH\s+TERMINATOR|'
    r'OBSTACLE|TERRAIN|BIRD|AIRCRAFT\s+PARKING|DOCKING',
    re.I,
)
TEXT_PAGE_RE = re.compile(
    r'WAYPOINT\s+IDENTIFIER|FIX\s*/\s*POINT|WAYPOINT\s+LIST|COMMUNICATION\s+FAILURE',
    re.I,
)

MY_LAT = (0, 9)
MY_LON = (98, 120)


def _extract_grid_labels(words):
    raw_lat, raw_lon, used = [], [], set()
    for i, w in enumerate(words):
        if i in used:
            continue
        t0 = w[4]
        if not (re.match(rf'^\d{{1,3}}{DEG}', t0) or
                (re.match(r'^\d{1,3}$', t0) and i + 1 < len(words) and re.fullmatch(DEG, words[i + 1][4]))):
            continue
        for n in range(4, 0, -1):
            if i + n > len(words):
                continue
            grp = words[i:i + n]
            x0 = min(g[0] for g in grp)
            y0 = min(g[1] for g in grp)
            x1 = max(g[2] for g in grp)
            y1 = max(g[3] for g in grp)
            if (x1 - x0) > 85 or (y1 - y0) > 50:
                continue
            m = GRID.fullmatch(''.join(g[4] for g in grp))
            if not m:
                continue
            if i + n < len(words):
                nw = words[i + n]
                if SEC_NEXT.match(nw[4]) and abs(nw[0] - x1) < 35 and abs((nw[1] + nw[3]) / 2 - (y0 + y1) / 2) < 20:
                    used.update(range(i, i + n + 1))
                    break
            deg, mn = int(m.group(1)), float(m.group(2))
            hemi = (m.group(3) or '').upper()
            if mn >= 60:
                continue
            val = deg + mn / 60.0
            if hemi == 'N' or (not hemi and MY_LAT[0] <= deg <= MY_LAT[1] and len(m.group(1)) <= 2):
                if MY_LAT[0] <= val <= MY_LAT[1]:
                    raw_lat.append(((x0, y0, x1, y1), val))
                    used.update(range(i, i + n))
                    break
            elif hemi == 'E' or (not hemi and MY_LON[0] <= deg <= MY_LON[1]):
                if MY_LON[0] <= val <= MY_LON[1]:
                    raw_lon.append(((x0, y0, x1, y1), val))
                    used.update(range(i, i + n))
                    break
    return raw_lat, raw_lon


def _border_segments(page, raw_lat, raw_lon):
    lat_boxes = [(r[0] - 25, r[1] - 4, r[2] + 25, r[3] + 4) for r, _ in raw_lat]
    lon_boxes = [(r[0] - 4, r[1] - 25, r[2] + 4, r[3] + 25) for r, _ in raw_lon]

    def overlaps(rect, boxes):
        rx0, ry0, rx1, ry1 = rect
        for bx0, by0, bx1, by1 in boxes:
            if rx1 >= bx0 and rx0 <= bx1 and ry1 >= by0 and ry0 <= by1:
                return True
        return False

    hs, vs = [], []
    for dr in page.get_cdrawings():
        rect = dr['rect']
        in_lat = overlaps(rect, lat_boxes)
        in_lon = overlaps(rect, lon_boxes)
        if not in_lat and not in_lon:
            continue
        for it in dr['items']:
            if it[0] != 'l':
                continue
            a, b = it[1], it[2]
            if in_lat and abs(a[1] - b[1]) < 0.3 and abs(a[0] - b[0]) >= 3:
                hs.append((a[1], min(a[0], b[0]), max(a[0], b[0])))
            elif in_lon and abs(a[0] - b[0]) < 0.3 and abs(a[1] - b[1]) >= 3:
                vs.append((a[0], min(a[1], b[1]), max(a[1], b[1])))
    return hs, vs


def _snap_tick(c, lo, hi, segs, tol=3.0, reach=25.0):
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


def _fit_page(page, raw_lat, raw_lon, arp=None):
    if not raw_lat or not raw_lon:
        return None, None
    width, height = page.rect.width, page.rect.height
    hs, vs = _border_segments(page, raw_lat, raw_lon)
    lat_pts = _merge([(_snap_tick((r[1] + r[3]) / 2, r[0], r[2], hs), v) for r, v in raw_lat])
    lon_pts = _merge([(_snap_tick((r[0] + r[2]) / 2, r[1], r[3], vs), v) for r, v in raw_lon])
    latc = sorted(v for _, v in lat_pts)[len(lat_pts) // 2]
    cos = math.cos(math.radians(latc))
    cy = _cands(lat_pts, tol=3.0)
    cx = _cands(lon_pts, tol=3.0)
    best = None
    for ny, ay, by in cy:
        for nx, ax, bx in cx:
            if ay >= 0 or ax <= 0:
                continue
            k = (-ay) / (ax * cos)
            if 0.85 < k < 1.18 and (best is None or ny + nx > best[0]):
                best = (ny + nx, ay, by, ax, bx)
    scale = min(6, 2600 / max(width, height))
    if best:
        _, ay, by, ax, bx = best
    elif cy and not cx and len({round(v, 4) for _, v in lon_pts}) == 1 and cy[0][1] < 0:
        ay, by = cy[0][1], cy[0][2]
        ax = -ay / cos
        bx = lon_pts[0][1] - ax * lon_pts[0][0]
    elif cx and not cy and len({round(v, 4) for _, v in lat_pts}) == 1 and cx[0][1] > 0:
        ax, bx = cx[0][1], cx[0][2]
        ay = -ax * cos
        by = lat_pts[0][1] - ay * lat_pts[0][0]
    else:
        if len(lat_pts) == 1 and len(lon_pts) == 1:
            p_lat, v_lat = lat_pts[0]
            p_lon, v_lon = lon_pts[0]
            if arp and (abs(v_lat - arp[0]) > 3.0 or abs(v_lon - arp[1]) > 3.0):
                return None, None
            return None, [round(p_lon * scale, 1), round(p_lat * scale, 1), round(v_lat, 6), round(v_lon, 6)]
        return None, None
    lat_top = ay * (0.1 * height) + by
    lat_bot = ay * (0.9 * height) + by
    lon_l = ax * (0.1 * width) + bx
    lon_r = ax * (0.9 * width) + bx
    if not (-2 <= lat_bot < lat_top <= 11 and 95 <= lon_l < lon_r <= 122):
        return None, None
    if arp:
        mid_lat = (lat_top + lat_bot) / 2
        mid_lon = (lon_l + lon_r) / 2
        if abs(mid_lat - arp[0]) > 3.0 or abs(mid_lon - arp[1]) > 3.0:
            return None, None
    geo = [
        [round(u * width * scale, 1), round(v * height * scale, 1),
         round(ay * v * height + by, 6), round(ax * u * width + bx, 6)]
        for u, v in ((0.1, 0.1), (0.9, 0.1), (0.1, 0.9), (0.9, 0.9))
    ]
    return geo, None


def my_page_geo(page, title='', arp=None, ocr=True):
    """Return (geo, nts) for a Malaysia CAAM AD 2 chart page in app-render px."""
    text = page.get_text()
    if SKIP_TITLE_RE.search(title + '\n' + text):
        return None, None
    words = page.get_text('words')
    geo, nts = _fit_page(page, *_extract_grid_labels(words), arp=arp)
    if geo is None and nts is None and ocr and not TEXT_PAGE_RE.search(text):
        o_lat, o_lon = ocr_grid_labels(page, lat_range=MY_LAT, lon_range=MY_LON)
        if len(o_lat) >= 2 and len(o_lon) >= 2:
            geo, nts = _fit_page(page, o_lat, o_lon, arp=arp)
    if geo is None and TEXT_PAGE_RE.search(text):
        return None, None
    return geo, nts


def _georef_one_file(args):
    import pymupdf
    ref, icao, category, title, pdf_path, arp = args
    try:
        with pymupdf.open(pdf_path) as doc:
            geo_list, nts_list = [], []
            for pg in doc:
                g, n = my_page_geo(pg, title=title, arp=arp)
                geo_list.append(g)
                nts_list.append(n)
            return ref, {
                'icao': icao,
                'category': category,
                'title': title,
                'pages': len(doc),
                'geo': geo_list,
                'nts': nts_list,
            }, None
    except Exception as exc:
        return ref, None, str(exc)


def run_batch(work_dir, source_review=None, out_path=None, workers=4, retry_missed=False):
    import concurrent.futures
    import json
    from urllib.parse import urlparse

    work = Path(work_dir)
    cat = json.loads((work / 'chart.catalogue.json').read_text(encoding='utf-8'))
    arps = {}
    if source_review and Path(source_review).is_file():
        sr = json.loads(Path(source_review).read_text(encoding='utf-8'))
        arps = {a['icao']: (a['latitude'], a['longitude']) for a in sr.get('airports', [])}

    target = Path(out_path) if out_path else (work / 'charts-georef.review.json')
    results = {}
    if target.is_file():
        try:
            prev = json.loads(target.read_text(encoding='utf-8'))
            results = dict(prev.get('charts', {}))
        except Exception:
            results = {}

    tasks = []
    raw_dir = work / 'source-pdf'
    for c in cat.get('charts', []):
        if not c.get('icao'):
            continue
        ref = c['reference']
        if ref in results:
            if not retry_missed:
                continue
            prev_geo = results[ref].get('geo', [])
            if any(x is not None for x in prev_geo):
                continue
            if c.get('category') not in ('APPROACH', 'SID', 'STAR', 'OTHER'):
                continue
            if re.search(r'-\d+$', ref) and int(ref.split('-')[-1]) % 2 == 0:
                continue
        fname = Path(urlparse(c['url']).path).name
        pdf_path = raw_dir / fname
        if pdf_path.is_file():
            tasks.append((ref, c['icao'], c['category'], c['title'], str(pdf_path), arps.get(c['icao'])))

    def save_progress(errs):
        by_cat, by_icao = {}, {}
        for r in results.values():
            g_ok = sum(x is not None for x in r['geo'])
            n_ok = sum(x is not None for x in r['nts'])
            for bucket, key in ((by_cat, r['category']), (by_icao, r['icao'])):
                s = bucket.setdefault(key, {'charts': 0, 'pages': 0, 'geo': 0, 'nts': 0})
                s['charts'] += 1
                s['pages'] += r['pages']
                s['geo'] += g_ok
                s['nts'] += n_ok
        summary = {
            'code': 'MY',
            'name': 'ANF-Malaysia',
            'effectiveDate': cat.get('effectiveDate'),
            'status': 'review-only',
            'releaseReady': False,
            'chartsProcessed': len(results),
            'pagesTotal': sum(r['pages'] for r in results.values()),
            'geoPages': sum(sum(x is not None for x in r['geo']) for r in results.values()),
            'ntsPages': sum(sum(x is not None for x in r['nts']) for r in results.values()),
            'errors': errs,
            'byCategory': dict(sorted(by_cat.items())),
            'byAirport': dict(sorted(by_icao.items())),
        }
        payload = {'summary': summary, 'charts': dict(sorted(results.items()))}
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix('.tmp')
        tmp.write_text(json.dumps(payload, ensure_ascii=False, separators=(',', ':')) + '\n', encoding='utf-8')
        tmp.replace(target)
        return payload

    errors = []
    if tasks:
        with concurrent.futures.ProcessPoolExecutor(max_workers=workers) as pool:
            for i, (ref, entry, err) in enumerate(pool.map(_georef_one_file, tasks, chunksize=4), 1):
                if err:
                    errors.append({'reference': ref, 'error': err})
                elif entry:
                    results[ref] = entry
                if i % 50 == 0 or i == len(tasks):
                    payload = save_progress(errors)
                    s = payload['summary']
                    print(f'Georef {i}/{len(tasks)} tasks (total={len(results)}) | pages={s["pagesTotal"]} geo={s["geoPages"]} nts={s["ntsPages"]} errors={len(errors)}', flush=True)
    payload = save_progress(errors)
    print(json.dumps(payload['summary']['byCategory'], indent=2), flush=True)
    return payload


if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser(description='Batch georeference Malaysia CAAM AD 2 charts')
    ap.add_argument('work_dir', type=Path)
    ap.add_argument('--source-review', type=Path)
    ap.add_argument('--out', type=Path)
    ap.add_argument('--workers', type=int, default=4)
    ap.add_argument('--retry-missed', action='store_true')
    a = ap.parse_args()
    run_batch(a.work_dir, source_review=a.source_review, out_path=a.out, workers=a.workers, retry_missed=a.retry_missed)

