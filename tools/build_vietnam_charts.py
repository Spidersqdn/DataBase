#!/usr/bin/env python3
"""Compile Vietnam VATM compact airport chart ZIPs into 1 merged PDF per airport
(excluding ENR / SHARED), compacting oversized raster-heavy pages for GitHub Pages,
with page labels and graticule georeferencing.

Usage:
    python3 tools/build_vietnam_charts.py <zips_dir> <out_charts_dir> [--tar <out.tar>]
"""
import argparse
import concurrent.futures
import hashlib
import json
import os
import re
import sys
import tarfile
import time
import zipfile
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from vietnam_georef import load_vn_arps, vn_page_geo  # noqa: E402

ENR_RE = re.compile(r"\bENR\b|ENROUTE|EN-ROUTE|WORLD\s+AERONAUTICAL", re.I)
CHART_TITLE_RE = re.compile(
    r"(AERODROME\s+CHART|AERODROME\s+GROUND\s+MOVEMENT|AIRCRAFT\s+PARKING|"
    r"STANDARD\s+DEPARTURE\s+CHART|STANDARD\s+ARRIVAL\s+CHART|"
    r"INSTRUMENT\s+APPROACH\s+CHART|AREA\s+CHART|VISUAL\s+APPROACH\s+CHART|"
    r"ATC\s+SURVEILLANCE\s+MINIMUM\s+ALTITUDE|OBSTACLE\s+CHART|"
    r"PRECISION\s+APPROACH\s+TERRAIN|AD\s+OPERATING\s+MINIMA)",
    re.I,
)


def _page_label(text: str, ref: str, icao: str, page_in_entry: int, entry_pages: int) -> str:
    clean_ref = re.sub(rf"^AD\s*2[-–]{icao}[-–]", "", ref or "", flags=re.I).strip()
    m = CHART_TITLE_RE.search(text or "")
    kind = ""
    if m:
        s = m.group(1).upper()
        if "GROUND MOVEMENT" in s:
            kind = "GMC"
        elif "PARKING" in s:
            kind = "PARKING"
        elif "AERODROME CHART" in s:
            kind = "ADC"
        elif "DEPARTURE" in s:
            kind = "SID"
        elif "ARRIVAL" in s:
            kind = "STAR"
        elif "INSTRUMENT APPROACH" in s:
            kind = "IAC"
        elif "VISUAL APPROACH" in s:
            kind = "VAC"
        elif "SURVEILLANCE" in s:
            kind = "ATCSMAC"
        elif "AREA CHART" in s:
            kind = "AREA"
        elif "OBSTACLE" in s:
            kind = "AOC"
        elif "TERRAIN" in s:
            kind = "PATC"
        elif "MINIMA" in s:
            kind = "MINIMA"
    if kind and clean_ref:
        base = f"{kind} ({clean_ref})"
    else:
        base = clean_ref or kind or ref or f"p{page_in_entry + 1}"
    if entry_pages > 1:
        base = f"{base} p{page_in_entry + 1}"
    return base[:64]


def _build_one_airport(args):
    zip_path, out_dir, arp, compact_threshold, max_px, dpi, jpg_q, allow_ocr = args
    icao = re.search(r"(VV[A-Z]{2})", zip_path.name).group(1).upper()
    zf = zipfile.ZipFile(zip_path)
    idx = json.loads(zf.read("index.json"))

    out_doc = pymupdf.open()
    labels, geo_list, nts_list = [], [], []
    kept_vec, rasterized = 0, 0

    for entry in idx.get("entries") or []:
        fn = entry.get("file")
        if not fn:
            continue
        refs = entry.get("refs") or []
        ref = str(refs[0]) if refs else str(entry.get("kind") or fn.removesuffix(".pdf"))
        if ENR_RE.search(ref) or ENR_RE.search(fn):
            continue
        try:
            raw = zf.read(fn)
        except KeyError:
            continue
        src = pymupdf.open(stream=raw, filetype="pdf")
        n_pages = len(src)
        if n_pages == 0:
            src.close()
            continue

        avg_bytes = len(raw) / n_pages
        do_raster = avg_bytes > compact_threshold

        for pno, pg in enumerate(src):
            txt = pg.get_text("text")
            if "INTENTIONALLY BLANK" in txt.upper():
                continue
            g, n = vn_page_geo(pg, arp=arp, allow_ocr=allow_ocr)
            geo_list.append(g)
            nts_list.append(n)
            labels.append(_page_label(txt, ref, icao, pno, n_pages))

            if not do_raster:
                out_doc.insert_pdf(src, from_page=pno, to_page=pno)
                kept_vec += 1
            else:
                long_pt = max(pg.rect.width, pg.rect.height)
                scale = min(dpi / 72.0, max_px / long_pt)
                pix = pg.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
                jpg = pix.tobytes("jpeg", jpg_quality=jpg_q)
                np = out_doc.new_page(width=pg.rect.width, height=pg.rect.height)
                np.insert_image(np.rect, stream=jpg)
                rasterized += 1
        src.close()

    zf.close()
    if len(out_doc) == 0:
        out_doc.close()
        return None

    out_pdf = out_dir / f"{icao}.pdf"
    out_doc.save(str(out_pdf), garbage=4, deflate=True)
    out_doc.close()
    raw_out = out_pdf.read_bytes()
    geo_ok = sum(1 for g in geo_list if g)
    return {
        "icao": icao,
        "f": out_pdf.name,
        "k": f"VN/{out_pdf.name}",
        "title": icao,
        "aip": True,
        "pages": len(labels),
        "labels": labels,
        "geo": geo_list,
        "nts": nts_list,
        "sha256": hashlib.sha256(raw_out).hexdigest(),
        "_bytes": len(raw_out),
        "_geo_ok": geo_ok,
        "_vec": kept_vec,
        "_ras": rasterized,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("zips_dir", help="Directory containing VN-charts-compact-VV*.zip files")
    ap.add_argument("out_dir", help="Output directory for merged <ICAO>.pdf files and index.json")
    ap.add_argument("--tar", default="", help="Optional output tar archive path")
    ap.add_argument("--db", default="", help="Optional path to VN database.review.json for ARPs")
    ap.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 2))
    ap.add_argument("--compact-threshold", type=int, default=80_000, help="Rasterize pages larger than N bytes")
    ap.add_argument("--dpi", type=int, default=100)
    ap.add_argument("--max-px", type=int, default=1250)
    ap.add_argument("--jpg-quality", type=int, default=52)
    ap.add_argument("--no-ocr", action="store_true", help="Disable border-strip OCR fallback on scanned pages")
    args = ap.parse_args()

    t0 = time.time()
    zips_dir = Path(args.zips_dir)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    arps = load_vn_arps(Path(args.db) if args.db else None)
    zip_files = sorted(
        p for p in zips_dir.glob("VN-charts-compact-VV*.zip")
        if re.search(r"VN-charts-compact-VV[A-Z]{2}\.zip$", p.name)
    )
    if not zip_files:
        raise SystemExit(f"No VN-charts-compact-VV*.zip found in {zips_dir}")

    tasks = [
        (zp, out_dir, arps.get(re.search(r"(VV[A-Z]{2})", zp.name).group(1).upper()),
         args.compact_threshold, args.max_px, args.dpi, args.jpg_quality, not args.no_ocr)
        for zp in zip_files
    ]

    charts = []
    total_bytes, total_pages, total_geo = 0, 0, 0
    with concurrent.futures.ProcessPoolExecutor(max_workers=max(1, args.workers)) as pool:
        for res in pool.map(_build_one_airport, tasks):
            if not res:
                continue
            b = res.pop("_bytes")
            gok = res.pop("_geo_ok")
            vec = res.pop("_vec")
            ras = res.pop("_ras")
            res.pop("icao")
            total_bytes += b
            total_pages += res["pages"]
            total_geo += gok
            charts.append(res)
            print(
                f"  {res['f']:9s} {res['pages']:3d}p  {b / 1e6:5.2f} MB  "
                f"geo={gok:3d}  (vec={vec}, ras={ras})",
                flush=True,
            )

    charts.sort(key=lambda c: c["f"])
    index_obj = {
        "source": "VATM eAIP Vietnam AIRAC 05/26 (24 DEC 2026)",
        "effective": "2026-12-24",
        "generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "charts": charts,
    }
    idx_path = out_dir / "index.json"
    idx_path.write_text(json.dumps(index_obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    print(
        f"VN charts built: {len(charts)} airports, {total_pages} pages, "
        f"{total_geo} georeferenced, {total_bytes / 1e6:.1f} MB total in {time.time() - t0:.1f}s",
        flush=True,
    )

    if args.tar:
        tar_path = Path(args.tar)
        tar_path.parent.mkdir(parents=True, exist_ok=True)
        with tarfile.open(tar_path, "w") as tf:
            for p in sorted(out_dir.iterdir()):
                if p.is_file() and (p.suffix == ".pdf" or p.name == "index.json"):
                    tf.add(p, arcname=p.name)
        print(f"Packed {tar_path} ({tar_path.stat().st_size / 1e6:.1f} MB)", flush=True)


if __name__ == "__main__":
    main()
