"""Recover coordinate-table ATS lateral references from official source charts.

Review evidence only: sector exclusions, altitude allocation and applicability
must still be adjudicated; chart-derived records are never published as active
airspace. GeoJSON coordinates are longitude, latitude.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path

import fitz
from pyproj import Geod
from shapely.geometry import Polygon

POINT = re.compile(
    r'(?m)^\s*((?:NDB )?[A-Z][A-Z0-9]*|[1-8])\s+'
    r'(\d{1,2})°(\d{1,2})\x27(\d{1,2})"N\s+'
    r'(\d{2,3})°(\d{1,2})\x27(\d{1,2})"E'
)

SECTORS = [
    ("2b", "DN4 SOSPA E04 DN4", "GND/water–FL305; tower exclusions"),
    ("4.2", "D26 TULTU D18 D19 D25 D26", "FL255–FL460"),
    ("5b", "DN4 SOSPA D20 D19 D18 DN7 DN6 E04 DN4", "FL305–FL460"),
    ("5c", "VIMUT D21 D20 SOSPA DN4 VIMUT", "FL265–FL460"),
    ("6a", "E02 E04 DN6 DN7 D18 E03 E02", "GND–FL460; APP/tower exclusions"),
    ("6b", "E04 SOSPA D20 D19 D18 DN7 DN6 E04", "GND–FL305; tower exclusions"),
]

def norm(text):
    return re.sub(r"[^A-Z0-9]", "", text.upper())

def load_chart(directory, index, graphic_id):
    entry, = [c for c in index["charts"] if c["url"].endswith("/" + graphic_id)]
    if entry["status"] != "current-edition-graphic":
        raise ValueError("Current source unavailable: " + graphic_id)
    raw = (directory / entry["file"]).read_bytes()
    if hashlib.sha256(raw).hexdigest() != entry["sha256"]:
        raise ValueError("Chart hash mismatch")
    with fitz.open(stream=raw, filetype="pdf") as doc:
        txt = "\n".join(doc[i-1].get_text() for i in entry["pdfPages"])
    values = {}
    for m in POINT.finditer(txt):
        name = m[1]
        d, mi, s, e, em, es = map(int, m.groups()[1:])
        if max(mi,s,em,es) >= 60:
            raise ValueError("Invalid DMS")
        p = [e + em/60 + es/3600, d + mi/60 + s/3600]
        if name in values and values[name] != p:
            raise ValueError("Ambiguous chart reference: " + name)
        values[name] = p
    return entry, values

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("charts", type=Path)
    p.add_argument("inventory", type=Path)
    a = p.parse_args()
    index = json.loads((a.charts / "index.review.json").read_text(encoding="utf-8"))
    inventory = json.loads(a.inventory.read_text(encoding="utf-8"))
    enr = inventory["ENR-2.1"]
    entry, points = load_chart(a.charts, index, "51902")
    features = []
    geod = Geod(ellps="WGS84")
    for sector, names, levels in SECTORS:
        ids = names.split()
        if norm(names) not in norm(enr["text"]):
            raise ValueError("ENR sequence not found: " + sector)
        ring = [points[n] for n in ids]
        poly = Polygon(ring)
        if ring[0] != ring[-1] or not poly.is_valid or poly.area <= 0:
            raise ValueError("Invalid lateral reference: " + sector)
        area, perimeter = geod.geometry_area_perimeter(poly)
        features.append(dict(type="Feature",
            properties=dict(name="HCM ACC Sector "+sector,
                verticalReference=levels, pointNames=ids, lateralOnly=True,
                releaseReady=False, notForNavigation=True,
                sourceChart=entry["url"], sourceSHA256=entry["sha256"],
                sourceSection=enr["sourceUrl"], areaM2=abs(area), perimeterM=perimeter),
            geometry=dict(type="Polygon", coordinates=[ring])))
    arrivals = {}
    for key in ("130799", "130798"):
        chart, coords = load_chart(a.charts, index, key)
        arrivals[key] = dict(source=chart["url"], sha256=chart["sha256"],
            points={k:v for k,v in coords.items()
                    if re.fullmatch(r"A[1-6]|SUBUP|BISAX", k)})
    result = dict(type="FeatureCollection", code="VN", effectiveDate=index["effectiveDate"],
        releaseReady=False, notForNavigation=True,
        warning="Exact named coordinate references only; exclusions and vertical allocation remain separate.",
        chartPointCount=len(points), namedReferences=points,
        noiBaiArrivalReferences=arrivals, features=features)
    (a.charts/"vn-acc-sector.review.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print(json.dumps(dict(chartPointCount=len(points), sectors=len(features),
        arrivalPointCounts={k:len(v["points"]) for k,v in arrivals.items()},
        releaseReady=False)))

if __name__ == "__main__":
    main()
