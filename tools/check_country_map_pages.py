"""Read only PMTiles headers from the public country map Pages endpoints."""
import argparse
import concurrent.futures
import re
from urllib.request import Request, urlopen

ORIGIN = "https://spidersqdn.github.io/"
COUNTRIES = ("MM", "LA", "KH", "VN", "MY")
LIMITS = {"MapData": 950_000_000, "TerrainData": 900_000_000}

def validate(status, content_range, header, expected_zoom, expected_type):
    match = re.fullmatch(r"bytes 0-126/([1-9][0-9]*)", content_range or "")
    if status != 206 or not match or len(header) != 127 or header[:8] != b"PMTiles\x03":
        raise ValueError("Expected HTTP 206, Content-Range and PMTiles v3 header")
    total = int(match.group(1))
    if total <= 127 or header[101] != expected_zoom or header[99] != expected_type:
        raise ValueError("Unexpected file length, tile type or maximum zoom")
    return total

def endpoint(spec):
    site, file, zoom, tile_type = spec
    url = ORIGIN + site + "/" + file
    req = Request(url, headers={"Range": "bytes=0-126", "Accept-Encoding": "identity",
                                "User-Agent": "AirNavFlow public Pages verification"})
    with urlopen(req, timeout=45) as response:
        total = validate(response.status, response.headers.get("Content-Range"),
                         response.read(128), zoom, tile_type)
    return site, file, total

def check(countries):
    specs = [(site, code + suffix, z, t)
             for code in countries
             for site, suffix, z, t in (("MapData", ".pmtiles", 13, 1),
                                        ("TerrainData", "-terrain.pmtiles", 10, 2))]
    totals = {site: 0 for site in LIMITS}
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as ex:
        for site, file, total in ex.map(endpoint, specs):
            totals[site] += total
            print(f"{site}/{file}: HTTP 206 PMTiles v3, {total:,} bytes", flush=True)
    for site, total in totals.items():
        if total >= LIMITS[site]:
            raise ValueError(f"{site} exceeds map asset budget")
        print(f"{site} checked map assets: {total:,} bytes")
    return totals

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--my-only", action="store_true")
    args = p.parse_args()
    check(("MY",) if args.my_only else COUNTRIES)
