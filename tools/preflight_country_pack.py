"""Local-only completeness preflight for authorized AirNavFlow country pack files."""
import argparse
import hashlib
import json
import math
import re
from pathlib import Path

COUNTRIES = ("MM", "LA", "KH", "VN")
REQUIRED = {"database": "database.json", "enroute": "enroute.pmtiles"}
MAX_JSON = 16 * 1024 * 1024

def json_file(path):
    if path.stat().st_size > MAX_JSON:
        raise ValueError(f"{path.name}: JSON exceeds 16 MiB")
    return json.loads(path.read_text(encoding="utf-8"))

def inside_git(folder):
    return any((p / ".git").exists() for p in (folder, *folder.parents))

def safe_file(folder, name):
    p = folder / name
    if not p.is_file() or p.is_symlink() or not p.stat().st_size:
        raise ValueError(f"Missing or empty input: {name}")
    if not p.resolve().is_relative_to(folder):
        raise ValueError(f"Input outside folder: {name}")
    return p

def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def check_pmtiles(path, types):
    with path.open("rb") as f:
        header = f.read(127)
    if len(header) != 127 or header[:8] != b"PMTiles\x03" or header[99] not in types:
        raise ValueError(f"{path.name}: invalid PMTiles v3 header/type")
    if header[100] > header[101]:
        raise ValueError(f"{path.name}: invalid zoom range")
    return {"minZoom": header[100], "maxZoom": header[101]}

def check_database(db, code):
    if db.get("code") != code or db.get("releaseReady") is not True:
        raise ValueError("Database is from another country or remains a draft")
    p = db.get("provinces") or {}
    a = db.get("airports") or {}
    z = db.get("airspace") or {}
    if p.get("type") != "FeatureCollection" or not p.get("features") or not a.get("airports"):
        raise ValueError("Database lacks reviewed provinces or airports")
    expected = {"MM": 15, "LA": 18, "KH": 25, "VN": 34}[code]
    if not isinstance(p["features"], list) or len(p["features"]) != expected or any(
        not isinstance(x, dict) or x.get("type") != "Feature" or
        (x.get("geometry") or {}).get("type") not in ("Polygon", "MultiPolygon")
        for x in p["features"]
    ):
        raise ValueError(f"{code} requires {expected} provincial polygon features")
    def valid_airport(row):
        return (isinstance(row, list) and len(row) >= 6 and isinstance(row[0], str)
                and re.fullmatch(r"[A-Z0-9]{4}", row[0]) and isinstance(row[2], str)
                and all(isinstance(v, (int, float)) and math.isfinite(v) and abs(v) <= m
                        for v, m in zip(row[4:6], (90, 180))))
    if not isinstance(a["airports"], list) or not all(valid_airport(row) for row in a["airports"]):
        raise ValueError("Airport table format does not match AirNavFlow")
    if not isinstance(a.get("ad"), str) or not isinstance(a.get("rwy"), str) or not isinstance(z.get("airspace"), list):
        raise ValueError("Database missing required AirNavFlow sections")
    if any(isinstance(x, dict) and x.get("reviewRequired") for x in z["airspace"]):
        raise ValueError("Database contains unresolved airspace reviews")

def preflight(folder, code):
    folder = folder.resolve()
    if code not in COUNTRIES or not folder.is_dir() or inside_git(folder):
        raise ValueError("Use an existing local data folder outside Git for MM/LA/KH/VN")
    approval = json_file(safe_file(folder, "source-approval.json"))
    if approval.get("country") != code or approval.get("localUseAuthorized") is not True:
        raise ValueError("Local use approval is required")
    for field in ("source", "edition", "permissionReference", "reviewedBy"):
        if not isinstance(approval.get(field), str) or not approval[field].strip():
            raise ValueError(f"Missing approval evidence: {field}")
    names = {**REQUIRED, "osm": code + ".pmtiles", "terrain": code + "-terrain.pmtiles"}
    report = {"country": code, "status": "structural-preflight", "publicationAllowed": False,
              "files": {}, "warnings": ["Not a certification of licence, data/currentness or flight safety",
              "Local use only; do not commit or publish this folder or its files"]}
    for kind, name in names.items():
        p = safe_file(folder, name)
        if kind == "database":
            check_database(json_file(p), code)
            info = {}
        else:
            info = check_pmtiles(p, {1} if kind == "osm" else {2, 3, 4})
            if (kind == "osm" and info["maxZoom"] != 13) or (kind == "terrain" and info["maxZoom"] != 10):
                raise ValueError(f"{name}: unexpected max zoom")
        report["files"][name] = {"bytes": p.stat().st_size, "sha256": digest(p), **info}
    charts = folder / "charts"
    if not charts.is_dir() or charts.is_symlink():
        raise ValueError("Missing local charts directory")
    index = json_file(safe_file(folder, "charts/index.json"))
    if not isinstance(index, list) or not index or len(index) > 2044:
        raise ValueError("Expected non-empty chart index")
    seen = set()
    for item in index:
        name = item.get("f", "") if isinstance(item, dict) else ""
        if not isinstance(name, str) or not re.fullmatch(r"[^/\\\x00-\x1f]{1,196}\.pdf", name, re.I) or name.casefold() in seen:
            raise ValueError("Chart index requires unique local PDF filenames")
        seen.add(name.casefold())
        p = safe_file(folder, "charts/" + name)
        with p.open("rb") as f:
            if f.read(5) != b"%PDF-":
                raise ValueError(f"{name}: not a PDF")
        report["files"]["charts/" + name] = {"bytes": p.stat().st_size, "sha256": digest(p)}
    actual = {p.name.casefold() for p in charts.iterdir() if p.is_file() and p.suffix.lower() == ".pdf"}
    if actual != seen:
        raise ValueError("Chart index and local PDFs differ")
    report["chartCount"] = len(seen)
    report["totalBytes"] = sum(f["bytes"] for f in report["files"].values())
    return report

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("country", choices=COUNTRIES)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(preflight(args.folder, args.country), ensure_ascii=False, indent=2))
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        parser.exit(1, f"Blocked: {exc}\n")
