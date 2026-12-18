"""Grid labels of eAIP chart pages that have no usable text layer (scanned / outlined plates).

The Thailand AD 2 plates print the lat/long graticule only as picture or outlined text, so
charts_aip._extract_grid_labels finds nothing.  Here the page is rendered and read with Tesseract:
degree tokens ("15°", "100°") that line up along the page edge give the label rows/columns, the
minutes ("00'", "30'E") are read from a small crop beside each one, and values that do not lie on one
straight line (position -> degrees) are dropped.  Output has the same shape as _extract_grid_labels:
[((x0, y0, x1, y1), value_deg)] in PDF points, so the existing tick snapping / fit code can use it.
Needs the tesseract binary and pytesseract; returns ([], []) when they are missing."""
import re

try:
    import pytesseract
    from PIL import Image
except ImportError:  # pragma: no cover
    pytesseract = None

DPI = 300
S = DPI / 72.0
FULL_TOKEN = re.compile(r"^[^\d]{0,2}(\d{1,3})\s*[°º*]\s*(\d{2})\s*['’´′‘\"°]?\s*[NEne]?\W{0,2}$")
DEG_TOKEN = re.compile(r"^[^\d]{0,2}(\d{1,3})\s*[°º*]\W{0,2}$")


def _render(page):
    pix = page.get_pixmap(dpi=DPI, colorspace=None)
    mode = 'RGB' if pix.n >= 3 else 'L'
    return Image.frombytes(mode, (pix.width, pix.height), pix.samples).convert('L')


def _crop_text(img, box, psm, scale=2):
    x0, y0, x1, y1 = (int(v * S) for v in box)
    x0, y0 = max(0, x0), max(0, y0)
    c = img.crop((x0, y0, min(img.width, x1), min(img.height, y1)))
    if c.width < 4 or c.height < 4:
        return ''
    c = c.resize((c.width * scale, c.height * scale))
    return pytesseract.image_to_string(c, config=f'--psm {psm}')


def _digits(t):
    """Tesseract reads the 0 of "00'" as O/o/Q/D and 1 as l/I: fix them inside a minutes group."""
    return re.sub(r"(?<![A-Za-z])([0-5OoQDlI|])([0-9OoQDlI|])(?=\s*['’´′‘°]?\s*[NEne]?\b)",
                  lambda m: m.group(0).translate(str.maketrans('OoQDlI|', '0000111')), t)


def _fit(pairs):
    """least squares val = a*pos + b; returns (a, b)."""
    n = len(pairs)
    sp = sum(p for p, _ in pairs)
    sv = sum(v for _, v in pairs)
    spp = sum(p * p for p, _ in pairs)
    spv = sum(p * v for p, v in pairs)
    d = n * spp - sp * sp
    if abs(d) < 1e-9:
        return None
    a = (n * spv - sp * sv) / d
    return a, (sv - a * sp) / n


def _line_filter(items, tol_deg=0.02):
    """items = [(pos, val, payload)]; keep the largest set lying on one line val = a*pos+b."""
    best = []
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            dp = items[j][0] - items[i][0]
            if abs(dp) < 20 or items[j][1] == items[i][1]:
                continue
            a = (items[j][1] - items[i][1]) / dp
            b = items[i][1] - a * items[i][0]
            ok = [t for t in items if abs(a * t[0] + b - t[1]) <= tol_deg]
            if len(ok) > len(best):
                best = ok
    return best


def _words(img):
    d = pytesseract.image_to_data(img, config='--psm 11', output_type=pytesseract.Output.DICT)
    out = []
    for i, t in enumerate(d['text']):
        t = t.strip()
        if t and float(d['conf'][i]) >= 30:
            x0, y0 = d['left'][i] / S, d['top'][i] / S
            out.append((x0, y0, x0 + d['width'][i] / S, y0 + d['height'][i] / S, t))
    return out


def _group(tokens, key, tol=5.0):
    """cluster tokens whose key(token) agree within tol; returns clusters with >= 2 members."""
    clusters = []
    for t in sorted(tokens, key=key):
        if clusters and abs(key(t) - key(clusters[-1][-1])) <= tol:
            clusters[-1].append(t)
        else:
            clusters.append([t])
    return [c for c in clusters if len(c) >= 2]


def ocr_grid_labels(page, lat_range=(4, 22), lon_range=(95, 108)):
    """Return (raw_lat, raw_lon) like charts_aip._extract_grid_labels, found by OCR."""
    if pytesseract is None:
        return [], []
    width, height = page.rect.width, page.rect.height
    img = _render(page)
    words = _words(img)
    degs, full = [], {}
    for w in words:
        tok = _digits(w[4])
        m = FULL_TOKEN.match(tok)
        if m and int(m.group(2)) < 60:           # "098°30'E" in one piece
            full[id(w)] = int(m.group(2))
            degs.append((w, int(m.group(1))))
            continue
        m = DEG_TOKEN.match(w[4])
        if m:
            degs.append((w, int(m.group(1))))
    # latitude: stacked in a column near the left/right edge
    lat_lo, lat_hi = lat_range
    lon_lo, lon_hi = lon_range
    lat_tok = [(w, d) for w, d in degs if lat_lo <= d <= lat_hi]
    lon_tok = [(w, d) for w, d in degs if lon_lo <= d <= lon_hi]
    raw_lat, raw_lon = [], []
    for col in _group(lat_tok, key=lambda t: (t[0][0] + t[0][2]) / 2, tol=6.0):
        items = []
        for w, d in col:
            if id(w) in full:
                items.append((w, d, full[id(w)]))
                continue
            # label stack: "15°" / "00'" / "N" below the degree token
            txt = _crop_text(img, (w[0] - 3, w[1] - 2, w[2] + 40, w[3] + 34), 6)
            lines = [_digits(ln) for ln in txt.split('\n') if ln.strip()]
            mm = re.search(r"\b(\d{2})\b", lines[1]) if len(lines) > 1 else None
            minutes = int(mm.group(1)) if mm and int(mm.group(1)) < 60 else None
            items.append((w, d, minutes))
        cx = col[0][0][0]
        raw_lat += _resolve(items, True, cx < 0.2 * width or cx > 0.8 * width, img, width, height)
    for row in _group(lon_tok, key=lambda t: (t[0][1] + t[0][3]) / 2, tol=5.0):
        items = []
        for w, d in row:
            if id(w) in full:
                items.append((w, d, full[id(w)]))
                continue
            txt = _digits(_crop_text(img, (w[0] - 2, w[1] - 3, w[2] + 55, w[3] + 3), 7))
            if not re.search(r"\d{2}", txt):
                txt = _digits(_crop_text(img, (w[0] - 6, w[1] - 6, w[2] + 60, w[3] + 6), 6, 3))
            mm = re.search(r"[°º*]\s*(\d{2})", txt) or re.search(r"\d{1,3}\s+(\d{2})\b", txt)
            minutes = int(mm.group(1)) if mm and int(mm.group(1)) < 60 else None
            items.append((w, d, minutes))
        cy = row[0][0][1]
        raw_lon += _resolve(items, False, cy < 0.2 * height or cy > 0.8 * height, img, width, height)
    if len(raw_lat) < 2:        # small stacked labels ("08°" / "20'" / "N"): read each edge strip line by line
        raw_lat = []
        for items in _strip_lat_items(img, width, lat_range=lat_range):
            raw_lat += _resolve(items, True, True, img, width, height)
    if len(raw_lon) < 2:        # small horizontal lon labels in top/bottom map borders
        raw_lon = []
        for items in _strip_lon_items(img, width, height, lon_range=lon_range):
            raw_lon += _resolve(items, False, True, img, width, height)
    return raw_lat, raw_lon


def _strip_lon_items(img, width, height, lon_range=(95, 108)):
    """Longitude label rows in top / lower-map bands, zoomed 2x for small outlined text."""
    lon_lo, lon_hi = lon_range
    res = []
    for y0, y1 in ((0.08 * height, 0.28 * height), (0.48 * height, 0.90 * height)):
        crop = img.crop((0, int(y0 * S), img.width, int(y1 * S)))
        crop = crop.resize((crop.width * 2, crop.height * 2))
        d = pytesseract.image_to_data(crop, config='--psm 6', output_type=pytesseract.Output.DICT)
        lines = {}
        for i, t in enumerate(d['text']):
            if t.strip() and float(d['conf'][i]) >= 10:
                lines.setdefault((d['block_num'][i], d['par_num'][i], d['line_num'][i]), []).append(i)
        for idx in lines.values():
            idx.sort(key=lambda i: d['left'][i])
            items = []
            k = 0
            while k < len(idx):
                i = idx[k]
                tok = _digits(d['text'][i].strip())
                x0 = d['left'][i] / (2 * S)
                x1 = (d['left'][i] + d['width'][i]) / (2 * S)
                yt = y0 + d['top'][i] / (2 * S)
                yb = y0 + (d['top'][i] + d['height'][i]) / (2 * S)
                m = FULL_TOKEN.match(tok)
                if m and lon_lo <= int(m.group(1)) <= lon_hi and int(m.group(2)) < 60:
                    items.append(((x0, yt, x1, yb), int(m.group(1)), int(m.group(2))))
                    k += 1
                    continue
                md = DEG_TOKEN.match(tok)
                if md and lon_lo <= int(md.group(1)) <= lon_hi and k + 1 < len(idx):
                    nxt = _digits(d['text'][idx[k + 1]].strip())
                    mm = re.match(r"^\D{0,2}(\d{2})\s*['’´′‘\"°)]?\s*[Ee]?\W*$", nxt)
                    if mm and int(mm.group(1)) < 60:
                        nx1 = (d['left'][idx[k + 1]] + d['width'][idx[k + 1]]) / (2 * S)
                        if nx1 - x0 <= 70:
                            items.append(((x0, yt, x1, yb), int(md.group(1)), int(mm.group(1))))
                            k += 2
                            continue
                k += 1
            if len(items) >= 2:
                res.append(items)
    return res


def _strip_lat_items(img, width, lat_range=(4, 22)):
    """Latitude label stacks in the left / right page margin, found from the closing "N" line:
    the two lines above it are degrees and minutes; the minutes line sits on the tick."""
    lat_lo, lat_hi = lat_range
    res = []
    for x0, x1 in ((0.0, 0.16 * width), (0.84 * width, width)):
        crop = img.crop((int(x0 * S), 0, int(x1 * S), img.height))
        crop = crop.resize((crop.width * 2, crop.height * 2))
        d = pytesseract.image_to_data(crop, config='--psm 6', output_type=pytesseract.Output.DICT)
        lines = {}
        for i, t in enumerate(d['text']):
            if t.strip() and float(d['conf'][i]) >= 10:
                lines.setdefault((d['block_num'][i], d['par_num'][i], d['line_num'][i]), []).append(i)
        rows = []
        for idx in lines.values():
            txt = ' '.join(d['text'][i].strip() for i in idx)
            top = min(d['top'][i] for i in idx)
            bot = max(d['top'][i] + d['height'][i] for i in idx)
            rows.append(((top + bot) / 2 / (2 * S), _digits(txt)))
        rows.sort()
        items = []
        used = set()
        for k in range(1, len(rows)):
            dm = re.fullmatch(r"\D{0,2}(\d{1,2})\s*[°º*]\W*", rows[k - 1][1])
            mm = re.match(r"^\D{0,2}(\d{2})\s*['’´′‘\"°]", rows[k][1])
            if dm and mm and lat_lo <= int(dm.group(1)) <= lat_hi and int(mm.group(1)) < 60:
                if abs(rows[k][0] - rows[k - 1][0]) <= 22:
                    y = rows[k][0]
                    items.append(((x0, y - 12.3, x0 + 20, y - 4.3), int(dm.group(1)), int(mm.group(1))))
                    used.add(k)
                    continue
            if k >= 2 and k - 1 not in used and re.fullmatch(r"[^\w]*[NnMH][^\w]*", rows[k][1]):
                dm = re.fullmatch(r"\D{0,2}(\d{1,2})\s*[°º*'’´′‘]?\W*", rows[k - 2][1])
                mm = re.fullmatch(r"\D{0,2}(\d{2})\s*[°º*'’´′‘]?\W*", rows[k - 1][1])
                if not dm or not mm or not lat_lo <= int(dm.group(1)) <= lat_hi or int(mm.group(1)) >= 60:
                    continue
                y = rows[k - 1][0]
                items.append(((x0, y - 12.3, x0 + 20, y - 4.3), int(dm.group(1)), int(mm.group(1))))
        if items:
            res.append(items)
    return res


def _snap_all(img, raw, vertical, width, height):
    out = []
    for box, v in raw:
        c = _snap_img(img, box, vertical, width, height)
        out.append((box if c is None else ((box[0], c, box[2], c) if vertical else (c, box[1], c, box[3])), v))
    return out


def _snap_img(img, box, vertical, width, height, reach=14.0, strip=28.0, minrun=5.0):
    """Position (pt) of the tick belonging to a label: the longest dark run in a strip beside the label
    (horizontal ticks for latitude, vertical ticks for longitude) within reach of the estimated centre."""
    import numpy as np
    x0, y0, x1, y1 = box
    a = np.asarray(img) < 110
    if vertical:
        yc = (y0 + y1) / 2
        left = (x0 + x1) / 2 < width / 2
        xs = (x1 + 2, x1 + 2 + strip) if left else (x0 - 2 - strip, x0 - 2)
        xs = (max(0, xs[0]), min(width, xs[1]))
        r0, r1 = int((yc - reach) * S), int((yc + reach) * S)
        sub = a[max(0, r0):r1, int(xs[0] * S):int(xs[1] * S)]
        base, off = r0, 0
    else:
        xc = (x0 + x1) / 2
        low = (y0 + y1) / 2 > height / 2
        ys = (y0 - 2 - strip, y0 - 2) if low else (y1 + 2, y1 + 2 + strip)
        ys = (max(0, ys[0]), min(height, ys[1]))
        c0, c1 = int((xc - reach) * S), int((xc + reach) * S)
        sub = a[int(ys[0] * S):int(ys[1] * S), max(0, c0):c1].T
        base = c0
    if sub.size == 0:
        return None
    runs = []
    for row in sub:
        best = cur = 0
        for px in row:
            cur = cur + 1 if px else 0
            best = max(best, cur)
        runs.append(best)
    runs = np.array(runs)
    top = runs.max()
    if top < minrun * S:
        return None
    idx = np.where(runs >= top - 1)[0]
    # tick = the middle of the longest rows closest to the label centre
    mid = len(runs) / 2
    cl = idx[np.argsort(np.abs(idx - mid))][:1]
    group = [i for i in idx if abs(i - cl[0]) <= 3 * S]
    return (base + sum(group) / len(group) + 0.5) / S


def _resolve(items, vertical, edge, img, width, height):
    """items = [(word_box, degrees, minutes|None)] -> [((x0,y0,x1,y1), value)] on one straight line.
    Unread minutes are tried on a 10' step; label positions along the page must be linear in value."""
    pos = (lambda w: (w[1] + w[3]) / 2) if vertical else (lambda w: (w[0] + w[2]) / 2)
    cand = []
    for w, d, m in items:
        p = pos(w)
        cand.append((p, w, d, m))
    # value options per label: read minutes, or any multiple of 10' when unreadable
    known = [(p, d + m / 60.0, w) for p, w, d, m in cand if m is not None]
    good = _line_filter([(p, v, w) for p, v, w in known])
    if len(good) < 2:
        return []
    a, b = _fit([(p, v) for p, v, _ in good])
    if not 0.0008 < abs(a) < 0.06 or max(v for _, v, _ in good) - min(v for _, v, _ in good) < 0.1:
        return []     # coordinate tables / bearings, not a graticule
    out = {id(w): (w, v) for p, v, w in good}
    for p, w, d, m in cand:
        if id(w) in out:
            continue
        v = a * p + b                     # predicted value: snap to the 1' grid that matches the degrees
        step = round(v * 12) * 5            # graticules are on 5' multiples
        if step // 60 == d and abs(v * 60 - step) < 2.0:
            out[id(w)] = (w, step / 60.0)
    # estimated tick position from the label box (measured offsets on 60 vector pages), then the real tick
    est = []
    for w, v in out.values():
        c = w[1] + 12.3 if vertical else (w[0] + w[2]) / 2 + 24.0 - 4.0 - (w[2] - w[0]) / 2 + (w[2] - w[0]) / 2
        est.append([w, v, c])
    if not vertical:                      # lon label "98° 30' E": tick is ~4 pt left of the label centre
        for e in est:
            w = e[0]
            e[2] = (w[0] + w[2] + 28) / 2 - 4.0
    snapped = []
    for w, v, c in est:
        box = (w[0], c, w[2] + 30, c) if vertical else (c, w[1], c, w[3])
        t = _snap_img(img, box, vertical, width, height, reach=6.0)
        snapped.append(t)
    pts = [(t, v) for (w, v, c), t in zip(est, snapped) if t is not None]
    fit = _fit(pts) if len(pts) >= 2 else None
    keep = []
    if fit:
        a, b = fit
        for _ in range(3):
            keep = [(t, v) for t, v in pts if abs(a * t + b - v) <= 1.5 * abs(a)]
            if len(keep) < 2:
                keep = []
                break
            a, b = _fit(keep)
    res = []
    for w, v, c in est:
        if keep and len(keep) >= max(2, len(est) // 2):
            pos = (v - b) / a                # snapped line through the real ticks
        else:
            pos = c
        res.append(((w[0], pos, w[2], pos) if vertical else (pos, w[1], pos, w[3]), v))
    return res
