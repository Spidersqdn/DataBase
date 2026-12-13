"""Add the effective Thailand eAIP AD 2 chart catalogue to a staged Pages tree."""
import datetime as dt
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urljoin, urlparse

import pymupdf
import requests
from bs4 import BeautifulSoup
from chart_georef import _lsq, _segments

SITE = 'https://aip.caat.or.th/'
REFERENCE = dt.date(2026, 11, 26)


def download(url):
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


GRID = re.compile(r"^(\d{1,3})[°º](\d{1,2}(?:\.\d+)?)[′']([NE])$", re.I)


def grid_axis(samples, span, cross_span, increasing):
    points = []
    for value, ticks in samples.items():
        positions = [t[0] for t in ticks]
        if max(positions) - min(positions) <= 3:
            points.append((sum(positions) / len(positions), value))
    if len(points) < 3 or max(p for p, _ in points) - min(p for p, _ in points) < .22 * span:
        return None
    fit = _lsq(points)
    if not fit or (fit[0] if increasing else -fit[0]) <= 0:
        return None
    if max(abs((v - fit[1]) / fit[0] - p) for p, v in points) > 2:
        return None
    return fit


def aip_grid(page):
    import math
    if page.rotation:
        return None
    words = page.get_text('words')
    horizontal, vertical = _segments(page)
    width, height = page.rect.width, page.rect.height
    axes = {'N': {}, 'E': {}}
    for i, word in enumerate(words):
        if not re.match(r'^\d{1,3}[°º]', word[4]):
            continue
        for n in range(1, 5):
            group = words[i:i+n]
            m = GRID.fullmatch(''.join(w[4] for w in group))
            if not m:
                continue
            deg, minute, hemi = m.groups()
            value = int(deg) + float(minute) / 60
            if float(minute) >= 60 or not ((3 <= value <= 23) if hemi == 'N' else (95 <= value <= 108)):
                break
            rect = pymupdf.Rect(group[0][:4])
            for w in group[1:]:
                rect |= pymupdf.Rect(w[:4])
            if max(rect.width, rect.height) > 65:
                break
            x, y = (rect.x0+rect.x1)/2, (rect.y0+rect.y1)/2
            if hemi == 'N':
                segments, lo, hi, cross, side = horizontal, rect.y0, rect.y1, x, width
            else:
                segments, lo, hi, cross, side = vertical, rect.x0, rect.x1, y, height
            candidates = {round(pos, 1) for pos, a, b in segments if b-a > .25 * side
                          and a-12 <= cross <= b+12 and lo-5 <= pos <= hi+5}
            if candidates and max(candidates)-min(candidates) < 1:
                axes[hemi].setdefault(value, []).append((sum(candidates)/len(candidates),cross))
            break
    width, height = page.rect.width, page.rect.height
    lat = grid_axis(axes['N'], height, width, False)
    lon = grid_axis(axes['E'], width, height, True)
    if not lat or not lon:
        return None
    ratio = -lon[0] * math.cos(math.radians(lat[0]*height/2 + lat[1])) / lat[0]
    if not .95 < ratio < 1.05:
        return None
    scale = min(6, 2600 / max(width, height))
    return [[round(x*scale,1), round(y*scale,1), round(lat[0]*y+lat[1],6), round(lon[0]*x+lon[1],6)]
            for x,y in [(width*.1,height*.1),(width*.9,height*.1),(width*.1,height*.9),(width*.9,height*.9)]]


def publish_airport(group, root, cycle, pool, fetch_pdf):
    icao = group[0][0]
    filename = f'eAIP/{cycle}/{icao}.pdf'
    path = root / filename
    path.parent.mkdir(parents=True, exist_ok=True)
    labels, toc = [], []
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
                    bundle.insert_pdf(source)
        bundle.set_toc(toc)
        bundle.set_metadata({'title': icao, 'subject': f'Thailand eAIP AIRAC {cycle}'})
        bundle.save(path, garbage=2, deflate=True)
    return dict(f=filename, title=icao, aip=True, bytes=path.stat().st_size,
                pages=len(labels), labels=labels)


def download_chart(url):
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
        entries = [publish_airport(group, root, cycle, pool, download_chart)
                   for group in groups if group]
    index_path = root / 'index.json'
    index = json.loads(index_path.read_text(encoding='utf-8'))
    index['charts'].extend(entries)
    index_path.write_text(json.dumps(index, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    for airport, group in zip(airports, groups):
        print(airport, len(group), 'chart PDFs')
    print('AIRAC', cycle, 'airports', len(airports), 'with charts', sum(bool(g) for g in groups),
          'source PDFs', len(charts), 'airport PDFs', len(entries),
          'pages', sum(e['pages'] for e in entries), flush=True)


if __name__ == '__main__':
    main(Path(sys.argv[1]))
