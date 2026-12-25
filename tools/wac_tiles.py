#!/usr/bin/env python3
"""Build a seamless Thailand World Aeronautical Chart (WAC 1:1,000,000) Web-Mercator
raster .pmtiles from the 5 official CAAT eAIP ENR 6 WAC sheets:
  - WAC 2617 (Mekong River, ENR 6-11)      - WGS84 LCC (16°40'N, 19°20'N)
  - WAC 2677 (Gulf of Martaban, ENR 6-5)   - Geographic graticule frame
  - WAC 2678 (Chaophraya River, ENR 6-7)   - Geographic graticule frame
  - WAC 2738 (Chang Island, ENR 6-13)      - WGS84 LCC (12°40'N, 15°20'N)
  - WAC 2799 (Gulf of Thailand, ENR 6-9)   - Geographic graticule frame

Each sheet is cropped inside its inner map neatline (stripping outer borders, margins,
and legends) and warped into RGBA WEBP tiles (z5..z10) with transparent background
outside the 5-sheet coverage.

Usage:
  python3 tools/wac_tiles.py out.pmtiles [--dir local_pdfs/] [--zmin 5] [--zmax 10]
"""
import argparse
import datetime as dt
import io
import math
import os
import re
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pymupdf
from PIL import Image, ImageFilter
from pmtiles.tile import Compression, TileType, zxy_to_tileid
from pmtiles.writer import Writer
from scipy.ndimage import map_coordinates, spline_filter

Image.MAX_IMAGE_PIXELS = None

SITE = "https://aip.caat.or.th/"
REFERENCE_AIRAC = dt.date(2026, 11, 26)
SHEET_IDS = ("2617", "2738", "2799", "2678", "2677")  # painter's order (bottom -> top)

# WGS84 ellipsoid constants
A_WGS = 6378137.0
F_WGS = 1.0 / 298.257223563
E_WGS = math.sqrt(2.0 * F_WGS - F_WGS ** 2)


def lcc_xy(lon_deg, lat_deg, phi1_deg, phi2_deg, lon0_deg=100.0):
    """WGS84 Lambert Conformal Conic (Easting, Northing) in meters."""
    def m_fn(phi):
        s = math.sin(phi)
        return math.cos(phi) / math.sqrt(1.0 - E_WGS ** 2 * s ** 2)

    def t_fn(phi):
        s = E_WGS * math.sin(phi)
        return math.tan(math.pi / 4.0 - phi / 2.0) / ((1.0 - s) / (1.0 + s)) ** (E_WGS / 2.0)

    p1, p2 = math.radians(phi1_deg), math.radians(phi2_deg)
    n = (math.log(m_fn(p1)) - math.log(m_fn(p2))) / (math.log(t_fn(p1)) - math.log(t_fn(p2)))
    F = m_fn(p1) / (n * (t_fn(p1) ** n))
    lon = np.radians(np.asarray(lon_deg, float))
    lat = np.radians(np.asarray(lat_deg, float))
    s = E_WGS * np.sin(lat)
    t = np.tan(math.pi / 4.0 - lat / 2.0) / ((1.0 - s) / (1.0 + s)) ** (E_WGS / 2.0)
    rho = A_WGS * F * (t ** n)
    theta = n * (lon - math.radians(lon0_deg))
    return rho * np.sin(theta), -rho * np.cos(theta)


def fit_lcc_conformal(gcps, phi1_deg, phi2_deg):
    """Fit 4-parameter conformal similarity transform from WGS84 LCC (m) -> 200-DPI px."""
    rows, rhs = [], []
    for lon, lat, px, py in gcps:
        E, N = lcc_xy(lon, lat, phi1_deg, phi2_deg)
        rows.append([E, -N, 1.0, 0.0])
        rhs.append(px)
        rows.append([-N, -E, 0.0, 1.0])
        rhs.append(py)
    a, b, tx, ty = np.linalg.lstsq(np.array(rows, float), np.array(rhs, float), rcond=None)[0]

    def forward(lon, lat):
        E, N = lcc_xy(lon, lat, phi1_deg, phi2_deg)
        return a * E - b * N + tx, -b * E - a * N + ty

    return forward


def linear_graticule(lon0, x0, dx, lat0, y0, dy):
    """Linear graticule mapping (lon, lat) -> 200-DPI px verified on border ticks & ARPs."""
    def forward(lon, lat):
        lon_a = np.asarray(lon, float)
        lat_a = np.asarray(lat, float)
        return x0 + (lon_a - lon0) * dx, y0 + (lat0 - lat_a) * dy

    return forward


# Sheet definitions calibrated at 200 DPI visual page coordinates:
#   neatline: inner map rectangle (fx0, fy0, fx1, fy1) trimmed 2 px inside black border stroke
#   dpi: render resolution sized for crisp z11 / Retina display
#   sharpen: mild unsharp mask for pre-rasterized sheets (vector sheets 2617/2738 render sharp natively)
#   fn: (lon, lat) -> (x_200, y_200)
SHEET_SPECS = {
    "2617": {
        "neatline": (622.0, 347.0, 1870.0, 1199.0),
        "dpi": 850,
        "sharpen": False,
        "fn": fit_lcc_conformal([
            (102.7836, 16.4666, 723.46, 1085.24),   # VTUK Khon Kaen
            (102.7883, 17.3864, 724.71, 896.65),    # VTUD Udon Thani
            (103.7736, 16.1167, 918.79, 1157.49),   # VTUV Roi Et
            (104.1186, 17.1950, 987.29, 935.24),    # VTUI Sakon Nakhon
            (104.6431, 17.3839, 1090.12, 897.07),   # VTUW Nakhon Phanom
        ], 16.0 + 40.0 / 60.0, 19.0 + 20.0 / 60.0),
    },
    "2738": {
        "neatline": (622.0, 344.0, 1870.0, 1196.0),
        "dpi": 850,
        "sharpen": False,
        "fn": fit_lcc_conformal([
            (102.3200, 12.2753, 644.76, 1088.40),   # VTBO Trat
            (103.2512, 15.2268, 823.43, 482.32),    # VTUO Buri Ram
            (104.8703, 15.2513, 1144.26, 470.32),   # VTUU Ubon Ratchathani
        ], 12.0 + 40.0 / 60.0, 15.0 + 20.0 / 60.0),
    },
    "2799": {
        "neatline": (272.0, 172.0, 2068.0, 1398.0),
        "dpi": 560,
        "sharpen": True,
        "fn": linear_graticule(97.0, 294.30, 283.90, 12.0, 239.80, 283.65),
    },
    "2678": {
        "neatline": (272.0, 172.0, 2068.0, 1398.0),
        "dpi": 560,
        "sharpen": True,
        "fn": linear_graticule(96.0, 294.65, 283.80, 16.0, 239.80, 283.58),
    },
    "2677": {
        "neatline": (272.0, 172.0, 2067.0, 1398.0),
        "dpi": 560,
        "sharpen": True,
        "fn": linear_graticule(96.0, 294.65, 283.78, 20.0, 239.00, 283.68),
    },
}


def fetch_bytes(url, timeout=90):
    req = urllib.request.Request(url, headers={"User-Agent": "AirNavFlow-WACBuilder/1.0"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except Exception:
            if attempt == 3:
                raise
            time.sleep(2 ** attempt)


def parse_enr6_wac_links(html_text, page_url):
    """Extract {sheet_id: pdf_url} for all 5 WAC sheets from VT-ENR-6-en-GB.html."""
    found = {}
    for row in re.findall(r"<tr\b[^>]*>(.*?)</tr>", html_text, flags=re.I | re.S):
        m_sheet = re.search(r"WAC[\s\-–]*(2617|2677|2678|2738|2799)\b", row, re.I)
        m_href = re.search(r'href="([^"]+\.pdf)"', row, re.I)
        if m_sheet and m_href:
            url = urllib.parse.urljoin(page_url, m_href.group(1))
            parsed = urllib.parse.urlparse(url)
            if parsed.hostname != "aip.caat.or.th" or "/graphics/" not in parsed.path:
                raise ValueError(f"Unexpected WAC PDF URL: {url}")
            found[m_sheet.group(1)] = url
    return found


def candidate_airac_dates(repo_root=None):
    dates = []
    if repo_root:
        airac_file = Path(repo_root) / "CoWork" / "AIP" / "AIRAC.txt"
        if airac_file.is_file():
            txt = airac_file.read_text(encoding="utf-8").strip()
            if re.match(r"^\d{4}-\d{2}-\d{2}$", txt):
                dates.append(txt)
    today = dt.datetime.now(dt.timezone.utc).date()
    n = (today - REFERENCE_AIRAC).days // 28
    for step in (n, n - 1, n + 1):
        d = (REFERENCE_AIRAC + dt.timedelta(days=28 * step)).isoformat()
        if d not in dates:
            dates.append(d)
    return dates


def load_sheet_pdfs(local_dir=None, repo_root=None):
    """Return {sheet_id: pdf_bytes} from local_dir or official CAAT eAIP."""
    if local_dir:
        d = Path(local_dir)
        out = {}
        for sid in SHEET_IDS:
            candidates = [d / f"wac{sid}.pdf", d / f"WAC-{sid}.pdf", d / f"{sid}.pdf"]
            hit = next((p for p in candidates if p.is_file()), None)
            if not hit:
                raise FileNotFoundError(f"Missing WAC {sid} PDF in {d}")
            out[sid] = hit.read_bytes()
        return out, "local"

    last_err = None
    for cycle in candidate_airac_dates(repo_root):
        enr6_url = f"{SITE}{cycle}-AIRAC/html/eAIP/VT-ENR-6-en-GB.html"
        try:
            html = fetch_bytes(enr6_url, timeout=45).decode("utf-8", errors="replace")
            links = parse_enr6_wac_links(html, enr6_url)
            if set(SHEET_IDS).issubset(links):
                print(f"Discovered all 5 WAC sheets in AIRAC {cycle}", flush=True)
                out = {}
                for sid in SHEET_IDS:
                    data = fetch_bytes(links[sid], timeout=120)
                    if b"%PDF-" not in data[:1024]:
                        raise ValueError(f"Invalid PDF payload for WAC {sid}: {links[sid]}")
                    out[sid] = data
                return out, cycle
        except Exception as exc:
            last_err = exc
    raise RuntimeError(f"Could not download all 5 WAC PDFs from CAAT eAIP: {last_err}")


def merc_tile_lonlat(z, tx, ty, n=256):
    s = (np.arange(n) + 0.5) / n
    X = (tx + s[None, :]) / (2 ** z)
    Y = (ty + s[:, None]) / (2 ** z)
    lon = X * 360.0 - 180.0
    lat = np.degrees(np.arctan(np.sinh(math.pi * (1.0 - 2.0 * Y))))
    return np.broadcast_to(lon, (n, n)), np.broadcast_to(lat, (n, n))


def lonlat_to_tile(lon, lat, z):
    n = 2 ** z
    x = (lon + 180.0) / 360.0 * n
    y = (1.0 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2.0 * n
    return x, y


def prepare_sheets(pdf_bytes_map, dpi_scale=1.0):
    """Render and crop all 5 sheets inside their neatlines."""
    prepared = []
    lon_g, lat_g = np.meshgrid(np.linspace(94.5, 110.0, 621), np.linspace(6.5, 21.5, 601))
    all_lons, all_lats = [], []

    for sid in SHEET_IDS:
        spec = SHEET_SPECS[sid]
        fx0, fy0, fx1, fy1 = spec["neatline"]
        dpi = max(72, int(round(spec["dpi"] * dpi_scale)))
        k = dpi / 200.0
        with pymupdf.open(stream=pdf_bytes_map[sid], filetype="pdf") as doc:
            page = doc[0]
            pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csRGB, alpha=False)
            full = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)

        cx0, cy0 = int(round(fx0 * k)), int(round(fy0 * k))
        cx1, cy1 = int(round(fx1 * k)), int(round(fy1 * k))
        crop = full[cy0:cy1, cx0:cx1].copy()
        del full
        if spec.get("sharpen") and dpi_scale >= 0.5:
            crop = np.asarray(
                Image.fromarray(crop).filter(ImageFilter.UnsharpMask(radius=0.9, percent=100, threshold=4))
            )

        Xg, Yg = spec["fn"](lon_g, lat_g)
        inside = (Xg >= fx0) & (Xg <= fx1) & (Yg >= fy0) & (Yg <= fy1)
        s_w, s_e = float(lon_g[inside].min()), float(lon_g[inside].max())
        s_s, s_n = float(lat_g[inside].min()), float(lat_g[inside].max())
        all_lons.extend([s_w, s_e])
        all_lats.extend([s_s, s_n])
        print(f"WAC {sid}: {crop.shape[1]}x{crop.shape[0]} px @{dpi}dpi, bounds=[{s_w:.2f},{s_s:.2f},{s_e:.2f},{s_n:.2f}]", flush=True)

        prepared.append({
            "id": sid,
            "fn": spec["fn"],
            "fx0": fx0, "fy0": fy0, "fx1": fx1, "fy1": fy1,
            "k": k, "cx0": cx0, "cy0": cy0,
            "base_w": crop.shape[1], "base_h": crop.shape[0],
            "cur": crop,
            "bbox": (s_w - 0.05, s_s - 0.05, s_e + 0.05, s_n + 0.05),
        })

    bounds = (min(all_lons) - 0.02, min(all_lats) - 0.02, max(all_lons) + 0.02, max(all_lats) + 0.02)
    return prepared, bounds


def build_wac_pmtiles(pdf_bytes_map, out_path, zmin=5, zmax=11, quality=88, dpi_scale=1.0, cycle="AIP"):
    sheets, (W_, S_, E_, N_) = prepare_sheets(pdf_bytes_map, dpi_scale=dpi_scale)
    print(f"Mosaic bounds: W={W_:.3f} S={S_:.3f} E={E_:.3f} N={N_:.3f}", flush=True)

    all_tiles = []
    for z in range(zmax, zmin - 1, -1):
        if z < zmax:
            for sh in sheets:
                h, w = sh["cur"].shape[:2]
                im = Image.fromarray(sh["cur"]).resize((max(1, w // 2), max(1, h // 2)), Image.LANCZOS)
                sh["cur"] = np.asarray(im)
        interp_order = 3 if z == zmax else 1
        for sh in sheets:
            chans = [sh["cur"][..., c].astype(np.float32) for c in range(3)]
            sh["chans"] = [spline_filter(c, order=3) for c in chans] if interp_order == 3 else chans
            sh["sx"] = sh["cur"].shape[1] / sh["base_w"]
            sh["sy"] = sh["cur"].shape[0] / sh["base_h"]

        x0, y1 = lonlat_to_tile(W_, S_, z)
        x1, y0 = lonlat_to_tile(E_, N_, z)
        jobs = [(tx, ty) for ty in range(int(y0), int(y1) + 1) for tx in range(int(x0), int(x1) + 1)]

        def render_one(job):
            tx, ty = job
            lon, lat = merc_tile_lonlat(z, tx, ty)
            tlon_min, tlon_max = float(lon[0, 0]), float(lon[0, -1])
            tlat_min, tlat_max = float(lat[-1, 0]), float(lat[0, 0])

            tile = None
            for sh in sheets:
                bw, bs, be, bn = sh["bbox"]
                if tlon_max < bw or tlon_min > be or tlat_max < bs or tlat_min > bn:
                    continue
                X200, Y200 = sh["fn"](lon, lat)
                inside = (X200 >= sh["fx0"]) & (X200 <= sh["fx1"]) & (Y200 >= sh["fy0"]) & (Y200 <= sh["fy1"])
                if not inside.any():
                    continue
                u = (X200 * sh["k"] - sh["cx0"]) * sh["sx"]
                v = (Y200 * sh["k"] - sh["cy0"]) * sh["sy"]
                rgb = np.dstack([
                    map_coordinates(c, [v, u], order=interp_order, mode="nearest", prefilter=False)
                    for c in sh["chans"]
                ])
                if tile is None:
                    tile = np.zeros((256, 256, 4), dtype=np.uint8)
                tile[inside, :3] = np.clip(rgb[inside], 0, 255).astype(np.uint8)
                tile[inside, 3] = 255

            if tile is None or tile[..., 3].max() == 0:
                return None
            buf = io.BytesIO()
            Image.fromarray(tile, "RGBA").save(buf, "WEBP", quality=quality, method=4)
            return zxy_to_tileid(z, tx, ty), buf.getvalue()

        with ThreadPoolExecutor(max_workers=min(8, os.cpu_count() or 4)) as pool:
            level_tiles = [t for t in pool.map(render_one, jobs) if t is not None]
        all_tiles.extend(level_tiles)
        print(f"z{z}: {len(level_tiles)} tiles", flush=True)

    for sh in sheets:
        sh.pop("chans", None)
        sh.pop("cur", None)

    all_tiles.sort(key=lambda t: t[0])
    out_p = Path(out_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    tmp_p = out_p.with_suffix(".pmtiles.tmp")
    with open(tmp_p, "wb") as fo:
        writer = Writer(fo)
        for tid, data in all_tiles:
            writer.write_tile(tid, data)
        writer.finalize(
            {
                "tile_type": TileType.WEBP,
                "tile_compression": Compression.NONE,
                "min_zoom": zmin,
                "max_zoom": zmax,
                "min_lon_e7": int(round(W_ * 1e7)),
                "min_lat_e7": int(round(S_ * 1e7)),
                "max_lon_e7": int(round(E_ * 1e7)),
                "max_lat_e7": int(round(N_ * 1e7)),
                "center_zoom": 6,
                "center_lon_e7": int(round((W_ + E_) / 2.0 * 1e7)),
                "center_lat_e7": int(round((S_ + N_) / 2.0 * 1e7)),
            },
            {
                "name": "WORLD AERONAUTICAL CHART - ICAO 1:1,000,000 (AIP Thailand)",
                "attribution": "AIP Thailand / CAAT (WAC 2617, 2677, 2678, 2738, 2799)",
                "sourceCycle": str(cycle),
            },
        )
    tmp_p.replace(out_p)
    print(f"Wrote {out_p} ({out_p.stat().st_size / 1048576:.1f} MB, {len(all_tiles)} tiles)", flush=True)


def main():
    ap = argparse.ArgumentParser(description="Build stitched Thailand WAC 1:1,000,000 PMTiles")
    ap.add_argument("out", help="Output .pmtiles path")
    ap.add_argument("--dir", help="Optional local folder with wac2617.pdf..wac2799.pdf")
    ap.add_argument("--zmin", type=int, default=5)
    ap.add_argument("--zmax", type=int, default=11)
    ap.add_argument("--quality", type=int, default=88)
    a = ap.parse_args()

    repo_root = Path(__file__).resolve().parent.parent
    pdfs, cycle = load_sheet_pdfs(local_dir=a.dir, repo_root=repo_root)
    build_wac_pmtiles(pdfs, a.out, zmin=a.zmin, zmax=a.zmax, quality=a.quality, cycle=cycle)


if __name__ == "__main__":
    main()
