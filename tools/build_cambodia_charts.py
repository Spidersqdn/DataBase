#!/usr/bin/env python3
"""Extract non-blank aerodrome chart PDFs from CATS eAIP (VD-aip-en-GB.pdf),
run charts_index.py to generate index.json (with page labels & auto-georef),
and optionally pack into cambodia-charts.tar for GitHub Release staging.

Usage:
    python3 tools/build_cambodia_charts.py <VD-aip-en-GB.pdf> <out_charts_dir> [--tar <out.tar>]
"""
import argparse
import hashlib
import json
import re
import subprocess
import sys
import tarfile
from pathlib import Path
import pymupdf

ROOT = Path(__file__).resolve().parents[1]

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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("aip_pdf")
    ap.add_argument("out_dir")
    ap.add_argument("--tar", default="", help="Optional output tar archive path")
    args = ap.parse_args()

    out_dir = Path(args.out_dir)
    summary = extract_charts(Path(args.aip_pdf), out_dir)

    # Build AirNavFlow-compatible index.json with page labels & auto-georef
    subprocess.run([sys.executable, str(ROOT / "tools/charts_index.py"), str(out_dir)], check=True)

    # Enrich index.json with provenance & aip/title metadata
    idx_path = out_dir / "index.json"
    idx = json.loads(idx_path.read_text(encoding="utf-8"))
    by_file = {s["file"]: s for s in summary}
    for item in idx.get("charts", []):
        meta = by_file.get(item.get("f"), {})
        item["aip"] = True
        item["k"] = "KH/" + item["f"]
        item["title"] = item["f"].removesuffix(".pdf")
        if meta.get("sha256"):
            item["sha256"] = meta["sha256"]
    idx["source"] = "Cambodia Air Traffic Services (CATS) eAIP AMDT 01/26"
    idx["effectiveDate"] = "2026-10-29"
    idx["notForNavigation"] = True
    idx_path.write_text(json.dumps(idx, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    total = sum(p.stat().st_size for p in out_dir.iterdir() if p.is_file())
    print(f"Total charts dir: {len(summary)} PDFs, {total / 1e6:.2f} MB")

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
