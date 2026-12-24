#!/usr/bin/env python3
"""Convert CATS Cambodia ENROUTE CHART - ICAO (Enroute.pdf, Lambert Conformal Conic)
into a Web-Mercator raster enroute.pmtiles for AirNavFlow (white paper kept; metadata
"frame" marks the map frame polygon so AirNavFlow keys out white inside the frame only).

Georeference is extracted directly from the PDF vector meridians (100E..108E) and
parallels (8N..14N) inside the map frame.

Usage:
    python3 tools/build_cambodia_enroute.py <Enroute.pdf> <out/enroute.pmtiles> [--zmin 5] [--zmax 10]
"""
import argparse
import io
import math
import os
import numpy as np
import pymupdf
from PIL import Image
from pmtiles.tile import Compression, TileType, zxy_to_tileid
from pmtiles.writer import Writer
from scipy.ndimage import map_coordinates

Image.MAX_IMAGE_PIXELS = None


def extract_graticule(page):
    """Extract map frame, 5 meridians (100,102,104,106,108E), and 4 parallels (14,12,10,8N)."""
    # Map frame from vector drawings: (252.54, 68.19, 1140.19, 785.72)
    mer_lines = []
    par_lines = []
    frame_candidates = []
    for dr in page.get_drawings():
        r = dr["rect"]
        if 245 <= r.x0 <= 260 and 1135 <= r.x1 <= 1145 and 60 <= r.y0 <= 75 and 780 <= r.y1 <= 795:
            frame_candidates.append((r.x0, r.y0, r.x1, r.y1))
        if r.x0 >= 250 and r.x1 <= 1145 and r.y0 >= 65 and r.y1 <= 790:
            if r.height > 650 and r.width < 100:
                pts = [p for it in dr["items"] if it[0] == "l" for p in (it[1], it[2])]
                if pts:
                    pts.sort(key=lambda p: p.y)
                    mer_lines.append((pts[0].x, pts[0].y, pts[-1].x, pts[-1].y))
            elif r.width > 800 and r.height < 60:
                pts = []
                for it in dr["items"]:
                    if it[0] == "l":
                        pts.extend([it[1], it[2]])
                    elif it[0] == "c":
                        pts.extend([it[1], it[4]])
                if pts:
                    pts.sort(key=lambda p: p.x)
                    par_lines.append((pts[0].x, pts[0].y, pts[-1].x, pts[-1].y))

    # Deduplicate meridians by top x, parallels by left y
    mer_lines.sort(key=lambda m: m[0])
    mers = []
    for m in mer_lines:
        if not mers or abs(m[0] - mers[-1][0]) > 5:
            mers.append(m)
    par_lines.sort(key=lambda p: p[1])
    pars = []
    for p in par_lines:
        if not pars or abs(p[1] - pars[-1][1]) > 5:
            pars.append(p)

    assert len(mers) == 5, f"Expected 5 meridians (100E..108E), got {len(mers)}"
    assert len(pars) == 4, f"Expected 4 parallels (14N..8N), got {len(pars)}"

    FL = min(p[0] for p in pars)
    FR = max(p[2] for p in pars)
    FT = min(m[1] for m in mers)
    FB = max(m[3] for m in mers)
    mer = {lon: {"top": m[0], "bot": m[2]} for lon, m in zip([100, 102, 104, 106, 108], mers)}
    par = {lat: {"L": p[1], "R": p[3]} for lat, p in zip([14, 12, 10, 8], pars)}
    return (FL, FT, FR, FB), mer, par


def fit_lcc(mer, par, frame_pt):
    FL, FT, FR, FB = frame_pt
    lines = {v: (np.array([d["top"], FT]), np.array([d["bot"], FB])) for v, d in mer.items()}
    A, b = [], []
    for p1, p2 in lines.values():
        n = np.array([-(p2 - p1)[1], (p2 - p1)[0]])
        n /= np.linalg.norm(n)
        A.append(n)
        b.append(n @ p1)
    apex = np.linalg.lstsq(np.array(A), np.array(b), rcond=None)[0]
    lons = sorted(lines)
    ang = [math.atan2(lines[v][1][0] - apex[0], lines[v][1][1] - apex[1]) for v in lons]
    th = np.polyfit(lons, ang, 1)
    lats = sorted(par)
    rad = [
        (math.hypot(FL - apex[0], par[v]["L"] - apex[1]) + math.hypot(FR - apex[0], par[v]["R"] - apex[1])) / 2.0
        for v in lats
    ]
    rho = np.polyfit(lats, rad, min(3, len(lats) - 1))
    res = max(abs(np.polyval(rho, a) - r) for a, r in zip(lats, rad))
    print(f"LCC fit: apex={apex.round(1)}, theta/deg={th[0]:.6f}, max_rho_err={res:.3f} pt")
    return apex, th, rho


def merc_tile_latlon(z, x, y, n=256):
    s = (np.arange(n) + 0.5) / n
    X = (x + s[None, :]) / 2**z
    Y = (y + s[:, None]) / 2**z
    lon = X * 360 - 180
    lat = np.degrees(np.arctan(np.sinh(math.pi * (1 - 2 * Y))))
    return np.broadcast_to(lat, (n, n)), np.broadcast_to(lon, (n, n))


def lonlat_to_tile(lon, lat, z):
    n = 2**z
    x = (lon + 180) / 360 * n
    y = (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n
    return x, y


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("out")
    ap.add_argument("--zmin", type=int, default=5)
    ap.add_argument("--zmax", type=int, default=10)
    ap.add_argument("--dpi", type=int, default=0)
    ap.add_argument("--quality", type=int, default=84)
    args = ap.parse_args()

    doc = pymupdf.open(args.pdf)
    page = doc[0]
    frame_pt, mer, par = extract_graticule(page)
    apex, th, rho = fit_lcc(mer, par, frame_pt)

    # Determine render DPI for zmax at ~12N
    ptdeg = abs(par[14]["L"] - par[8]["L"]) / 6.0
    need = (2**args.zmax * 256 / 360.0) / math.cos(math.radians(12.0)) / ptdeg
    dpi = args.dpi or max(200, int(math.ceil(need * 72 * 1.1)))
    print(f"Rendering {args.pdf} at {dpi} DPI...")
    pix = page.get_pixmap(dpi=dpi, alpha=False)
    img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
    k = dpi / 72.0
    fx0, fy0, fx1, fy1 = [int(round(v * k)) for v in frame_pt]
    print(f"Image: {img.size}, frame px: {(fx0, fy0, fx1, fy1)}")

    def chart_px(lat, lon):
        r = np.polyval(rho, lat)
        t = np.polyval(th, lon)
        return (apex[0] + r * np.sin(t)) * k, (apex[1] + r * np.cos(t)) * k

    lat_s = np.linspace(-10, 30, 4001)
    rho_s = np.polyval(rho, lat_s)
    o = np.argsort(rho_s)

    def px_latlon(x, y):
        u = x / k - apex[0]
        v = y / k - apex[1]
        lo = (math.atan2(u, v) - th[1]) / th[0]
        la = float(np.interp(math.hypot(u, v), rho_s[o], lat_s[o]))
        return float(lo), float(la)

    frame = []
    for (xa, ya), (xb, yb) in [
        ((fx0, fy0), (fx1, fy0)),
        ((fx1, fy0), (fx1, fy1)),
        ((fx1, fy1), (fx0, fy1)),
        ((fx0, fy1), (fx0, fy0)),
    ]:
        for t in np.linspace(0, 1, 24, endpoint=False):
            lo, la = px_latlon(xa + (xb - xa) * t, ya + (yb - ya) * t)
            frame.append([round(lo, 5), round(la, 5)])

    rgb = np.asarray(img)
    PH, PW = rgb.shape[:2]
    rgba = np.dstack([rgb, np.full((PH, PW), 255, np.uint8)])
    del img, rgb

    lat_g, lon_g = np.meshgrid(np.linspace(4, 20, 401), np.linspace(95, 113, 451))
    X, Y = chart_px(lat_g, lon_g)
    inside = (X >= 0) & (X <= PW) & (Y >= 0) & (Y <= PH)
    W_, S_, E_, N_ = (
        float(lon_g[inside].min() - 0.1),
        float(lat_g[inside].min() - 0.1),
        float(lon_g[inside].max() + 0.1),
        float(lat_g[inside].max() + 0.1),
    )
    print(f"Bounds: W={W_:.2f}, S={S_:.2f}, E={E_:.2f}, N={N_:.2f}")

    cur = rgba
    tiles = []
    for z in range(args.zmax, args.zmin - 1, -1):
        sc = 2 ** (args.zmax - z)
        if sc > 1:
            h, w = cur.shape[:2]
            cur = np.asarray(Image.fromarray(cur).resize((max(1, w // 2), max(1, h // 2)), Image.LANCZOS))
        f = 1.0 / sc
        chans = [cur[..., c].astype(np.float32) for c in range(4)]
        x0, y1 = lonlat_to_tile(W_, S_, z)
        x1, y0 = lonlat_to_tile(E_, N_, z)
        cnt = 0
        for ty in range(int(y0), int(y1) + 1):
            for tx in range(int(x0), int(x1) + 1):
                lat, lon = merc_tile_latlon(z, tx, ty)
                X, Y = chart_px(lat, lon)
                X = X * f
                Y = Y * f
                if X.max() < 0 or Y.max() < 0 or X.min() > cur.shape[1] or Y.min() > cur.shape[0]:
                    continue
                out = np.dstack([map_coordinates(c, [Y, X], order=1, mode="constant", cval=0) for c in chans])
                if out[..., 3].max() < 8:
                    continue
                b = io.BytesIO()
                Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "RGBA").save(b, "WEBP", quality=args.quality, method=4)
                tiles.append((zxy_to_tileid(z, tx, ty), b.getvalue()))
                cnt += 1
        print(f"  z{z}: {cnt} tiles")

    tiles.sort()
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "wb") as fo:
        w = Writer(fo)
        for tid, data in tiles:
            w.write_tile(tid, data)
        w.finalize(
            {
                "tile_type": TileType.WEBP,
                "tile_compression": Compression.NONE,
                "min_zoom": args.zmin,
                "max_zoom": args.zmax,
                "min_lon_e7": int(W_ * 1e7),
                "min_lat_e7": int(S_ * 1e7),
                "max_lon_e7": int(E_ * 1e7),
                "max_lat_e7": int(N_ * 1e7),
                "center_zoom": 7,
                "center_lon_e7": int(104.9 * 1e7),
                "center_lat_e7": int(12.6 * 1e7),
            },
            {
                "name": "ENROUTE CHART - ICAO (AIP Cambodia)",
                "attribution": "eAIP Kingdom of Cambodia / CATS (AIRAC AMDT 09/25)",
                "frame": frame,
            },
        )
    print(f"Wrote {args.out} ({os.path.getsize(args.out) / 1e6:.2f} MB)")


if __name__ == "__main__":
    main()
