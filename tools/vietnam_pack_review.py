"""Assemble a review-only VN database and Garmin payload from pinned source candidates."""
import argparse
import hashlib
import json
import re
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urldefrag
from shapely.geometry import Point, Polygon, shape
from vietnam_aip_review import BASE, EFFECTIVE, AIRPORT_IDS, PAIR, clean, parse, rows, pairs
from vietnam_boundary_review import build as build_boundaries
from build_garmin_pack import convert_database

def dump(path,value):
    path.write_text(json.dumps(value, ensure_ascii=False,indent=2)+"\n",encoding="utf-8")

def read(path):
    return json.loads(path.read_text(encoding="utf-8"))

def get_page(url, hashes):
    url=urldefrag(url)[0]
    if not url.startswith(BASE) or url not in hashes:
        raise ValueError("Unverified AIP page")
    with urlopen(Request(url,headers={"User-Agent":"AirNavFlow AIRAC review"}),timeout=50) as res:
        if not res.geturl().startswith(BASE):
            raise ValueError("Unexpected redirect")
        raw=res.read(16*1024*1024+1)
    if len(raw)>16*1024*1024 or hashlib.sha256(raw).hexdigest()!=hashes[url]:
        raise ValueError("AIP page changed since source intake: "+url)
    return parse(raw)

def table(section, header_pred):
    for t in section.select("table"):
        rr=list(rows(t))
        if rr and any(header_pred(" ".join(row).upper()) for row in rr[:3]):
            return t
    raise ValueError("Expected source table not found")

def expanded_rows(t):
    """Expand rowspan and colspan while preserving the published cells."""
    carry={}
    for row in t.select("tr"):
        values={i:text for i,(text,left) in carry.items()}
        carry={i:(text,left-1) for i,(text,left) in carry.items() if left>1}
        col=0
        for c in row.find_all(["td","th"],recursive=False):
            while col in values:
                col+=1
            text=clean(c)
            rs=int(c.get("rowspan",1)); cs=int(c.get("colspan",1))
            if not 1<=rs<=300 or not 1<=cs<=30:
                raise ValueError("Unexpected table span")
            for j in range(cs):
                if col+j in values:
                    raise ValueError("Conflicting table span")
                values[col+j]=text
                if rs>1:
                    carry[col+j]=(text,rs-1)
            col+=cs
        if values:
            yield [values.get(i,"") for i in range(max(values)+1)]

def get_section(page,icao,num):
    section=page.find(id=icao+"-AD-2."+str(num))
    if section is None:
        raise ValueError(f"Missing AD 2.{num}")
    return section

def reciprocal(r):
    n=int(r[:2])
    return f"{(n+17)%36+1:02d}" + {"L":"R","R":"L","C":"C","":""}[r[2:]]

def runways(section):
    t=table(section, lambda h: "TRUE BRG" in h and "THR COORDINATES" in h)
    data={}
    issues=[]
    for c in expanded_rows(t):
        if not c or not re.fullmatch(r"(?:0[1-9]|[12][0-9]|3[0-6])[LRC]?",c[0]):
            continue
        rid=c[0]
        if len(c)<6:
            issues.append(rid+": short row");continue
        brg=re.fullmatch(r"(\d{1,3}(?:\.\d+)?)\s*[°º]?",c[1])
        dim=re.fullmatch(r"([\d ]+)\s*[xX×]\s*([\d ]+)\s*(?:M)?",c[2])
        coords=re.search(PAIR,c[4])
        if not brg or not dim or not coords or not 0<=float(brg[1])<=360:
            issues.append(rid+": unsupported BRG/dimensions/THR");continue
        try:
            pairs(coords[0])
            length,width=[int(v.replace(" ","")) for v in dim.groups()]
            if not 100<=length<=6000 or not 5<=width<=100:
                raise ValueError("Invalid runway dimensions")
        except ValueError as e:
            issues.append(rid+": "+str(e));continue
        record=(rid,brg[1],f"{length}x{width}",coords[1],coords[2])
        if rid in data and data[rid]!=record:
            issues.append(rid+": conflicting rows")
        data[rid]=record
    result=[]
    used=set()
    for key in sorted(data):
        if key in used:continue
        other=reciprocal(key)
        if other not in data:
            issues.append(key+": unmatched opposite end");continue
        if data[key][2]!=data[other][2]:
            issues.append(key+": reciprocal dimensions differ");continue
        result.extend([data[key],data[other]])
        used.update((key,other))
    if not result:
        issues.append("No usable reciprocal runway ends")
    return result,issues

FREQ=re.compile(r"\b(\d{2,3}(?:\.\d+)?)\s*MHZ\b",re.I)
SERVICE=re.compile(r"^(TWR|GND|APP|ATIS|D-ATIS|DEL|DCL|ACC|FIC|AFIS|RDO|CLD|CTL|GCU)\b",re.I)

def comms(section):
    t=table(section,lambda h:"FREQUENCY" in h and ("SERVICE" in h or "DESIGNATION" in h))
    result={}
    issues=[]
    for c in expanded_rows(t):
        if len(c)<3:continue
        kind=SERVICE.match(c[0])
        vals=FREQ.findall(c[2])
        if not kind:
            if vals:issues.append("Unmapped communication service: "+c[0])
            continue
        key=kind[1].upper()
        if not vals:
            if "NIL" not in c[2].upper():issues.append(key+": frequency needs review")
            continue
        for v in vals:
            # Retain stated MHz value as printed; no emergency/primary inference.
            if not 30<=float(v)<=500:
                issues.append(key+": unexpected frequency");continue
            if v not in result.setdefault(key,[]):
                result[key].append(v)
    return [(k," / ".join(v)) for k,v in result.items()],issues

def navigation(section):
    t=table(section,lambda h:"FREQUENCY" in h and "TYPE OF AID" in h)
    result=[]
    ids=[]
    issues=[]
    for c in expanded_rows(t):
        if len(c)<3:continue
        kind=c[0].upper()
        ident=c[1].upper()
        if not re.fullmatch(r"[A-Z0-9]{1,5}",ident) or ident in ("NIL","ID"):continue
        if "LOC" in kind:key="ILS"
        elif "NDB" in kind:key="NDB"
        elif "DVOR" in kind or "VOR" in kind:key="VOR"
        elif "GP" in kind:key="GP"
        elif "DME" in kind:key="DME"
        else:continue
        hz=re.findall(r"\b\d{2,4}(?:\.\d+)?\s*(?:MHZ|KHZ)(?=\b|CH)",c[2],re.I)
        ch=re.findall(r"(?<![A-Z0-9])CH\s*\d{1,3}[XY]\b|(?<=MHZ)CH\s*\d{1,3}[XY]\b",c[2],re.I)
        if not hz and not ch:
            issues.append(key+" "+ident+": frequency/channel needs review");continue
        entry=(key," / ".join(hz+ch)+" ["+ident+"]")
        if entry not in result:result.append(entry)
        if key=="GP" and "DME" in kind and ch:
            dme=("DME"," / ".join(ch)+" ["+ident+"]")
            if dme not in result:result.append(dme)
        if ident not in ids:ids.append(ident)
    if ids:result.append(("MORSE"," ".join(ids)))
    return result,issues

def diagnostic(section):
    return [c for c in rows(section) if c]

def ctr_candidates(ats, airports, details):
    """Strict simple-circle ATS candidates, separate from P/R/D and Garmin types."""
    out=[]; omitted={}
    for airport in airports:
        icao=airport[0]
        dat={row[0]:row[2] for row in ats.get(icao,[]) if len(row)==3}
        lateral,vertical,classification=(dat.get(str(i),"") for i in (1,2,3))
        try:
            if re.search(r"except|along|semicircle|responsibility area", lateral+" "+vertical,re.I):
                raise ValueError("Compound boundary or service exception")
            rad=re.search(r"\bradius\s+(\d+(?:\.\d+)?)\s*(KM|NM)\b",lateral,re.I)
            if not rad or not re.search(r"\bcircle\b",lateral,re.I):
                raise ValueError("Not a simple stated circle")
            radius=float(rad[1])/(1.852 if rad[2].upper()=="KM" else 1)
            coords=pairs(lateral)
            centre="AD 2.17"
            if len(coords)==1:
                lat,lon=coords[0]
            elif not coords and re.search(r"\bARP\s*$",lateral,re.I) and not re.search(r"\b(?:VOR|DVOR|NDB|DME)\b",lateral,re.I):
                lat,lon=airport[4:6];centre="AD 2.2 ARP"
            elif not coords:
                ident=re.search(r"(?:D\s*VOR\s*/\s*DME|VOR\s*/\s*DME|NDB)\s*[“\"']?\s*([A-Z]{1,4})\s*[”\"']?\s*$",lateral,re.I)
                if not ident:raise ValueError("Unresolved centre")
                matched=[]
                for row in details[icao].get("AD2.19",[]):
                    if len(row)>4 and row[1].upper()==ident[1].upper() and ("VOR" in row[0].upper() or "NDB" in row[0].upper()):
                        matched.extend(pairs(row[4]))
                if len(matched)!=1:raise ValueError("Ambiguous navaid coordinates")
                lat,lon=matched[0];centre="AD 2.19 "+ident[1]
            else:raise ValueError("Multiple coordinates")
            if not (0<radius<100 and classification in ("C","D")):
                raise ValueError("Unexpected radius / class")
            if not re.search(r"\b(?:SFC|GND)\b",vertical,re.I):
                raise ValueError("Vertical lower limit not explicitly stated")
            if not re.search(r"\b(?:FL\s*\d+|[\d ]+\s*M)\b",vertical,re.I):
                raise ValueError("Vertical upper limit not explicitly stated")
            out.append(dict(id=icao+" CTR",type="CTR",classification=classification,shape="circle",lat=lat,lng=lon,radiusNM=round(radius,6),verticalText=vertical,lateralText=lateral,centreSource=centre,sourceUrl=details[icao]["sourceUrl"].split("#")[0]+"#"+icao+"-AD-2.17",reviewRequired=True))
        except ValueError as e:omitted[icao]=str(e)
    return out,omitted

def assemble(source,out):
    out.mkdir(parents=True,exist_ok=False)
    src=read(source/"review-report.json")
    if src.get("status")!="candidate-only" or src.get("effectiveDate")!=EFFECTIVE:
        raise ValueError("Source intake is incomplete")
    report=dict(code="VN",effectiveDate=EFFECTIVE,releaseReady=False,notForNavigation=True,
                status="review-only",warnings=[],airportDetails={},omittedAirspace=[])
    catalog=read(source/"source-catalogue.json")
    hashes={x["url"]:x["sha256"] for x in src["sources"]}
    ap=read(source/"airports.candidate.json")["airports"]
    raw=read(source/"airspace.inventory.json")
    zone_list=read(source/"airspace.candidate.json")["airspace"]
    try:
        build_boundaries(out/"boundary")
        provinces=read(out/"boundary/provinces.candidate.geojson")
        if len(provinces["features"])!=34:raise ValueError("Expected 34 provinces")
        geoms=[(f["properties"]["name"],shape(f["geometry"])) for f in provinces["features"]]
        for name,g in geoms:
            if not g.is_valid:report["warnings"].append("ADM1 invalid topology: "+name)
        airports=[];ad=[];rwy=[];details={};ats={}
        for a in sorted(ap,key=lambda x:x["icao"]):
            icao=a["icao"]
            lon,lat=a["lng"],a["lat"]
            match=[name for name,g in geoms if g.covers(Point(lon,lat))]
            province=match[0] if len(match)==1 else ""
            if not province:report["warnings"].append(icao+": ARP not uniquely covered by ADM1")
            airports.append([icao,"",a["name"],province,lat,lon,a["elevationFt"],""])
            rec=dict(sourceUrl=a["sourceUrl"],issues=[])
            try:
                page=get_page(a["sourceUrl"],hashes)
                for n,fn in [(12,runways),(18,comms),(19,navigation)]:
                    section=get_section(page,icao,n)
                    rec[f"AD2.{n}"]=diagnostic(section)
                    try:
                        v,issues=fn(section)
                        if n==12:rwy.extend(" | ".join((icao,*row)) for row in v)
                        else:ad.extend(" | ".join((icao,*row)) for row in v)
                        rec[f"converted{n}"]=len(v)
                        rec["issues"].extend(f"AD2.{n}: "+i for i in issues)
                    except ValueError as e:
                        rec["issues"].append(f"AD2.{n}: "+str(e))
                ats[icao]=diagnostic(get_section(page,icao,17))
            except Exception as e:
                rec["issues"].append(str(e))
            details[icao]=rec
            report["airportDetails"][icao]={k:v for k,v in rec.items() if not k.startswith("AD2.")}
        if {a[0] for a in airports}!=AIRPORT_IDS:raise ValueError("Airport count/schema changed")
        for key in ("ENR-2.1","ENR-2.2"):
            page=get_page(catalog["sections"][key],hashes)
            section=page.find(id=key)
            if section is None:raise ValueError("Missing ATS section "+key)
            ats[key]=diagnostic(section)
        dump(out/"airport-detail.review.json",details)
        dump(out/"ats-airspace.inventory.json",ats)
        ctr,ctr_omitted=ctr_candidates(ats,airports,details)
        dump(out/"ats-airspace.candidate.json",dict(reviewRequired=True,releaseReady=False,garminSupported=False,airspace=ctr,omitted=ctr_omitted))
        report.update(ctrCandidates=len(ctr),ctrOmitted=ctr_omitted,atsScope="Simple AD 2.17 circles only; ENR 2.1 and compound boundaries remain raw inventory")
        valid=[]
        for z in zone_list:
            if z["shape"]=="polygon":
                poly=Polygon([(p[1],p[0]) for p in z["points"]])
                if not poly.is_valid or poly.area<=0:
                    report["warnings"].append(z["id"]+": polygon topology invalid")
                    continue
            elif z["shape"]!="circle" or z["radiusNM"]<=0:
                report["warnings"].append(z["id"]+": invalid shape")
                continue
            valid.append({**z,"reviewRequired":True})
        missing=sorted({z["id"] for z in raw}-{z["id"] for z in valid})
        report["omittedAirspace"]=missing
        # Ship the complete source roster alongside candidate geometries. A missing
        # geometry is not the same as an absent or inactive airspace.
        dump(out/"airspace-source.review.json",dict(
            code="VN",effectiveDate=EFFECTIVE,notForNavigation=True,releaseReady=False,
            prdInventory=raw,atsInventory=ats,
            missingGeometry=dict(prd=missing,ctr=ctr_omitted),
            coverage=dict(prdTotal=len(raw),prdGeometry=len(valid),
                          ctrTotal=len(airports),ctrGeometry=len(ctr),
                          atsEnrouteGeometryComplete=False)))
        report["geometryCoverage"]=dict(prd=len(valid),prdTotal=len(raw),
                                         ctr=len(ctr),ctrTotal=len(airports),
                                         atsEnrouteGeometryComplete=False)
        db=dict(code="VN",name="ANF-Vietnam",effectiveDate=EFFECTIVE,amendment="05/26",
            releaseReady=False,notForNavigation=True,reviewRequired=True,airspaceComplete=False,
            omittedAirspace=missing,provinces=provinces,airports=dict(airports=airports,ad="\n".join(ad),rwy="\n".join(rwy)),airspace=dict(airspace=valid))
        dump(out/"database.review.json",db)
        watch=convert_database(db,date_str=EFFECTIVE)
        watch.update(notForNavigation=True,releaseReady=False,airspaceComplete=False,omittedAirspace=missing)
        if len(watch["ap"])!=len(airports) or len(watch["as"])!=len(valid):raise ValueError("Garmin conversion lost records")
        dump(out/"garmin.review.json",watch)
        report.update(provinces=len(geoms),airports=len(airports),rwyEnds=len(rwy),adRows=len(ad),prdValidTopology=len(valid),prdTotal=len(raw),garminAirports=len(watch["ap"]),garminAirspaces=len(watch["as"]))
    except Exception as e:
        report["status"]="blocked";report["warnings"].append(str(e));raise
    finally:
        dump(out/"pack.review.json",report)
        print(json.dumps({k:v for k,v in report.items() if k!="airportDetails"},ensure_ascii=False))

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source",type=Path)
    p.add_argument("output",type=Path)
    args=p.parse_args()
    assemble(args.source,args.output)
