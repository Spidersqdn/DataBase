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
from charts_index import page_geo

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
    for row in soup.select('tr'):
        cells = row.find_all('td', recursive=False)
        if len(cells) < 2:
            continue
        for a in cells[-1].select('a[href]'):
            ref = ' '.join(a.stripped_strings).replace('\xa0', ' ')
            if not re.search(r'AD\s*2\s*[-–]\s*' + icao + r'\s*[-–]', ref, re.I):
                continue
            pdf = urljoin(url, a['href'])
            if urlparse(pdf).hostname != 'aip.caat.or.th' or not urlparse(pdf).path.lower().endswith('.pdf'):
                raise ValueError(f'Unexpected chart link {icao}: {pdf}')
            title = ' '.join(cells[0].stripped_strings).split('TACLO;')[0].strip()
            result[pdf] = (icao, ref, title, pdf)
    return list(result.values())


def publish_chart(chart, root, cycle):
    icao, ref, title, url = chart
    identifier = re.sub(r'[^A-Za-z0-9-]+', '-', ref).strip('-')
    filename = f'{icao} AIP/{cycle}/{identifier}.pdf'
    path = root / filename
    path.parent.mkdir(exist_ok=True, parents=True)
    data = download(url)
    with pymupdf.open(stream=data, filetype='pdf') as doc:
        geo = []
        for page in doc:
            words = page.get_text()
            view_only = re.search(r'NOT\s+TO\s+SCALE|TABULAR DESCRIPTION', title + '\n' + words, re.I)
            geo.append(None if view_only else page_geo(page))
    path.write_bytes(data)
    return dict(f=filename, title=f'{icao} {title} ({ref})', aip=True, sourceUrl=url,
                bytes=len(data), pages=len(geo), geo=geo)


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
        entries = list(pool.map(lambda c: publish_chart(c, root, cycle), charts))
    if len({e['f'] for e in entries}) != len(entries):
        raise ValueError('Duplicate chart references')
    index_path = root / 'index.json'
    index = json.loads(index_path.read_text(encoding='utf-8'))
    index['charts'].extend(entries)
    index_path.write_text(json.dumps(index, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    for airport, group in zip(airports, groups):
        print(airport, len(group), 'chart PDFs')
    print('AIRAC', cycle, 'airports', len(airports), 'with charts', sum(bool(g) for g in groups),
          'PDFs', len(entries), 'pages', sum(e['pages'] for e in entries),
          'grid fits', sum(bool(g) for e in entries for g in e['geo']), flush=True)


if __name__ == '__main__':
    main(Path(sys.argv[1]))
