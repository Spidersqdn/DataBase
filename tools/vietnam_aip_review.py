"""Create review-only VN AIP candidates from the owner's selected AIRAC 05/26.
No publication, chart download or release approval is performed here.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import urljoin, urldefrag
from urllib.request import Request, urlopen
from bs4 import BeautifulSoup

BASE = "https://aim.vatm.vn/images/stories/vnaic.vn/SanPhamDichVu/AIPVietNam/AIP/2026-12-24-AIRAC/"
EFFECTIVE = "2026-12-24"
MENU = BASE + "html/eAIP/VV-menu-en-GB.html"
COVER = BASE + "html/VV-cover-en-GB.html"
AIRPORT_IDS = set("VVBM VVCA VVCI VVCM VVCR VVCS VVCT VVDB VVDH VVDL VVDN VVNB VVPB VVPC VVPK VVPQ VVRG VVTH VVTS VVTX VVVD VVVH".split())
PAIR = r"(\d{6}(?:\.\d+)?N)\s*[-–—]?\s*(\d{7}(?:\.\d+)?E)"
AREA = re.compile(r"^(VV[PRD]\d+)\b")
LIMIT = r"(?:UNL|GND|SFC|Unspecified|To be specified|FL\s*\d+|\d+(?:\.\d+)?\s*(?:M|FT)(?:\s*(?:AGL|AMSL|MSL))?)"

def clean(el):
    return " ".join(el.get_text(" ", strip=True).split())

def parse(raw):
    soup = BeautifulSoup(raw, "html.parser")
    # The eAIP browser hides these historical amendment rows when "Show
    # Amendments" is unchecked. They are not current published data.
    for el in soup.select("del, script, style, .Deleted, .deleted, .sdParams, .AmdtDeletedAIRAC, .AmdtDeletedNon-AIRAC"):
        if el.parent is not None:
            el.decompose()
    return soup

def dms(v):
    match = re.fullmatch(r"(\d{2,3})(\d{2})(\d{2}(?:\.\d+)?)([NE])", v)
    if not match:
        raise ValueError("Invalid DMS")
    deg, minutes, seconds = map(float, match.groups()[:3])
    if minutes >= 60 or seconds >= 60 or deg > (90 if v.endswith("N") else 180):
        raise ValueError("Invalid DMS range")
    return round(deg + minutes / 60 + seconds / 3600, 8)

def pairs(s):
    return [[dms(a), dms(b)] for a, b in re.findall(PAIR, s)]

def rows(section):
    for row in section.select("tr"):
        yield [clean(c) for c in row.find_all(["td", "th"], recursive=False)]

def geometry(s):
    points = pairs(s)
    start = re.search(PAIR, s)
    if not start:
        raise ValueError("No direct coordinate pairs")
    circle = re.search(r"A circle,\s*(\d+(?:\.\d+)?)\s*(KM|NM)\s*radius,\s*centred at\s*", s, re.I)
    if circle and len(points) == 1 and not s[start.end():].strip(" .;"):
        radius = float(circle[1]) / (1.852 if circle[2].upper() == "KM" else 1)
        if not radius > 0:
            raise ValueError("Invalid radius")
        return dict(shape="circle", lat=points[0][0], lng=points[0][1], radiusNM=round(radius, 6))
    tail = s[start.start():]
    if not re.fullmatch(PAIR + r"(?:\s*[-–—]\s*" + PAIR + r")+\s*\.?", tail):
        raise ValueError("Compound or unsupported boundary")
    if len(points) < 4 or points[0] != points[-1] or len(set(map(tuple, points[:-1]))) < 3:
        raise ValueError("Unclosed or degenerate polygon")
    return dict(shape="polygon", points=points[:-1])

def parse_airspace(soup, url):
    section = soup.find(id="ENR-5.1")
    if section is None:
        raise ValueError("Missing ENR 5.1")
    inventory, candidates = [], []
    for c in rows(section):
        if not c or not AREA.match(c[0]):
            continue
        zid = AREA.match(c[0])[1]
        row = dict(id=zid, type=zid[2], sourceUrl=url, reviewRequired=True)
        if len(c) != 3:
            row["issue"] = "Unexpected cell count"
        else:
            row.update(lateralText=c[0], verticalText=c[1], remarks=c[2])
            try:
                g = geometry(c[0])
                lim = re.fullmatch(rf"({LIMIT})\s+({LIMIT})", c[1], re.I)
                if not lim:
                    raise ValueError("Vertical limits require review")
                candidates.append(dict(id=zid, type=zid[2], limits=f"{lim[1]} / {lim[2]}",
                    color={"P":"#ff1a1a","R":"#ff944d","D":"#ffcc00"}[zid[2]],
                    activity="Consult current AIP/SUP/NOTAM", **g))
                row["geometryCandidate"] = True
            except ValueError as e:
                row["issue"] = str(e)
        inventory.append(row)
    if len(inventory) != 74 or len({r["id"] for r in inventory}) != 74:
        raise ValueError(f"Expected 74 unique ENR 5.1 rows, got {len(inventory)}")
    return inventory, candidates

def airport(soup, icao, label, url):
    section = soup.find(id=icao+"-AD-2.2")
    if section is None:
        raise ValueError("AD 2.2 section missing")
    arp, elev = [], None
    for c in rows(section):
        if len(c) < 3:
            continue
        if c[0] == "1" and "ARP" in c[1]:
            arp = pairs(c[2])
        if c[0] == "3" and "Elevation" in c[1]:
            m = re.match(r"(-?\d+(?:\.\d+)?)\s*(M|FT)\b", c[2])
            if m:
                elev = round(float(m[1]) / (0.3048 if m[2] == "M" else 1))
    if len(arp) != 1 or elev is None:
        raise ValueError("Unique ARP and elevation unavailable")
    lat, lng = arp[0]
    region, sep, name = label.partition("/")
    return dict(icao=icao, name=name if sep else label, region=region if sep else "",
                lat=lat, lng=lng, elevationFt=elev, sourceUrl=url+"#"+icao+"-AD-2.2")

def charts(soup, section_id, url, group):
    section = soup.find(id=section_id)
    if section is None:
        raise ValueError("Chart section missing: " + section_id)
    out = []
    for a in section.select("a[href]"):
        dst = urldefrag(urljoin(url, a["href"]))[0]
        if dst.startswith(BASE+"graphics/") or dst.startswith(BASE+"pdf/"):
            row = a.find_parent("tr")
            cells = [clean(c) for c in row.find_all("td", recursive=False)] if row else []
            out.append(dict(group=group, page=clean(a), title=cells[0] if cells else "",
                            url=dst, sourceUrl=url+"#"+section_id))
    return out

def dump(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")

def build(output):
    output.mkdir(parents=True, exist_ok=False)
    provenance = []
    def fetch(url):
        if not url.startswith(BASE):
            raise ValueError("Unexpected source origin")
        with urlopen(Request(url, headers={"User-Agent":"AirNavFlow AIP review"}), timeout=50) as r:
            if not r.geturl().startswith(BASE):
                raise ValueError("Unexpected redirect")
            raw = r.read(16*1024*1024+1)
        if len(raw) > 16*1024*1024:
            raise ValueError("Source page too large")
        provenance.append(dict(url=url, bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest()))
        return parse(raw)
    report = dict(code="VN", effectiveDate=EFFECTIVE, amendment="05/26",
                  releaseReady=False, notForNavigation=True, status="incomplete",
                  sources=provenance, errors=[])
    try:
        cover = clean(fetch(COVER))
        if "24 DEC 2026" not in cover or "05/26" not in cover:
            raise ValueError("Wrong AIRAC cover")
        menu = fetch(MENU)
        ap_links = {}
        enr_links = {}
        for a in menu.select("a[id][href]"):
            aid = a["id"]
            url = urldefrag(urljoin(MENU, a["href"]))[0]
            if re.fullmatch(r"AD-2\.VV[A-Z]{2}", aid):
                ap_links[aid[-4:]] = (clean(a)[5:], url)
            if aid in ("ENR-5.1", "ENR-6", "ENR-2.1", "ENR-2.2", "AD-1.3"):
                enr_links[aid] = url
        if set(ap_links) != AIRPORT_IDS:
            raise ValueError("AD 2 inventory differs from observed 22-airport list")
        if set(enr_links) != {"ENR-5.1", "ENR-6", "ENR-2.1", "ENR-2.2", "AD-1.3"}:
            raise ValueError("Required TOC entries missing")
        dump(output/"source-catalogue.json", dict(airports=ap_links, sections=enr_links))
        inv, candidates = parse_airspace(fetch(enr_links["ENR-5.1"]), enr_links["ENR-5.1"])
        dump(output/"airspace.inventory.json", inv)
        dump(output/"airspace.candidate.json", dict(reviewRequired=True, airspace=candidates))
        report.update(airspaceRows=len(inv), geometryCandidates=len(candidates))
        aps, chart_links = [], []
        for icao, (label, url) in sorted(ap_links.items()):
            try:
                page = fetch(url)
                aps.append(airport(page, icao, label, url))
                chart_links.extend(charts(page, icao+"-AD-2.24", url, icao))
            except Exception as e:
                report["errors"].append(f"{icao}: {e}")
        for name in ("ENR-2.1", "ENR-2.2", "AD-1.3"):
            page=fetch(enr_links[name])
            if not page.find(id=name):
                report["errors"].append(f"{name}: section absent")
        chart_links.extend(charts(fetch(enr_links["ENR-6"]), "ENR-6", enr_links["ENR-6"], "ENR"))
        dump(output/"airports.candidate.json", dict(reviewRequired=True, airports=aps))
        dump(output/"chart.catalogue.json", dict(reviewRequired=True, charts=chart_links))
        report.update(airports=len(aps), chartLinks=len(chart_links))
        if len(aps)!=22 or report["errors"] or not chart_links:
            raise ValueError("Incomplete candidate extraction")
        report["status"]="candidate-only"
    except Exception as e:
        report["errors"].append(str(e))
        raise
    finally:
        dump(output/"review-report.json", report)
        print(json.dumps({k:v for k,v in report.items() if k!="sources"}, ensure_ascii=False))

if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path)
    build(p.parse_args().output)
