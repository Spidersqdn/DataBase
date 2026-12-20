"""Stream a locally authorized, complete AirNavFlow v1 archive without uploading anything."""
import argparse
import hashlib
import json
import math
import os
import tempfile
from pathlib import Path
from preflight_country_pack import COUNTRIES, inside_git, json_file, preflight, safe_file

FORMAT = "AirNavFlow Country Pack"
MAX_MANIFEST = 4 * 1024 * 1024
MAX_ENTRIES = 2048
NAMES = {"MM": "ANF-Myanmar", "LA": "ANF-Laos", "KH": "ANF-Cambodia", "VN": "ANF-Vietnam"}

def point(value):
    return (isinstance(value, list) and len(value) == 4 and all(
        isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) for x in value))

def chart_meta(item, name):
    # Mirror the app whitelist; never carry private paths, credentials or encrypted URLs.
    meta = {"sourceFile": name, "aip": item.get("aip") is True}
    if isinstance(item.get("title"), str):
        meta["title"] = item["title"][:240]
    pages = item.get("pages")
    if type(pages) is int and 0 < pages <= 10000:
        meta["pages"] = pages
        if isinstance(item.get("labels"), list):
            meta["labels"] = [str(x or "")[:240] for x in item["labels"][:pages]]
        if isinstance(item.get("geo"), list):
            meta["geo"] = [p if isinstance(p, list) and len(p) <= 100 and all(point(x) for x in p) else None
                           for p in item["geo"][:pages]]
        if isinstance(item.get("nts"), list):
            meta["nts"] = [p if point(p) else None for p in item["nts"][:pages]]
    return meta

def plan(folder, code):
    report = preflight(folder, code)
    files = report["files"]
    entries = []
    for kind, name in (("database", "database.json"), ("osm", code + ".pmtiles"),
                       ("terrain", code + "-terrain.pmtiles"), ("enroute", "enroute.pmtiles")):
        entries.append(({"kind": kind, "size": files[name]["bytes"]}, name))
    index = json_file(safe_file(folder, "charts/index.json"))
    for item in index:
        name = item["f"]
        relative = "charts/" + name
        if relative not in files:
            raise ValueError("Chart index changed after preflight")
        entries.append(({"kind": "chart", "name": name, "size": files[relative]["bytes"],
                         "meta": chart_meta(item, name)}, relative))
    if len(entries) > MAX_ENTRIES or len(entries) < 5:
        raise ValueError("Incomplete or oversized archive manifest")
    manifest = {"format": FORMAT, "version": 1, "code": code, "name": NAMES[code],
                "entries": [entry for entry, _ in entries]}
    raw = (json.dumps(manifest, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n").encode("utf-8")
    if len(raw) > MAX_MANIFEST:
        raise ValueError("Archive manifest exceeds app limit")
    return raw, entries, files

def copy_verified(src, dest, expected):
    h = hashlib.sha256()
    total = 0
    with src.open("rb") as reader:
        while chunk := reader.read(1024 * 1024):
            total += len(chunk)
            if total > expected["bytes"]:
                raise ValueError("Input changed after preflight")
            h.update(chunk)
            dest.write(chunk)
    if total != expected["bytes"] or h.hexdigest() != expected["sha256"]:
        raise ValueError("Input changed after preflight")

def build(folder, code, output):
    folder = folder.resolve()
    output = output.resolve()
    if output.suffix.lower() not in (".airnavpack", ".airnavflow") or not output.parent.is_dir():
        raise ValueError("Choose an existing output folder and .airnavpack extension")
    if inside_git(output.parent) or output.exists():
        raise ValueError("Output must be a new file outside Git")
    raw, entries, files = plan(folder, code)
    temporary = None
    try:
        # Temporary file is placed beside the destination, restricted to the current user.
        with tempfile.NamedTemporaryFile(mode="wb", dir=output.parent, prefix=".anf-", delete=False) as dest:
            temporary = Path(dest.name)
            dest.write(raw)
            for _, name in entries:
                copy_verified(safe_file(folder, name), dest, files[name])
            dest.flush()
            os.fsync(dest.fileno())
        # Atomic, no-clobber publish on a local filesystem supporting hard links.
        os.link(temporary, output)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return {"country": code, "format": FORMAT, "version": 1, "bytes": output.stat().st_size,
            "entries": len(entries), "localOnly": True, "publicationAllowed": False}

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("country", choices=COUNTRIES)
    parser.add_argument("folder", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(build(args.folder, args.country, args.output), ensure_ascii=False))
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        parser.exit(1, f"Blocked: {exc}\n")
