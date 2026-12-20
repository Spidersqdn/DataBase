"""Build an explicitly geographic-only AirNavFlow v1 archive from public map Pages."""
import argparse
import hashlib
import json
import re
import shutil
import tempfile
from pathlib import Path
from urllib.request import Request, urlopen

NAMES = {"MM": "ANF-Myanmar", "LA": "ANF-Laos"}
COUNTS = {"MM": 15, "LA": 18}
ORIGIN = "https://spidersqdn.github.io/"
MAX_TILE_BYTES = 400_000_000

def validate_header(header, zoom, tile_type):
    if len(header) != 127 or header[:8] != b"PMTiles\x03" or header[101] != zoom or header[99] != tile_type:
        raise ValueError("Unexpected PMTiles signature, zoom or tile type")

def download(url, path, zoom, tile_type):
    headers = {"Accept-Encoding": "identity", "User-Agent": "AirNavFlow geographic pack build"}
    with urlopen(Request(url, headers={**headers, "Range": "bytes=0-126"}), timeout=60) as res:
        match = re.fullmatch(r"bytes 0-126/([1-9][0-9]*)", res.headers.get("Content-Range", ""))
        if res.status != 206 or not match:
            raise ValueError("Map host does not support HTTP Range")
        size = int(match.group(1))
        header = res.read(128)
        validate_header(header, zoom, tile_type)
    if not 127 < size <= MAX_TILE_BYTES:
        raise ValueError("Unexpected map asset size")
    with urlopen(Request(url, headers=headers), timeout=120) as res:
        if res.status != 200 or res.read(127) != header:
            raise ValueError("Full file header differs from Range response")
        with path.open("wb") as dest:
            dest.write(header)
            total = len(header)
            while chunk := res.read(1024 * 1024):
                total += len(chunk)
                if total > size:
                    raise ValueError("Map asset exceeds Range length")
                dest.write(chunk)
    if path.stat().st_size != size:
        raise ValueError("Map asset has incorrect length")
    print(f"{path.name}: HTTP 206, {size} bytes", flush=True)

def validate_reference(code, raw):
    if len(raw) >= 16 * 1024 * 1024:
        raise ValueError("Reference exceeds limit")
    data = json.loads(raw)
    if (data.get("format") != "AirNavFlow geographic reference" or data.get("code") != code
        or data.get("notForNavigation") is not True or data.get("releaseReady") is not False
        or len(data.get("provinces", {}).get("features", [])) != COUNTS[code]):
        raise ValueError("Not a matching geographic reference")
    if any(field in data for field in ("airports", "airspace", "enroute", "charts")):
        raise ValueError("Unexpected aviation fields")

def assemble(code, ref, osm, terrain, output):
    validate_reference(code, ref.read_bytes())
    for path, zoom, tile_type in ((osm, 13, 1), (terrain, 10, 2)):
        with path.open("rb") as f:
            validate_header(f.read(127), zoom, tile_type)
        if path.stat().st_size <= 127 or path.stat().st_size > MAX_TILE_BYTES:
            raise ValueError("Unexpected map asset size")
    parts = [("reference", ref), ("osm", osm), ("terrain", terrain)]
    entries = [{"kind": kind, "size": path.stat().st_size} for kind, path in parts]
    manifest = {"format": "AirNavFlow Country Pack", "version": 1, "scope": "geographic",
                "code": code, "name": NAMES[code], "entries": entries}
    line = (json.dumps(manifest, separators=(",", ":"))+"\n").encode("utf-8")
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("xb") as dest:
        dest.write(line)
        for _, path in parts:
            with path.open("rb") as source:
                shutil.copyfileobj(source, dest, 1024*1024)
    if output.stat().st_size != len(line)+sum(e["size"] for e in entries):
        raise ValueError("Archive length mismatch")
    with output.open("rb") as source:
        sha = hashlib.file_digest(source, "sha256").hexdigest()
    print(json.dumps({"country": code, "file": output.name, "bytes": output.stat().st_size,
                      "sha256": sha, "scope": "geographic", "entries": entries}), flush=True)

def build(code, reference, output):
    with tempfile.TemporaryDirectory() as temp:
        osm = Path(temp)/f"{code}.pmtiles"
        terrain = Path(temp)/f"{code}-terrain.pmtiles"
        download(ORIGIN+"MapData/"+osm.name, osm, 13, 1)
        download(ORIGIN+"TerrainData/"+terrain.name, terrain, 10, 2)
        assemble(code, reference, osm, terrain, output)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("country", choices=NAMES)
    parser.add_argument("reference", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.country, args.reference, args.output)
