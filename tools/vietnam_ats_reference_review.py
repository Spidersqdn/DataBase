"""Archive current ENR references and detect ambiguous named fixes. Review only."""
import argparse
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import urljoin, urldefrag
from urllib.request import Request, urlopen

SECTIONS = {"ENR-2.1", "ENR-2.2", *(f"ENR-3.{n}" for n in range(1,7)),
            *(f"ENR-4.{n}" for n in range(1,6)), *(f"ENR-5.{n}" for n in range(1,7))}
REFERENCES = {
    "VVR19": ["W1", "R468", "AC", "BU", "TSH", "PNH", "BIEN HOA"],
    "VVCI": ["KIEN AN"], "VVDB": ["BEKLI", "GUPET"],
    "VVDH": ["LAO"], "VVDN": ["DAN", "PHU BAI"],
    "VVPB": ["DA NANG"], "VVPK": ["PLK"],
    "VVPQ": ["NUMDI", "OSOTA", "TIHAN", "HOTUN", "GCU"],
}
BLOCKERS = {
    "VVR19": "Airway offsets, authoritative Bien Hoa runway reference and arc construction require review.",
    "VVCI": "Kien An CTA exclusion and lower vertical limit require definition.",
    "VVDB": "Closing segment along Vietnam-Laos border requires authoritative boundary.",
    "VVDH": "Laos airspace exclusion requires authoritative boundary.",
    "VVDN": "Da Nang/Phu Bai overlapping responsibility requires validated vertical allocation.",
    "VVPB": "Da Nang/Phu Bai overlapping responsibility requires validated vertical allocation.",
    "VVPK": "Radial sector exclusion requires radial datum and separate vertical layers.",
    "VVPQ": "Named fixes, semicircle and GCU responsibility exclusion require validated definition.",
}

def coordinate_registry(table, coordinate_pairs, source):
    """ENR 4.4 published name-code / coordinates columns only."""
    registry = {}
    for row in table:
        if len(row) < 2 or not re.fullmatch(r"[A-Z]{5}", row[0]):
            continue
        points = coordinate_pairs(row[1])
        if len(points) != 1:
            continue
        entry = dict(coordinates=points[0], coordinateText=row[1], routes=row[2] if len(row)>2 else "",
                     sourceUrl=source)
        entries = registry.setdefault(row[0], [])
        if entry not in entries:
            entries.append(entry)
    return registry

def airport_fix_registry(table, coordinate_pairs, source):
    """AD 2.22 numbered local fix rows; airport-scoped, not global fixes."""
    registry = {}
    for row in table:
        if len(row) < 3 or not row[0].isdigit() or not re.fullmatch(r"(?=[A-Z0-9 ()/-]{2,24}$)(?=.*[A-Z])[A-Z0-9 ()/-]+", row[1]):
            continue
        points = coordinate_pairs(row[2])
        if len(points) != 1:
            continue
        entry = dict(coordinates=points[0], coordinateText=row[2], sourceUrl=source,
                     role="runway-threshold" if len(row)>3 and row[3].upper() in ("THR","DTHR") else "local-reference")
        entries = registry.setdefault(row[1], [])
        if entry not in entries:
            entries.append(entry)
    return registry

def reference_status(registry, names):
    out = {}
    for name in names:
        found = registry.get(name, [])
        count = len({tuple(x["coordinates"]) for x in found})
        out[name] = dict(status="unique" if count==1 else "ambiguous" if count else "not-in-reviewed-fix-registry",
                         entries=found)
    return out

def phuquoc_lateral_candidate(raw_sections, fix_status, coordinate_pairs):
    """Geodesic lateral outline only. Surface GCU exclusion stays explicit."""
    from pyproj import Geod
    import math
    from shapely.geometry import Polygon
    sec=raw_sections["VVPQ-AD-2.17"]
    arp=raw_sections["VVPQ-AD-2.2"]
    gcu=raw_sections["VVPQ-AD-2.20"]
    if not re.search(r"aircraft stands to holding points",gcu["text"],re.I):
        raise ValueError("GCU scope not confirmed by current AD2.20")
    if not all(fix_status[n]["status"]=="unique" for n in ("NUMDI","OSOTA","TIHAN","HOTUN")):
        raise ValueError("Named Phu Quoc reference conflict")
    lateral=next(r[2] for r in sec["rows"] if len(r)==3 and r[0]=="1")
    vertical=next(r[2] for r in sec["rows"] if len(r)==3 and r[0]=="2")
    if not re.search(r"NUMDI\s*-\s*OSOTA\s*-\s*TIHAN\s*-\s*HOTUN",lateral) or not re.search(r"radius\s+40\s*KM",lateral,re.I):
        raise ValueError("Unexpected Phu Quoc CTR route or arc")
    direct=coordinate_pairs(re.split(r"\(Portion",lateral,flags=re.I)[0])
    if len(direct)!=3 or direct[0]!=direct[-1]:
        raise ValueError("Unexpected direct boundary points")
    centre=[p for r in arp["rows"] if len(r)==3 and r[0]=="1" and "ARP" in r[1] for p in coordinate_pairs(r[2])]
    if len(centre)!=1:
        raise ValueError("Phu Quoc ARP not unique")
    clat,clon=centre[0]
    pts={k:fix_status[k]["entries"][0]["coordinates"] for k in ("NUMDI","OSOTA","TIHAN","HOTUN")}
    start,mid,end=pts["TIHAN"],pts["HOTUN"],direct[0]
    geod=Geod(ellps="WGS84")
    angle=[]; residual=[]
    for lat,lon in (start,mid,end):
        bearing,_,distance=geod.inv(clon,clat,lon,lat)
        angle.append(bearing%360)
        residual.append(distance-40000)
    if max(map(abs,residual))>50:
        raise ValueError("Published arc point outside 50m consistency check")
    a,b,c=angle
    clockwise=(b-a)%360+(c-b)%360
    anticlockwise=(a-b)%360+(b-c)%360
    direction=1 if abs(clockwise-180)<abs(anticlockwise-180) else -1
    sweep=clockwise if direction==1 else anticlockwise
    if abs(sweep-180)>3:
        raise ValueError("Published arc inconsistent with semicircle")
    ring=[direct[0],direct[1],pts["NUMDI"],pts["OSOTA"],start]
    for first,last,endpoint in ((a,b,mid),(b,c,end)):
        span=((last-first)*direction)%360
        steps=max(1,math.ceil(span/2))
        for i in range(1,steps):
            lon,lat,_=geod.fwd(clon,clat,first+direction*span*i/steps,40000)
            ring.append([round(lat,8),round(lon,8)])
        ring.append(endpoint)
    poly=Polygon([(lon,lat) for lat,lon in ring])
    if not poly.is_valid or poly.area<=0:
        raise ValueError("Invalid Phu Quoc lateral outline topology")
    return dict(id="VVPQ CTR",classification="D",shape="polygon",points=ring[:-1],
                lateralOnly=True,releaseReady=False,notForNavigation=True,
                groundControlExclusion="Current AD 2.20: ground responsibility from aircraft stands to runway holding points; exact surface footprint not represented.",
                sourceUrls=[sec["sourceUrl"],arp["sourceUrl"],gcu["sourceUrl"],raw_sections["VVPQ-AD-2.22"]["sourceUrl"],raw_sections["ENR-4.4"]["sourceUrl"]],
                lateralText=lateral,verticalText=vertical,arcRadiusM=40000,
                arcPointResidualM=[round(r,3) for r in residual],arcSweepDeg=round(sweep,5))

def build(output):
    from vietnam_aip_review import BASE, COVER, MENU, EFFECTIVE, AIRPORT_IDS, clean, parse, rows, pairs
    output.mkdir(parents=True, exist_ok=False)
    provenance = []
    def fetch(url):
        if not url.startswith(BASE):
            raise ValueError("Unexpected origin")
        with urlopen(Request(url, headers={"User-Agent":"AirNavFlow AIP review"}),timeout=50) as r:
            if not r.geturl().startswith(BASE):
                raise ValueError("Unexpected redirect")
            raw = r.read(16*1024*1024+1)
        if len(raw)>16*1024*1024:
            raise ValueError("Oversized source")
        provenance.append(dict(url=url,bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest()))
        return parse(raw)
    def dump(name,data):
        (output/name).write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    if "24 DEC 2026" not in clean(fetch(COVER)):
        raise ValueError("Wrong effective date")
    menu=fetch(MENU)
    links={a["id"]:urldefrag(urljoin(MENU,a["href"]))[0]
           for a in menu.select("a[id][href]")}
    missing=SECTIONS-links.keys()
    if missing:
        raise ValueError(f"Missing ENR menu entries: {sorted(missing)}")
    airports={k[-4:]:v for k,v in links.items() if re.fullmatch(r"AD-2\.VV[A-Z]{2}",k)}
    if set(airports)!=AIRPORT_IDS:
        raise ValueError("Unexpected AD2 inventory")
    raw_sections={}
    def capture(page, section_id, url):
        section=page.find(id=section_id)
        if section is None:
            raise ValueError("Missing section " + section_id)
        full=clean(section)
        if not full:
            raise ValueError("Empty section " + section_id)
        raw_sections[section_id]=dict(sourceUrl=url+"#"+section_id,text=full,rows=list(rows(section)))
    for name in sorted(SECTIONS):
        capture(fetch(links[name]),name,links[name])
    for icao,url in sorted(airports.items()):
        page=fetch(url)
        for sec in ("2.17","2.19","2.22"):
            capture(page,icao+"-AD-"+sec,url)
        if icao=="VVPQ":
            for sec in ("2.2","2.20"):
                capture(page,icao+"-AD-"+sec,url)
    enr44=raw_sections["ENR-4.4"]
    registry=coordinate_registry(enr44["rows"],pairs,enr44["sourceUrl"])
    if not {"NUMDI","OSOTA"} <= registry.keys():
        raise ValueError("Expected ENR 4.4 fixes missing")
    # Mentions are evidence for an analyst, never an automatically resolved boundary.
    unresolved={}
    for zone,tokens in REFERENCES.items():
        evidence={}
        for token in tokens:
            rx=re.compile(r"(?<![A-Z0-9])"+re.escape(token)+r"(?![A-Z0-9])",re.I)
            matching=[]
            for sec,record in raw_sections.items():
                for row in record["rows"]:
                    if rx.search(" ".join(row)):
                        matching.append(dict(section=sec,sourceUrl=record["sourceUrl"],row=row))
            evidence[token]=matching
        unresolved[zone]=dict(status="unresolved",reason=BLOCKERS[zone],referenceMentions=evidence)
    local = {icao: airport_fix_registry(raw_sections[icao+"-AD-2.22"]["rows"],pairs,
                                       raw_sections[icao+"-AD-2.22"]["sourceUrl"])
             for icao in sorted(airports)}
    combined = {name:registry.get(name,[])+local["VVPQ"].get(name,[])
                for name in REFERENCES["VVPQ"][:-1]}
    fix_status=reference_status(combined,REFERENCES["VVPQ"][:-1])
    dump("airport-local-fixes.review.json",dict(reviewRequired=True,airports=local))
    try:
        lateral=phuquoc_lateral_candidate(raw_sections,fix_status,pairs)
    except ValueError as exc:
        lateral=dict(releaseReady=False,notForNavigation=True,issue=str(exc))
    dump("phuquoc-lateral.review.json",lateral)
    dump("ats-source.inventory.json",raw_sections)
    dump("enr44-fixes.review.json",dict(reviewRequired=True,fixes=registry))
    dump("ats-unresolved.review.json",dict(reviewRequired=True,releaseReady=False,areas=unresolved,
                                          phuQuocFixStatus=fix_status))
    report=dict(code="VN",effectiveDate=EFFECTIVE,releaseReady=False,notForNavigation=True,
        enrSections=len(SECTIONS),airportSections=len(raw_sections)-len(SECTIONS),
        fixNames=len(registry),ambiguousFixNames=sum(len({tuple(e["coordinates"]) for e in v})>1 for v in registry.values()),
        localFixNames={icao:len(fixes) for icao,fixes in local.items()},
        sectionRows={k:len(v["rows"]) for k,v in raw_sections.items()},
        phuQuocLateralOutline="points" in lateral,phuQuocArcResidualM=lateral.get("arcPointResidualM"),phuQuocLateralIssue=lateral.get("issue"),
        unresolvedBoundaryIds=list(unresolved),phuQuocFixStatus={k:v["status"] for k,v in fix_status.items()},
        sources=provenance)
    dump("ats-reference-report.json",report)
    print(json.dumps({k:v for k,v in report.items() if k not in ("sources","sectionRows")},ensure_ascii=False))

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path)
    build(p.parse_args().output)
