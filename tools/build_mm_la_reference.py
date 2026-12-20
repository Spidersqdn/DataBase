"""Build a geographic-only MM/LA reference, never a flight database."""
import argparse
import json
import tempfile
from pathlib import Path
from country_review import build, write_json
from shapely.geometry import shape, mapping

COUNTS = {"MM": 15, "LA": 18}
MAX_BYTES = 16 * 1024 * 1024

def assemble(code, geo, checklist, metadata):
    if code not in COUNTS or checklist.get("code") != code or checklist.get("provinceCount") != COUNTS[code]:
        raise ValueError("Wrong country or reference count")
    features = []
    for f in geo["features"]:
        g = shape(f["geometry"])
        if g.is_empty or not g.is_valid or g.geom_type not in ("Polygon", "MultiPolygon"):
            raise ValueError("Invalid source province")
        # Display-only simplification; do not use for legal or aviation boundaries.
        g = g.simplify(0.001, preserve_topology=True)
        if g.is_empty or not g.is_valid:
            raise ValueError("Invalid simplified geometry")
        features.append({"type": "Feature", "properties": {"name": f["properties"]["name"]}, "geometry": mapping(g)})
    if len(features) != COUNTS[code] or len({f["properties"]["name"] for f in features}) != COUNTS[code]:
        raise ValueError("Unexpected province identities")
    # Civil scheduled airport names/codes only; no coordinates or operational attributes.
    names = [{"name": a["name"], "icao": a["icao"], "officialConfirmation": "pending"}
             for a in checklist["airportReview"]]
    return {"format": "AirNavFlow geographic reference", "code": code, "notForNavigation": True,
            "releaseReady": False, "source": {"boundaryYear": checklist["boundaryYear"],
            "boundaryLicense": checklist["boundaryLicense"], "boundarySource": metadata["boundarySource"],
            "datasetUrl": metadata["datasetUrl"], "licenseUrl": metadata.get("licenseUrl"),
            "sourceHashes": checklist["sources"], "airportSource": "OurAirports (public domain, community reference)"},
            "provinces": {"type": "FeatureCollection", "features": features},
            "airportNamesReference": names, "missing": ["Current aviation database", "Airspace", "Enroute", "Airport charts"],
            "note": "Geographic reference only; airport list is incomplete and not independently confirmed. Not for navigation."}

def generate(code, output):
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp) / "review"
        build(code, folder)
        load = lambda f: json.loads((folder / f).read_text(encoding="utf-8"))
        data = assemble(code, load("provinces.candidate.geojson"), load("geographic-review-checklist.json"),
                        load("boundary-source.json"))
        raw = (json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)+"\n").encode("utf-8")
        if len(raw) >= MAX_BYTES:
            raise ValueError("Reference exceeds 16 MiB")
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(raw)
        print(json.dumps({"code": code, "provinces": len(data["provinces"]["features"]),
                          "airportNamesReference": len(data["airportNamesReference"]), "bytes": len(raw)}))

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("country", choices=COUNTS)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    generate(args.country, args.output)
