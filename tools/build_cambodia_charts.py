#!/usr/bin/env python3
"""Extract non-blank aerodrome chart PDFs from CATS eAIP (VD-aip-en-GB.pdf),
run charts_index.py + cambodia_georef.py to generate index.json (with page labels & auto-georef),
and optionally pack into cambodia-charts.tar for GitHub Release staging.

Usage:
    python3 tools/build_cambodia_charts.py <VD-aip-en-GB.pdf> <out_charts_dir> [--tar <out.tar>]
    python3 tools/build_cambodia_charts.py --from-dir <existing_charts_dir> <out_charts_dir> [--tar <out.tar>]
"""
import argparse
import concurrent.futures
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path
import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from cambodia_georef import KH_ARPS, kh_page_geo  # noqa: E402

# Aerodromes with AD 2-*-2-* chart pages in CATS eAIP AMDT 01/26
CHART_RANGES = [
    ("VDTI", 303, 354),
    ("VDSA", 416, 461),
    ("VDSV", 480, 509),
    ("VDDS", 534, 563),
    ("VDKK", 586, 587),
]


def extract_charts(aip_pdf: Path, out_dir: Path) -> list[dict]:
    out_dir.mkdir(parents=True, exist_ok=True)
    src = pymupdf.open(str(aip_pdf))
    summary = []
    for icao, p_start, p_end in CHART_RANGES:
        dst = pymupdf.open()
        kept_pages = []
        for pno in range(p_start - 1, p_end):
            txt = src[pno].get_text("text")
            if "INTENTIONALLY BLANK" in txt:
                continue
            if not txt.strip() and not src[pno].get_images() and not src[pno].get_drawings():
                continue
            dst.insert_pdf(src, from_page=pno, to_page=pno)
            kept_pages.append(pno + 1)
        if len(dst) == 0:
            dst.close()
            continue
        out_pdf = out_dir / f"{icao}.pdf"
        dst.save(str(out_pdf), garbage=4, deflate=True)
        dst.close()
        raw = out_pdf.read_bytes()
        summary.append({
            "icao": icao,
            "file": out_pdf.name,
            "pages": len(kept_pages),
            "bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
        })
        print(f"  {icao}.pdf: {len(kept_pages)} pages, {len(raw) / 1e6:.2f} MB")
    src.close()
    return summary


def copy_existing_charts(src_dir: Path, out_dir: Path) -> list[dict]:
    out_dir.mkdir(parents=True, exist_ok=True)
    summary = []
    for pdf in sorted(src_dir.glob("*.pdf")):
        icao = pdf.stem.upper()
        if not re.fullmatch(r"VD[A-Z]{2}", icao):
            continue
        dst = out_dir / f"{icao}.pdf"
        if pdf.resolve() != dst.resolve():
            shutil.copy2(pdf, dst)
        raw = dst.read_bytes()
        with pymupdf.open(str(dst)) as doc:
            pages = len(doc)
        summary.append({
            "icao": icao,
            "file": dst.name,
            "pages": pages,
            "bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
        })
        print(f"  {icao}.pdf: {pages} pages, {len(raw) / 1e6:.2f} MB")
    return summary


def _georef_one_pdf(args):
    pdf_path, icao = args
    arp = KH_ARPS.get(icao)
    geo_list, nts_list, ref_labels = [], [], []
    with pymupdf.open(str(pdf_path)) as doc:
        for pg in doc:
            g, n = kh_page_geo(pg, arp=arp)
            geo_list.append(g)
            nts_list.append(n)
            m = re.search(r"\bAD\s*2[-–]" + icao + r"[-–][\d-]+", pg.get_text("text"))
            ref_labels.append(m.group(0) if m else "")
    return pdf_path.name, geo_list, nts_list, ref_labels


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("aip_pdf", nargs="?", default="", help="CATS eAIP PDF (omit when using --from-dir)")
    ap.add_argument("out_dir")
    ap.add_argument("--from-dir", default="", help="Rebuild index.json & georef from existing airport PDFs")
    ap.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 2))
    ap.add_argument("--tar", default="", help="Optional output tar archive path")
    args = ap.parse_args()

    out_dir = Path(args.out_dir)
    if args.from_dir:
        summary = copy_existing_charts(Path(args.from_dir), out_dir)
    else:
        if not args.aip_pdf:
            ap.error("Provide aip_pdf or --from-dir")
        summary = extract_charts(Path(args.aip_pdf), out_dir)

    # Build base AirNavFlow-compatible index.json with page labels
    subprocess.run([sys.executable, str(ROOT / "tools/charts_index.py"), str(out_dir)], check=True)

    # Run Cambodia CATS border-strip OCR georeferencer in parallel
    tasks = [(out_dir / s["file"], s["icao"]) for s in summary]
    georef_by_file = {}
    with concurrent.futures.ProcessPoolExecutor(max_workers=max(1, args.workers)) as pool:
        for fname, geo_list, nts_list, ref_labels in pool.map(_georef_one_pdf, tasks):
            georef_by_file[fname] = (geo_list, nts_list, ref_labels)
            ok = sum(1 for x in geo_list if x)
            print(f"  georef {fname}: {ok}/{len(geo_list)} pages", flush=True)

    # Enrich index.json with georef, provenance & aip/title metadata
    idx_path = out_dir / "index.json"
    idx = json.loads(idx_path.read_text(encoding="utf-8"))
    by_file = {s["file"]: s for s in summary}
    filtered = []
    for item in idx.get("charts", []):
        fname = item.get("f", "")
        if fname not in by_file:
            continue
        meta = by_file[fname]
        item["aip"] = True
        item["k"] = "KH/" + fname
        item["title"] = fname.removesuffix(".pdf")
        if meta.get("sha256"):
            item["sha256"] = meta["sha256"]
        if fname in georef_by_file:
            geo_list, nts_list, ref_labels = georef_by_file[fname]
            old_geo = item.get("geo") or [None] * len(geo_list)
            old_nts = item.get("nts") or [None] * len(nts_list)
            item["geo"] = [og or ng for og, ng in zip(old_geo, geo_list)]
            item["nts"] = [None if g else (on or nn) for g, on, nn in zip(item["geo"], old_nts, nts_list)]
            labels = item.get("labels") or [""] * len(ref_labels)
            item["labels"] = [lbl or ref for lbl, ref in zip(labels, ref_labels)]
        filtered.append(item)
    idx["charts"] = filtered
    idx["source"] = "Cambodia Air Traffic Services (CATS) eAIP AMDT 01/26"
    idx["effectiveDate"] = "2026-10-29"
    idx["notForNavigation"] = True
    idx_path.write_text(json.dumps(idx, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    total = sum(p.stat().st_size for p in out_dir.iterdir() if p.is_file())
    geo_total = sum(sum(1 for g in (c.get("geo") or []) if g) for c in filtered)
    pages_total = sum(c.get("pages", 0) for c in filtered)
    print(f"Total charts dir: {len(filtered)} PDFs, {geo_total}/{pages_total} pages georeferenced, {total / 1e6:.2f} MB")

    if args.tar:
        tar_path = Path(args.tar)
        tar_path.parent.mkdir(parents=True, exist_ok=True)
        with tarfile.open(tar_path, "w") as tf:
            for p in sorted(out_dir.iterdir()):
                if p.is_file():
                    tf.add(p, arcname=p.name)
        print(f"Wrote {tar_path} ({tar_path.stat().st_size / 1e6:.2f} MB)")


if __name__ == "__main__":
    main()
