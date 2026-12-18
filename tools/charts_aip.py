"""Add the effective Thailand eAIP AD 2 chart catalogue to a staged Pages tree."""
import datetime as dt
import json
import os
import re
import sys
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urljoin, urlparse

import math
import pymupdf
from chart_georef import _cands, _merge
from chart_ocr import ocr_grid_labels
try:
    import pytesseract
    from PIL import Image
except ImportError:  # pragma: no cover
    pytesseract = None

SITE = 'https://aip.caat.or.th/'
REFERENCE = dt.date(2026, 11, 26)
DEG = r'[°º]'
PRIME = r"[′'’‘´ʹ]"
GRID = re.compile(rf'^(\d{{1,3}})\s*{DEG}\s*(\d{{1,2}}(?:\.\d+)?)\s*{PRIME}\s*([NE])?$', re.I)
SEC_NEXT = re.compile(r'^\d{1,2}(?:\.\d+)?[″"”]|^[″"”]')
TABULAR_RE = re.compile(r'TABULAR\s+DESCRIPTION|CODING\s+TABLE|WAYPOINT\s+LIST|PATH\s+TERMINATOR', re.I)


def download(url):
    import requests
    for attempt in range(4):
        try:
            response = requests.get(url, timeout=(20, 90))
            response.raise_for_status()
            return response.content
        except requests.RequestException:
            if attempt == 3:
                raise
            time.sleep(2 ** attempt)


def airport_charts(pair):
    from bs4 import BeautifulSoup
    icao, url = pair
    soup = BeautifulSoup(download(url), 'html.parser')
    result = {}
    for hidden in soup.select('del, .AmdtDeleted, .amdtDeleted, .SDParams, .sdParams'):
        hidden.decompose()
    for row in soup.select('tr'):
        cells = row.find_all('td', recursive=False)
        if len(cells) < 2:
            continue
        for a in cells[-1].select('a[href]'):
            ref = ' '.join(a.stripped_strings).replace('\xa0', ' ')
            if not re.search(r'AD\s*2\s*[-–]\s*' + icao + r'\s*[-–]', ref, re.I):
                continue
            pdf = urljoin(url, a['href'])
            if urlparse(pdf).hostname != 'aip.caat.or.th' or '/graphics/' not in urlparse(pdf).path:
                raise ValueError(f'Unexpected chart link {icao}: {pdf}')
            title = ' '.join(cells[0].stripped_strings).split('TACLO;')[0].strip()
            result[pdf] = (icao, ref, title, pdf)
    return list(result.values())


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
            if hemi == 'N' or (not hemi and 4 <= deg <= 22 and len(m.group(1)) <= 2):
                if 4 <= val <= 22:
                    raw_lat.append(((x0, y0, x1, y1), val))
                    used.update(range(i, i + n))
                    break
            elif hemi == 'E' or (not hemi and 95 <= deg <= 108):
                if 95 <= val <= 108:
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


def _fit_page(page, raw_lat, raw_lon):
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
            return None, [round(p_lon * scale, 1), round(p_lat * scale, 1), round(v_lat, 6), round(v_lon, 6)]
        return None, None
    lat_top = ay * (0.1 * height) + by
    lat_bot = ay * (0.9 * height) + by
    lon_l = ax * (0.1 * width) + bx
    lon_r = ax * (0.9 * width) + bx
    if not (2 <= lat_bot < lat_top <= 24 and 94 <= lon_l < lon_r <= 109):
        return None, None
    geo = [[round(u * width * scale, 1), round(v * height * scale, 1),
            round(ay * v * height + by, 6), round(ax * u * width + bx, 6)]
           for u, v in ((0.1, 0.1), (0.9, 0.1), (0.1, 0.9), (0.9, 0.9))]
    return geo, None


def aip_page_geo(page, title='', ocr=True):
    """Return (geo, nts) for a Thailand eAIP chart page in app-render px (long side 2600 px)."""
    words = page.get_text('words')
    text = page.get_text()
    if TABULAR_RE.search(title + '\n' + text):
        return None, None
    geo, nts = _fit_page(page, *_extract_grid_labels(words))
    if geo is None and nts is None and ocr and not TEXT_PAGE_RE.search(page.get_text()):
        o_lat, o_lon = ocr_grid_labels(page)      # scanned / outlined plates: read the picture
        if len(o_lat) >= 2 and len(o_lon) >= 2:
            geo, nts = _fit_page(page, o_lat, o_lon)
    if geo is None and TEXT_PAGE_RE.search(page.get_text()):
        return None, None      # coordinate tables parse as bogus single-point anchors
    return geo, nts


def aip_grid(page, title=''):
    return aip_page_geo(page, title)[0]


os.environ.setdefault('OMP_THREAD_LIMIT', '1')     # one Tesseract thread per worker process
TEXT_PAGE_RE = re.compile(r'WAYPOINT\s+IDENTIFIER|FIX\s*/\s*POINT|WAYPOINT\s+LIST|COMMUNICATION\s+FAILURE', re.I)


MANUAL = json.loads((Path(__file__).with_name('charts_aip_geo_manual.json')).read_text(encoding='utf-8'))


def manual_geo(ref, index, page):
    """Hand georeference (charts_aip_geo_manual.json) in app-render px, or None when the page size changed."""
    entry = MANUAL.get(ref, {}).get(str(index))
    if not entry:
        return None
    w, h = entry['size']
    if abs(page.rect.width - w) > 1 or abs(page.rect.height - h) > 1:
        return None
    scale = min(6, 2600 / max(page.rect.width, page.rect.height))
    return [[round(u * w * scale, 1), round(v * h * scale, 1), lat, lon] for u, v, lat, lon in entry['geo']]


PLAN_RE = re.compile(r'AERODROME|PARKING|DOCKING|GROUND\s+MOVEMENT|OBSTACLE', re.I)
SKIP_NTS_RE = re.compile(r'TERRAIN|BIRD', re.I)       # profile / area sheets: nothing sensible to pin
COWORK = Path(__file__).resolve().parent.parent / 'CoWork'


def _dms(text):
    m = re.fullmatch(r'([\d.]+)([NSEW])', text.strip())
    if not m:
        return None
    d = m.group(1)
    deg = (int(d[:2]) + int(d[2:4]) / 60 + float(d[4:]) / 3600) if m.group(2) in 'NS' else \
          (int(d[:3]) + int(d[3:5]) / 60 + float(d[5:]) / 3600)
    return deg


def aerodrome_position(icao):
    """(lat, lon) = runway midpoint from CoWork/RWY.txt (2 lines per runway), else the ARP from AP.txt."""
    try:
        rows = [[c.strip() for c in ln.split('|')] for ln in (COWORK / 'RWY.txt').read_text(encoding='utf-8').splitlines()
                if ln.strip() and not ln.startswith('#')]
        ends = [r for r in rows if r[0] == icao and len(r) >= 6]
        if len(ends) >= 2:
            a, b = ends[0], ends[1]
            return ((_dms(a[4]) + _dms(b[4])) / 2, (_dms(a[5]) + _dms(b[5])) / 2)
        for ln in (COWORK / 'AP.txt').read_text(encoding='utf-8').splitlines():
            c = [x.strip() for x in ln.split('|')]
            if c[0] == icao and len(c) >= 6:
                return (float(c[4]), float(c[5]))
    except (OSError, ValueError, TypeError, IndexError):
        pass
    return None


def nts_anchor(page, title, icao, ocr=True):
    """NOT TO SCALE pin [x, y, lat, lon] (app-render px) for a chart page that has a map but no printed grid.
    Aerodrome / parking / ground-movement plans are pinned on the runway midpoint (page centre); SID / STAR /
    approach / VFR sheets on the aerodrome label when one is printed, else the page centre.  Text and
    table pages (radio failure, coordinate tables) get None."""
    text = page.get_text()
    if SKIP_NTS_RE.search(title) or TABULAR_RE.search(title + '\n' + text) or TEXT_PAGE_RE.search(text):
        return None
    ll = aerodrome_position(icao)
    if ll is None:
        return None
    w, h = page.rect.width, page.rect.height
    scale = min(6, 2600 / max(w, h))
    x, y = w / 2, h / 2
    if not PLAN_RE.search(title):
        if ocr and pytesseract is not None and _looks_like_text(page):
            return None
        for word in page.get_text('words'):
            if word[4] == icao and word[1] > 0.12 * h:
                x, y = (word[0] + word[2]) / 2, (word[1] + word[3]) / 2
                break
    return [round(x * scale, 1), round(y * scale, 1), round(ll[0], 6), round(ll[1], 6)]


KW_OCR_RE = re.compile(r'COMMUNICATION|TRANSPONDER|ACKNOWLEDG|VECTORED|FIXES|FIX\b|COORDINATES|WAYPOINT', re.I)
COORD_OCR_RE = re.compile(r"\d{1,3}\s*[°º*o]\s*\d{1,2}\s*['’′`‘]\s*\d{1,2}")


def _looks_like_text(page):
    """OCR at 150 dpi: radio-failure text, coordinate tables and near-empty scans are not maps
    (a map sheet has 190+ words, mostly names; tables are 28 %+ numbers)."""
    pix = page.get_pixmap(dpi=150, colorspace=pymupdf.csGRAY, alpha=False)
    text = pytesseract.image_to_string(Image.frombytes('L', (pix.width, pix.height), pix.samples), config='--psm 6')
    words = text.split()
    numeric = sum(1 for w in words if re.search(r'\d', w) and not re.search(r'[A-Za-z]{3,}', w))
    return bool(KW_OCR_RE.search(text) or COORD_OCR_RE.search(text) or len(words) < 110
                or numeric / max(1, len(words)) >= 0.28)


def ca_render(page):
    pix = page.get_pixmap(dpi=100, colorspace=pymupdf.csGRAY, alpha=False)
    return Image.frombytes('L', (pix.width, pix.height), pix.samples)


def _page_job(job):
    data, index, label, icao = job
    with pymupdf.open(stream=data, filetype='pdf') as source:
        geo, nts = aip_page_geo(source[index], label)
        if geo is None and nts is None:
            nts = nts_anchor(source[index], label, icao)
        return geo, nts


def write_chart_bundle(bundle, path):
    """Subset embedded fonts only when the resulting chart is smaller and equivalent."""
    save_options = dict(garbage=4, deflate=True, deflate_images=True, deflate_fonts=True, use_objstms=1)
    original = bundle.tobytes(**save_options)
    final = original
    try:
        with pymupdf.open(stream=original, filetype='pdf') as working:
            working.subset_fonts()
            candidate = working.tobytes(**save_options)
        if len(candidate) < len(original):
            with pymupdf.open(stream=original, filetype='pdf') as reference, \
                    pymupdf.open(stream=candidate, filetype='pdf') as compressed:
                if charts_match(reference, compressed):
                    final = candidate
                else:
                    print(f'{path.name}: font subset changed chart output, keeping original', flush=True)
    except Exception as err:
        print(f'{path.name}: font subset skipped ({type(err).__name__}), keeping original', flush=True)

    print(f'{path.name} chart bytes: {len(original)} -> {len(final)}', flush=True)
    if os.environ.get('ANF_COMPACT_CHARTS') == '1':
        compact, candidate_bytes, outcome = trial_compact_chart(final, save_options, path.name)
        print(f'{path.name} compact chart: baseline={len(final)} candidate={candidate_bytes} '
              f'published={len(compact)} result={outcome}', flush=True)
        final = compact
    path.write_bytes(final)


def compact_chart_matches(reference, candidate):
    """Reject changes to chart text and concentrated differences in rendered details."""
    import numpy as np

    if len(reference) != len(candidate) or reference.get_toc() != candidate.get_toc():
        return False
    for original, revised in zip(reference, candidate):
        if original.rect != revised.rect or original.get_text('words') != revised.get_text('words'):
            return False
        # Avoid unbounded allocations for large-format pages.
        dpi = 200
        if original.rect.get_area() * (dpi / 72) ** 2 > 24_000_000:
            return False
        before = original.get_pixmap(dpi=dpi, colorspace=pymupdf.csRGB)
        after = revised.get_pixmap(dpi=dpi, colorspace=pymupdf.csRGB)
        if (before.width, before.height) != (after.width, after.height):
            return False
        if before.samples_mv == after.samples_mv:
            continue
        shape = (before.height, before.width, 3)
        a = np.frombuffer(before.samples_mv, dtype=np.uint8).reshape(shape)
        b = np.frombuffer(after.samples_mv, dtype=np.uint8).reshape(shape)
        for y in range(0, before.height, 64):
            # Evaluate small areas so a changed label cannot hide in the blank parts of a chart.
            delta = np.max(np.abs(a[y:y+64].astype(np.int16) - b[y:y+64]), axis=2)
            for x in range(0, before.width, 64):
                tile = delta[:, x:x+64]
                if np.mean(tile) > 3 or np.mean(tile > 24) > 0.03:
                    return False
    return True


def trial_compact_chart(original, save_options, name):
    try:
        with pymupdf.open(stream=original, filetype='pdf') as working:
            working.rewrite_images(dpi_threshold=260, dpi_target=220, quality=90, bitonal=False)
            candidate = working.tobytes(**save_options)
        if len(candidate) >= len(original):
            return original, len(candidate), 'no_saving'
        with (
            pymupdf.open(stream=original, filetype='pdf') as reference,
            pymupdf.open(stream=candidate, filetype='pdf') as revised,
        ):
            if compact_chart_matches(reference, revised):
                return candidate, len(candidate), 'accepted'
        return original, len(candidate), 'visual_fallback'
    except Exception as err:
        print(f'{name}: compact chart skipped ({type(err).__name__})', flush=True)
        return original, len(original), 'error_fallback'


def charts_match(reference, candidate):
    if len(reference) != len(candidate) or reference.get_toc() != candidate.get_toc():
        return False
    for original_page, optimized_page in zip(reference, candidate):
        if original_page.rect != optimized_page.rect or original_page.get_text() != optimized_page.get_text():
            return False
        original_pixels = original_page.get_pixmap(dpi=150)
        optimized_pixels = optimized_page.get_pixmap(dpi=150)
        if original_pixels.samples_mv != optimized_pixels.samples_mv:
            return False
    return True


def publish_airport(group, root, cycle, pool, fetch_pdf, procs=None):
    icao = group[0][0]
    filename = f'eAIP/{cycle}/{icao}.pdf'
    path = root / filename
    path.parent.mkdir(parents=True, exist_ok=True)
    labels, geo, nts, toc = [], [], [], []
    with pymupdf.open() as bundle:
        for start in range(0, len(group), 8):
            batch = group[start:start + 8]
            for chart, data in zip(batch, pool.map(fetch_pdf, [c[3] for c in batch])):
                _, ref, title, _ = chart
                label = f'{title} ({ref})'
                with pymupdf.open(stream=data, filetype='pdf') as source:
                    if not source.page_count:
                        raise ValueError(f'Empty chart: {ref}')
                    toc.append([1, label, bundle.page_count + 1])
                    labels.extend([label] * source.page_count)
                    if procs:      # OCR is slow: all pages of the chart in parallel
                        found = list(procs.map(_page_job, [(data, i, label, icao) for i in range(source.page_count)]))
                    else:
                        found = [_page_job((data, i, label, icao)) for i in range(source.page_count)]
                    found = [(mg, None) if (mg := manual_geo(ref, i, source[i])) else (g, n)
                             for i, (g, n) in enumerate(found)]
                    for pg_geo, pg_nts in found:
                        geo.append(pg_geo)
                        nts.append(pg_nts)
                    bundle.insert_pdf(source)
        bundle.set_toc(toc)
        bundle.set_metadata({'title': icao, 'subject': f'Thailand eAIP AIRAC {cycle}'})
        write_chart_bundle(bundle, path)
    entry = dict(f=filename, k=f'eAIP/{icao}.pdf', title=icao, aip=True,
                 bytes=path.stat().st_size, pages=len(labels), labels=labels, geo=geo)
    if any(nts):
        entry['nts'] = nts
    return entry


def download_chart(url):
    import requests
    candidates = [url] if urlparse(url).path.lower().endswith('.pdf') else [url, url + '.pdf']
    for candidate in candidates:
        try:
            data = download(candidate)
        except requests.HTTPError as exc:
            if exc.response.status_code == 404:
                continue
            raise
        if b'%PDF-' in data[:1024]:
            return data
    raise ValueError('Official chart PDF unavailable: ' + url)


def main(root):
    today = dt.datetime.now(dt.timezone.utc).date()
    cycle = REFERENCE + dt.timedelta(days=28 * ((today - REFERENCE).days // 28))
    base = f'{SITE}{cycle}-AIRAC/html/eAIP/'
    menu = download(base + 'VT-menu-en-GB.html').decode('utf-8')
    airports = sorted(set(re.findall(r'VT-AD-2\.(V[A-Z]{3})-en-GB\.html', menu)))
    if not airports:
        raise ValueError('No AD 2 entries found in the official menu')
    with ThreadPoolExecutor(max_workers=4) as pool:
        groups = list(pool.map(airport_charts, [(a, base + f'VT-AD-2.{a}-en-GB.html') for a in airports]))
        charts = [c for group in groups for c in group]
        if not charts:
            raise ValueError('No chart links found')
        with ProcessPoolExecutor(max_workers=os.cpu_count() or 2) as procs:
            entries = [publish_airport(group, root, cycle, pool, download_chart, procs)
                       for group in groups if group]
    geo_pages = sum(bool(g) for e in entries for g in e.get('geo') or [])
    if not geo_pages:
        raise ValueError('No chart overlay passed the printed grid checks')
    index_path = root / 'index.json'
    index = json.loads(index_path.read_text(encoding='utf-8'))
    index['charts'].extend(entries)
    index_path.write_text(json.dumps(index, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    for airport, group in zip(airports, groups):
        print(airport, len(group), 'chart PDFs')
    print('AIRAC', cycle, 'airports', len(airports), 'with charts', sum(bool(g) for g in groups),
          'source PDFs', len(charts), 'airport PDFs', len(entries),
          'pages', sum(e['pages'] for e in entries), 'grid fits', geo_pages, flush=True)


if __name__ == '__main__':
    main(Path(sys.argv[1]))
