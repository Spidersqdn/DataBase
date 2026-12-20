"""Assemble a human-review checklist from geographic references, not an aviation database."""
from collections import Counter
from shapely.geometry import Point, shape

REQUIRED = {"MM": 15, "LA": 18}

def build_reference(code, provinces, airports, report):
    if code not in REQUIRED or len(provinces["features"]) != REQUIRED[code]:
        raise ValueError("Unexpected province count for reference review")
    geometries = [(f["properties"]["name"], shape(f["geometry"])) for f in provinces["features"]]
    if any(g.is_empty or not g.is_valid for _, g in geometries):
        raise ValueError("Unvalidated provincial geometry")
    if len({name for name, _ in geometries}) != REQUIRED[code]:
        raise ValueError("Duplicate provincial name")
    records = []
    for airport in airports:
        point = Point(airport["longitude"], airport["latitude"])
        hits = sorted(name for name, geom in geometries if geom.covers(point))
        status = "matched" if len(hits) == 1 else "outside" if not hits else "ambiguous"
        records.append({"icao": airport["icao"], "name": airport["name"], "sourceId": airport["sourceId"],
                        "geographicProvinceCandidates": hits, "matchStatus": status,
                        "officialConfirmation": "pending"})
    counts = dict(Counter(r["matchStatus"] for r in records))
    return {"format": "AirNavFlow geographic reference checklist", "code": code,
            "status": "draft-review", "releaseReady": False, "notForNavigation": True,
            "provinceCount": len(geometries), "airportCount": len(records),
            "matches": counts, "airportReview": records,
            "sources": report["sources"], "boundaryLicense": report["boundaryLicense"],
            "boundaryYear": report["boundaryYear"],
            "missing": ["Authoritative current AIP confirmation", "Approved complete aviation database",
                        "Authorized and reviewed enroute", "Authorized and reviewed airport charts"],
            "note": "Geometric province matches are candidates only and do not establish official airport data, airspace, or suitability. Do not import as a flight database."}
