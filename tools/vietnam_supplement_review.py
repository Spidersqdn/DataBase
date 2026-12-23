"""Review-only overlay for the official Long Thanh AIRAC supplements 61/26 and 62/26."""
import argparse
import hashlib
import json
import re
from pathlib import Path
from urllib.request import Request, urlopen

import pymupdf
from shapely.geometry import Polygon, Point, shape
from vietnam_aip_review import EFFECTIVE, dms
from build_garmin_pack import convert_database
from vietnam_supplement_inventory import listing

BASE="https://aim.vatm.vn/images/stories/vnaic.vn/SanPhamDichVu/AIP-SUP/17-11/2026/"
SOURCES={
    "61":BASE+"vv-esup-61-26-approvedbycaav.pdf",
    "62":BASE+"vv-esup-62-26-approvedbycaav.pdf",
}
MAX_BYTES=100*1024*1024

# Independently transcribed from official SUP 61/26 printed pages 1, 8–9, 12–14.
# All source values must occur in the retrieved PDF before candidates are emitted.
ARP=("104704N","1070228E")
RWYS=[("05R","054.06","4000x45","104625.89N","1070134.20E"),
      ("23L","234.07","4000x45","104742.29N","1070320.81E")]
CTR=[("104423N","1065423E"),("104019N","1065722E"),("104945N","1071032E"),("105349N","1070733E")]
COMMS=[("ARR","126.075 / 124.475 / 121.500"),("TMC","125.500 / 124.075 / 121.500"),("TWR","118.425 / 124.325 / 121.500")]
NAVAIDS=[("VOR","114.8 MHZ / CH095X [LTH]"),("ILS","111.3 MHZ [IGH]"),("GP","332.3 MHZ [IGH]"),("DME","CH050X [IGH]"),("ILS","108.5 MHZ [ILT]"),("GP","329.9 MHZ [ILT]"),("DME","CH022X [ILT]"),("MORSE","LTH IGH ILT")]

def dump(path,data):
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")

def norm(s):
    return re.sub(r"[^A-Z0-9.]","",s.upper())

def validate_page(doc, page, values):
    content=norm(doc[page-1].get_text())
    missing=[v for v in values if norm(v) not in content]
    if missing:
        raise ValueError(f"SUP 61 page {page} did not verify fields: {missing}")

def retrieve(url,destination):
    if not url.startswith(BASE):raise ValueError("Unexpected source")
    with urlopen(Request(url,headers={"User-Agent":"AirNavFlow AIP supplement review"}),timeout=90) as r:
        if not r.geturl().startswith(BASE):raise ValueError("Unexpected redirect")
        content=r.read(MAX_BYTES+1)
    if len(content)>MAX_BYTES or not content.startswith(b"%PDF"):raise ValueError("Invalid source PDF")
    destination.write_bytes(content)
    with pymupdf.open(destination) as doc:
        if doc.is_encrypted or not len(doc):raise ValueError("Encrypted/empty PDF")
        first=norm(doc[0].get_text())
        if "24DEC2026" not in first or "LONGTHANH" not in first or "VVLT" not in first:
            raise ValueError("Wrong supplement title or cycle")
        # Each page must render; original is kept, no chart copying.
        for page in doc:page.get_pixmap(matrix=pymupdf.Matrix(.4,.4),alpha=False)
        pages=len(doc)
    return dict(url=url,file=destination.name,sha256=hashlib.sha256(content).hexdigest(),bytes=len(content),pages=pages)

def build(out,base_db):
    out.mkdir(parents=True,exist_ok=False)
    live_entries,listing_sha=listing()
    live={e["id"]:e for e in live_entries}
    status={key:live.get(key+"/26",{}).get("status","not-listed") for key in SOURCES}
    applicable=all(v=="listed-valid" for v in status.values())
    records={}
    for key,url in SOURCES.items():
        records[key]=retrieve(url,out/f"VVLT-SUP-{key}-26.pdf")
    with pymupdf.open(out/records["61"]["file"]) as doc:
        validate_page(doc,1,["61/26",*ARP,"60 M","VVLT"])
        validate_page(doc,8,["05R","054.06","4 000 x 45",*RWYS[0][3:]])
        validate_page(doc,9,["23L","234.07","4 000 x 45",*RWYS[1][3:]])
        validate_page(doc,12,[v for p in CTR for v in p]+["2 500 FT","Long Thanh TWR"])
        validate_page(doc,13,[v.strip() for _,freq in COMMS for v in freq.split("/")]+["LTH","114.8","095X"])
        validate_page(doc,14,["IGH","111.3","332.3","050X","ILT","108.5","329.9","022X"])
    with pymupdf.open(out/records["62"]["file"]) as doc:
        validate_page(doc,1,["62/26","VVLT","SID","STAR"])
    centre=[dms(v) for v in ARP]
    verts=[[dms(a),dms(b)] for a,b in CTR]
    poly=Polygon([(lon,lat) for lat,lon in verts])
    if not poly.is_valid or not poly.covers(Point(centre[1],centre[0])):
        raise ValueError("VVLT CTR polygon topology/ARP check failed")
    airport=["VVLT","","LONG THANH INTL","",*centre,round(60/.3048),""]
    overlay=dict(code="VN",effectiveDate=EFFECTIVE,releaseReady=False,notForNavigation=True,
        sourceScope="SUP 61/26 + 62/26 only; full active SUP/NOTAM cross-check pending",sources=records,
        officialListingStatus=status,listingSHA256=listing_sha,applicabilityVerified=False,
        overlayEligible=applicable,
        airport=airport,runways=[" | ".join(("VVLT",*r)) for r in RWYS],
        ad=[" | ".join(("VVLT",k,v)) for k,v in COMMS+NAVAIDS],
        ctr=dict(id="VVLT CTR",type="CTR",classification="C",shape="polygon",points=verts,
                 verticalText="SFC–2500 FT altitude inclusive",sourceUrl=SOURCES["61"]+"#page=12",reviewRequired=True),
        notGarminAirspace=True)
    if base_db and applicable:
        db=json.loads(base_db.read_text(encoding="utf-8"))
        if db.get("effectiveDate")!=EFFECTIVE or db.get("releaseReady") or not db.get("notForNavigation"):
            raise ValueError("Unexpected base database status")
        aps=db["airports"]
        if len(aps["airports"])!=22 or any(a[0]=="VVLT" for a in aps["airports"]):
            raise ValueError("Unexpected base airport list")
        matches=[f["properties"]["name"] for f in db["provinces"]["features"] if shape(f["geometry"]).covers(Point(centre[1],centre[0]))]
        if len(matches)!=1:raise ValueError("VVLT province not uniquely covered")
        airport[3]=matches[0]
        aps["airports"].append(airport)
        aps["airports"].sort(key=lambda a:a[0])
        aps["ad"]+="\n"+"\n".join(overlay["ad"])
        aps["rwy"]+="\n"+"\n".join(overlay["runways"])
        db["supplementReview"]=dict(sources=records,atsCtr=overlay["ctr"],releaseReady=False,notForNavigation=True)
        watch=convert_database(db,date_str=EFFECTIVE)
        watch.update(notForNavigation=True,releaseReady=False,airspaceComplete=False,omittedAirspace=db["omittedAirspace"])
        if len(watch["ap"])!=23 or len(watch["as"])!=73:raise ValueError("Unexpected Garmin counts")
        dump(out/"database-with-vvlt.review.json",db)
        dump(out/"garmin-with-vvlt.review.json",watch)
        overlay["integratedAirportCount"]=23
    dump(out/"vvlt-supplement.review.json",overlay)
    dump(out/"index.review.json",dict(reviewRequired=True,releaseReady=False,applicabilityVerified=False,listedStatus=status,charts=[
        dict(f=s["file"],k="VN/"+s["file"],title="VVLT AIRAC SUP "+n+"/26",aip=True,
             bytes=s["bytes"],pages=s["pages"],labels=[f"SUP {n}/26 p{i}" for i in range(1,s["pages"]+1)],
             geo=[None]*s["pages"],nts=[None]*s["pages"],reviewRequired=True)
        for n,s in records.items()]))
    print(json.dumps(dict(airport="VVLT",effectiveDate=EFFECTIVE,releaseReady=False,
                         integratedAirportCount=overlay.get("integratedAirportCount"),officialListingStatus=status,sources=records),ensure_ascii=False))

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path)
    p.add_argument("--base-db",type=Path)
    a=p.parse_args()
    build(a.output,a.base_db)
