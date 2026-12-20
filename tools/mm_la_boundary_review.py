"""Review licensed civilian administrative boundary references for MM and LA."""
import io
import json
import re
import zipfile
from collections import defaultdict
from pathlib import Path
from shapely.geometry import shape, mapping
from shapely.validation import make_valid, explain_validity
from shapely.ops import unary_union
from country_review import valid_ring
from vietnam_boundary_review import fetch, OPEN_LICENSES

DATASETS = {
    "MM": ("3ac9b527-dff2-4b9f-a16e-476aa821896a", "2024", "Myanmar Information Management Unit; UN OCHA/HDX"),
    "LA": ("9eb6aff1-9e3f-43d3-99a6-f415fe4b4dff", "2019", "UN OCHA/HDX"),
}
MM_NAMES = {"Ayeyarwady", "Bago", "Chin", "Kachin", "Kayah", "Kayin",
            "Magway", "Mandalay", "Mon", "Nay Pyi Taw", "Rakhine", "Sagaing",
            "Shan", "Tanintharyi", "Yangon"}
MM_GROUPS = {"bago east": "Bago", "bago west": "Bago", "east bago": "Bago", "west bago": "Bago",
             "shan east": "Shan", "shan north": "Shan", "shan south": "Shan",
             "east shan": "Shan", "north shan": "Shan", "south shan": "Shan",
             "naypyitaw": "Nay Pyi Taw", "nay pyi taw": "Nay Pyi Taw", "nay pyi taw union territory": "Nay Pyi Taw"}
MM_GROUPS.update({name.casefold(): name for name in MM_NAMES})

def key_name(name):
    return " ".join(re.sub(r"[^a-zA-Z ]", " ", name).casefold().split())

def identity(feature):
    p = {k.lower(): v for k, v in (feature.get("properties") or {}).items()}
    pcode = p.get("adm1_pcode") or p.get("adm1_pcod") or p.get("st_pcode")
    name = p.get("adm1_en") or p.get("adm1_name") or p.get("st")
    if not isinstance(pcode, str) or not pcode.strip() or not isinstance(name, str) or not name.strip():
        raise ValueError("Unknown ADM1 identity schema: " + ", ".join(sorted(p)))
    return pcode.strip(), name.strip()

def normalize(code, data):
    if data.get("type") != "FeatureCollection" or not isinstance(data.get("features"), list):
        raise ValueError("Expected FeatureCollection")
    groups, seen, source_ids = defaultdict(list), set(), defaultdict(list)
    repairs = []
    source_names = []
    for f in data["features"]:
        pcode, name = identity(f)
        source_names.append({"code": pcode, "name": name})
    print("ADM1 source identities: " + json.dumps(source_names, ensure_ascii=False))
    for f in data["features"]:
        pcode, name = identity(f)
        if pcode in seen or f.get("type") != "Feature":
            raise ValueError("Duplicate or malformed ADM1 feature")
        seen.add(pcode)
        if code == "MM":
            k = key_name(name)
            group = MM_GROUPS.get(k) or MM_GROUPS.get(re.sub(r" (state|region)$", "", k))
            if group is None:
                raise ValueError("Unexpected Myanmar source name: " + name)
        else:
            group = name
        g = f.get("geometry") or {}
        polys = [g.get("coordinates")] if g.get("type") == "Polygon" else g.get("coordinates") if g.get("type") == "MultiPolygon" else None
        if not polys or not all(rings and all(valid_ring(r) for r in rings) for rings in polys):
            raise ValueError("Invalid polygon ring: " + pcode)
        geom = shape(g)
        if geom.is_empty:
            raise ValueError("Empty source geometry: " + pcode)
        if not geom.is_valid:
            # CAD/topology defects in source polygon rings must not disappear silently.
            # Keep only polygonal output of GEOS make_valid; reject large source area changes.
            reason = explain_validity(geom).split("[")[0]
            before = geom.area
            fixed = make_valid(geom)
            def polygon_parts(g):
                if g.geom_type == "Polygon":
                    return [g]
                if g.geom_type in ("GeometryCollection", "MultiPolygon"):
                    return [p for item in g.geoms for p in polygon_parts(item)]
                return []
            parts = polygon_parts(fixed)
            corrected = unary_union(parts)
            if corrected.is_empty or not corrected.is_valid or corrected.geom_type not in ("Polygon", "MultiPolygon") or abs(corrected.area - before) > max(before * 1e-4, 1e-10):
                raise ValueError("Topology repair changes area or fails: " + pcode)
            repairs.append({"pcode": pcode, "method": "GEOS make_valid polygonal parts", "reason": reason,
                            "relativeAreaChange": abs(corrected.area - before) / before if before else None})
            geom = corrected
        groups[group].append(geom)
        source_ids[group].append({"pcode": pcode, "name": name})
    if code == "MM":
        if set(groups) != MM_NAMES or len(seen) not in (15, 18):
            raise ValueError("Myanmar requires all 15 regions/states/territory from 15 or 18 source units")
        if len(seen) == 18 and sorted(len(v) for v in groups.values()) != [1]*13 + [2,3]:
            raise ValueError("Unexpected split structure; inspect source record grouping")
        if len(seen) == 18 and (len(groups["Bago"]) != 2 or len(groups["Shan"]) != 3):
            raise ValueError("Unexpected Bago/Shan grouping")
    elif len(groups) != 18 or len(seen) != 18:
        raise ValueError("Laos requires 18 distinct provincial units")
    features = []
    for name, parts in sorted(groups.items()):
        geom = unary_union(parts)
        area = sum(p.area for p in parts)
        if not geom.is_valid or geom.is_empty or geom.geom_type not in ("Polygon", "MultiPolygon") or abs(geom.area - area) > max(area * 1e-5, 1e-10):
            raise ValueError("Boundary union failed or overlaps: " + name)
        features.append({"type": "Feature", "geometry": mapping(geom),
                         "properties": {"name": name, "sourceUnits": source_ids[name]}})
    return {"type": "FeatureCollection", "features": features, "topologyRepairs": repairs}

def read_zip(raw, code):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        members = [i for i in z.infolist() if not i.is_dir() and
                   re.search(r"adm(?:in)?[_ -]?1(?![0-9])", i.filename.lower()) and
                   i.filename.lower().endswith((".json", ".geojson"))]
        if len(members) != 1:
            raise ValueError("Expected one ADM1 member: " + ", ".join(i.filename for i in z.infolist())[:1200])
        if members[0].file_size > 250 * 1024 * 1024:
            raise ValueError("ADM1 member exceeds 250 MiB")
        with z.open(members[0]) as f:
            return normalize(code, json.load(f))

def load_boundaries(code):
    dataset, year, attribution = DATASETS[code]
    raw, metadata_source = fetch("https://data.humdata.org/api/3/action/package_show?id=" + dataset)
    response = json.loads(raw)
    metadata = response.get("result") or {}
    if response.get("success") is not True or metadata.get("id") != dataset or metadata.get("private") is not False:
        raise ValueError("Unexpected or non-public HDX dataset")
    if metadata.get("license_id", "").lower() not in OPEN_LICENSES or not metadata.get("license_title"):
        raise ValueError("HDX licence not explicitly supported: " + str(metadata.get("license_id")))
    choices = [r for r in metadata.get("resources", []) if r.get("name", "").lower().endswith(".geojson.zip")]
    if len(choices) != 1:
        raise ValueError("Expected one licensed GeoJSON ZIP")
    raw, geo_source = fetch(choices[0]["url"])
    result = read_zip(raw, code)
    report = {"boundaryYearRepresented": year, "boundaryLicense": metadata["license_title"],
              "licenseUrl": metadata.get("license_url"), "boundarySource": attribution,
              "datasetUrl": "https://data.humdata.org/dataset/" + dataset,
              "sourceUnits": sum(len(f["properties"]["sourceUnits"]) for f in result["features"]),
              "topologyRepairs": result["topologyRepairs"],
              "aggregation": "Bago/Shan source subdivisions unioned where present; all source identifiers retained" if code == "MM" else "none"}
    print(json.dumps({"code": code, **report, "provinceCandidates": len(result["features"])}, ensure_ascii=False))
    return result, report, metadata_source, geo_source
