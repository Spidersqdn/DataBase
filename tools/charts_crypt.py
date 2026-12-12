#!/usr/bin/env python3
"""Password protection for AirNavFlow built-in charts (SPD 26 NOV 2026, thread "Login").

Source charts are stored encrypted (AES-256-GCM). The Pages build publishes confirmed public charts as plain files.
Key = PBKDF2-SHA256(password, salt, iter). Password = repo secret CHART_KEY (env CHART_KEY).
The app derives the same key from the password the user types, checks it against enc.json 'check'.

File format (.enc): b'ANF1' + 12-byte IV + ciphertext+tag.
<dir>/enc.json (committed, not secret): {"v":1,"iter":N,"salt":b64,"check":b64}

Usage (workflow):
  charts_crypt.py lock <dir>            encrypt every plain chart file in <dir> to <file>.enc, delete the plain file
  charts_crypt.py unlock <dir> <out>    decrypt every .enc into <out> (same sub-folders) for charts_index.py
  charts_crypt.py publish <plain> <dir> <out>   write the public/encrypted catalogue and assets to <out>
"""
import base64, hashlib, json, os, re, sys
from pathlib import Path
from shutil import copyfile

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

MAGIC = b'ANF1'
CHECK = b'AirNavFlow CHART OK'
ITER = 310000
PLAIN = re.compile(r'\.(png|jpe?g|webp|pdf)$', re.I)
b64 = lambda b: base64.b64encode(b).decode()


def key_from(meta):
    pw = os.environ.get('CHART_KEY', '')
    if not pw:
        sys.exit('CHART_KEY secret is not set (DataBase > Settings > Secrets and variables > Actions)')
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=base64.b64decode(meta['salt']), iterations=meta['iter'])
    return AESGCM(kdf.derive(pw.encode('utf-8')))


def seal(aes, data):
    iv = os.urandom(12)
    return MAGIC + iv + aes.encrypt(iv, data, None)


def opn(aes, blob):
    if blob[:4] != MAGIC:
        raise ValueError('not an ANF1 file')
    return aes.decrypt(blob[4:16], blob[16:], None)


def load_meta(root):
    p = os.path.join(root, 'enc.json')
    if os.path.exists(p):
        with open(p, encoding='utf-8') as fh:
            meta = json.load(fh)
        aes = key_from(meta)
        try:
            opn(aes, base64.b64decode(meta['check']))
        except Exception:
            sys.exit('CHART_KEY does not match enc.json (password changed?). Old files need the old password.')
        return meta, aes
    meta = {'v': 1, 'iter': ITER, 'salt': b64(os.urandom(16))}
    aes = key_from(meta)
    meta['check'] = b64(seal(aes, CHECK))
    with open(p, 'w', encoding='utf-8') as fh:
        json.dump(meta, fh)
    print('new enc.json')
    return meta, aes


def walk(root, rx):
    for d, _, fs in os.walk(root):
        for f in sorted(fs):
            if rx.search(f):
                yield os.path.join(d, f)


def lock(root):
    _, aes = load_meta(root)
    n = 0
    for p in walk(root, PLAIN):
        with open(p, 'rb') as fh:
            data = fh.read()
        with open(p + '.enc', 'wb') as fh:
            fh.write(seal(aes, data))
        os.remove(p)
        n += 1
        print('locked', os.path.relpath(p, root))
    print(n, 'file(s) encrypted')


def unlock(root, out):
    _, aes = load_meta(root)
    for p in walk(root, re.compile(r'\.enc$')):
        rel = os.path.relpath(p, root)[:-4]
        q = os.path.join(out, rel)
        os.makedirs(os.path.dirname(q), exist_ok=True)
        with open(p, 'rb') as fh:
            data = opn(aes, fh.read())
        with open(q, 'wb') as fh:
            fh.write(data)


JEPP_NAME = re.compile(r'(?:^|[\s_-])JEPP(?:ESEN)?$', re.I)
AIP_NAME = re.compile(r'(?:^|[\s_-])AIP$', re.I)
JEPP_PUBLISHER = re.compile(r'\bJEPPESEN\b', re.I)
AIP_PUBLISHER = re.compile(
    r'^\s*(?:AIP[\s-]+THAILAND|THAILAND[\s-]+AIP|'
    r'CIVIL AVIATION AUTHORITY OF THAILAND)\s*


def chart_parts(entry, doc):
    """Group pages by publication status and leave unverified pages encrypted."""
    stem = Path(entry['f']).stem
    pages = list(range(len(doc))) if doc is not None else [0]
    if JEPP_NAME.search(stem):
        return [('jepp', pages)]
    if doc is None:
        return [('public' if AIP_NAME.search(stem) else 'unknown', pages)]
    chart_marked_aip = bool(AIP_NAME.search(stem))
    public, protected = [], []
    has_jepp = False
    for i, page in enumerate(doc):
        text = page.get_text()
        is_jepp = bool(JEPP_PUBLISHER.search(text))
        has_jepp |= is_jepp
        if not is_jepp and (chart_marked_aip or AIP_PUBLISHER.search(text)):
            public.append(i)
        else:
            protected.append(i)
    parts = []
    if protected:
        parts.append(('jepp' if has_jepp else 'unknown', protected))
    if public:
        parts.append(('public', public))
    return parts


def split_entry(entry, path, source_pages, kind, pymupdf, doc):
    part = dict(entry, f=path.as_posix())
    if len(source_pages) == len(doc):
        if part['f'] != entry['f']:
            part['k'] = entry['f']
        return part, None
    part.update(pages=len(source_pages), source=entry['f'], sourcePages=[i + 1 for i in source_pages])
    part['k'] = 'public:' + entry['f'] if kind == 'public' else entry['f']
    for key in ('labels', 'geo', 'nts'):
        if key in entry:
            part[key] = [entry[key][i] for i in source_pages]
    with pymupdf.open() as output:
        for i in source_pages:
            output.insert_pdf(doc, from_page=i, to_page=i, links=False, widgets=False)
        data = output.tobytes(garbage=4, deflate=True, no_new_id=True)
    return part, data


def publish(plain, root, out):
    import pymupdf

    plain, root, out = map(Path, (plain, root, out))
    out.mkdir(parents=True, exist_ok=False)
    meta, aes = load_meta(root)
    index = json.loads((plain / 'index.json').read_text(encoding='utf-8'))
    charts, names = [], set()
    for entry in index['charts']:
        rel = Path(entry['f'])
        doc = pymupdf.open(plain / rel) if rel.suffix.lower() == '.pdf' else None
        try:
            parts = chart_parts(entry, doc)
            for kind, pages in parts:
                path = rel
                if kind == 'jepp':
                    stem = JEPP_NAME.sub('', rel.stem).rstrip(' _-') or 'Chart'
                    path = rel.with_name(stem + ' JEPP' + rel.suffix)
                elif kind == 'unknown' and len(parts) > 1:
                    path = rel.with_name(rel.stem + ' (protected)' + rel.suffix)
                if doc is not None:
                    part, data = split_entry(entry, path, pages, kind, pymupdf, doc)
                else:
                    part, data = dict(entry, f=path.as_posix()), None
                    if path != rel:
                        part['k'] = entry['f']
                if part['f'] in names:
                    raise ValueError('Duplicate chart name: ' + part['f'])
                names.add(part['f'])
                if kind == 'public':
                    dest = out / path
                    source = plain / rel
                else:
                    # Keep the existing encrypted URL for complete files so cached copies still work.
                    part['u'] = (rel if data is None else path).as_posix() + '.enc'
                    dest = out / part['u']
                    source = root / part['u']
                if dest.exists():
                    raise ValueError('Duplicate chart URL: ' + str(dest.relative_to(out)))
                dest.parent.mkdir(parents=True, exist_ok=True)
                if data is None:
                    copyfile(source, dest)
                else:
                    dest.write_bytes(data if kind == 'public' else seal(aes, data))
                part['bytes'] = dest.stat().st_size
                charts.append(part)
                print(kind, part['f'], '-', len(pages), 'page(s)')
        finally:
            if doc is not None:
                doc.close()
    result = {'charts': sorted(charts, key=lambda e: e['f'])}
    if any('u' in chart for chart in charts):
        result['enc'] = {k: meta[k] for k in ('v', 'iter', 'salt', 'check')}
        pw = os.environ.get('CHART_KEY', '')
        if pw:
            result['enc']['ph'] = hashlib.sha256(pw.encode('utf-8')).hexdigest()
    (out / 'index.json').write_text(json.dumps(result, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')


if __name__ == '__main__':
    cmd, args = sys.argv[1], sys.argv[2:]
    {'lock': lock, 'unlock': unlock, 'publish': publish}[cmd](*args)
, re.I | re.M)


def chart_parts(entry, doc):
    """Group pages by publication status and leave unverified pages encrypted."""
    stem = Path(entry['f']).stem
    pages = list(range(len(doc))) if doc is not None else [0]
    if JEPP_NAME.search(stem):
        return [('jepp', pages)]
    if doc is None:
        return [('public' if AIP_NAME.search(stem) else 'unknown', pages)]
    chart_marked_aip = bool(AIP_NAME.search(stem))
    public, protected = [], []
    has_jepp = False
    for i, page in enumerate(doc):
        text = page.get_text()
        is_jepp = bool(JEPP_PUBLISHER.search(text))
        has_jepp |= is_jepp
        if not is_jepp and (chart_marked_aip or AIP_PUBLISHER.search(text)):
            public.append(i)
        else:
            protected.append(i)
    return ([(('jepp' if has_jepp else 'unknown'), protected)] if protected else []) + \
        ([('public', public)] if public else [])


def split_entry(entry, path, source_pages, kind, pymupdf, doc):
    part = dict(entry, f=path.as_posix())
    if len(source_pages) == len(doc):
        if part['f'] != entry['f']:
            part['k'] = entry['f']
        return part, None
    part.update(pages=len(source_pages), source=entry['f'], sourcePages=[i + 1 for i in source_pages])
    part['k'] = 'public:' + entry['f'] if kind == 'public' else entry['f']
    for key in ('labels', 'geo', 'nts'):
        if key in entry:
            part[key] = [entry[key][i] for i in source_pages]
    with pymupdf.open() as output:
        for i in source_pages:
            output.insert_pdf(doc, from_page=i, to_page=i, links=False, widgets=False)
        data = output.tobytes(garbage=4, deflate=True, no_new_id=True)
    return part, data


def publish(plain, root, out):
    import pymupdf

    plain, root, out = map(Path, (plain, root, out))
    out.mkdir(parents=True, exist_ok=False)
    meta, aes = load_meta(root)
    index = json.loads((plain / 'index.json').read_text(encoding='utf-8'))
    charts, names = [], set()
    for entry in index['charts']:
        rel = Path(entry['f'])
        doc = pymupdf.open(plain / rel) if rel.suffix.lower() == '.pdf' else None
        try:
            parts = chart_parts(entry, doc)
            for kind, pages in parts:
                path = rel
                if kind == 'jepp':
                    stem = JEPP_NAME.sub('', rel.stem).rstrip(' _-') or 'Chart'
                    path = rel.with_name(stem + ' JEPP' + rel.suffix)
                elif kind == 'unknown' and len(parts) > 1:
                    path = rel.with_name(rel.stem + ' (protected)' + rel.suffix)
                if doc is not None:
                    part, data = split_entry(entry, path, pages, kind, pymupdf, doc)
                else:
                    part, data = dict(entry, f=path.as_posix()), None
                    if path != rel:
                        part['k'] = entry['f']
                if part['f'] in names:
                    raise ValueError('Duplicate chart name: ' + part['f'])
                names.add(part['f'])
                if kind == 'public':
                    dest = out / path
                    source = plain / rel
                else:
                    # Keep the existing encrypted URL for complete files so cached copies still work.
                    part['u'] = (rel if data is None else path).as_posix() + '.enc'
                    dest = out / part['u']
                    source = root / part['u']
                if dest.exists():
                    raise ValueError('Duplicate chart URL: ' + str(dest.relative_to(out)))
                dest.parent.mkdir(parents=True, exist_ok=True)
                if data is None:
                    copyfile(source, dest)
                else:
                    dest.write_bytes(data if kind == 'public' else seal(aes, data))
                part['bytes'] = dest.stat().st_size
                charts.append(part)
                print(kind, part['f'], '-', len(pages), 'page(s)')
        finally:
            if doc is not None:
                doc.close()
    result = {'charts': sorted(charts, key=lambda e: e['f'])}
    if any('u' in chart for chart in charts):
        result['enc'] = {k: meta[k] for k in ('v', 'iter', 'salt', 'check')}
        pw = os.environ.get('CHART_KEY', '')
        if pw:
            result['enc']['ph'] = hashlib.sha256(pw.encode('utf-8')).hexdigest()
    (out / 'index.json').write_text(json.dumps(result, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')


if __name__ == '__main__':
    cmd, args = sys.argv[1], sys.argv[2:]
    {'lock': lock, 'unlock': unlock, 'publish': publish}[cmd](*args)
