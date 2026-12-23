"""Independent, non-operational cross-checks for VN AIRAC 05/26.
AIP controls all active aeronautical fields. Historical ICAO GIS is used
only for distance comparisons; geoBoundaries ODbL remains a display-only
border candidate with explicit attribution. No external data changes the
active airport or airspace tables.
"""
import argparse,csv,hashlib,io,json,re
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request,urlopen
from pyproj import Geod,CRS,Transformer
from shapely.geometry import Point,Polygon,LineString,shape,mapping
from shapely.ops import transform,unary_union,substring
from shapely import force_2d, make_valid
from shapely.validation import explain_validity
from vietnam_sup_overlay import dms

GEOD=Geod(ellps="WGS84")
OA="https://ourairports.com/data/airports.csv"
LAO="https://www.geoboundaries.org/api/current/gbOpen/LAO/ADM0/"
GIS="https://services5.arcgis.com/62o2qANhRqripAuB/ArcGIS/rest/services/ICAO_Flight_Information_Region/FeatureServer/12/query"
def get(url,limit=60*1024*1024):
    with urlopen(Request(url,headers={"User-Agent":"AirNavFlow source comparison"}),timeout=90) as r:
        raw=r.read(limit+1)
    if len(raw)>limit:raise ValueError("source too large")
    return raw
def read(p):return json.loads(Path(p).read_text())
def write(p,x):p.write_text(json.dumps(x,ensure_ascii=False,indent=2)+"\n")
def sha(b):return hashlib.sha256(b).hexdigest()
def point(a,b):return (dms(b),dms(a))
def projection(lon,lat):
    crs=CRS.from_proj4(f"+proj=aeqd +lat_0={lat} +lon_0={lon} +datum=WGS84 +units=m")
    forward=Transformer.from_crs(4326,crs,always_xy=True).transform
    reverse=Transformer.from_crs(crs,4326,always_xy=True).transform
    return forward,reverse
def ring(lon,lat,r):
    return Polygon([GEOD.fwd(lon,lat,a,r)[:2] for a in range(360)])
def arc(lon,lat,r,a,b):
    return [GEOD.fwd(lon,lat,x,r)[:2] for x in range(a,b+1)]
def feature(i,geom,**props):
    if not geom.is_valid or geom.is_empty:raise ValueError("invalid candidate "+i)
    return dict(type="Feature",geometry=mapping(geom),properties=dict(id=i,reviewOnly=True,notForNavigation=True,**props))
def build(database,refs,out,patch=None):
    out.mkdir(parents=True,exist_ok=False)
    db=read(database);sections=read(refs);aps={a[0]:a for a in db["airports"]["airports"]}
    if db["effectiveDate"]!="2026-12-24" or db["releaseReady"]:raise ValueError("wrong base")
    if patch:
        p=read(patch)
        if p["effectiveDate"]!=db["effectiveDate"] or p["releaseReady"]:raise ValueError("patch status")
        for k,v in p["airportARP"].items():
            aps[k][4:7]=[*v["coordinates"],round(v["elevationM"]/.3048)]
        aps["VVPQ"][6]=p["manualChartVerification"]["VVPQ"]["elevationFt"]
    report=dict(code="VN",effectiveDate="2026-12-24",releaseReady=False,notForNavigation=True,sources={},checks={},errors={})
    features=[]
    # Independent database is public domain, but may be stale and incomplete.
    try:
        raw=get(OA);rows=list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
        by={}
        for row in rows:
            if row["iso_country"]!="VN":continue
            code=row.get("gps_code") or row.get("ident")
            if code:by.setdefault(code,[]).append(row)
        report["sources"]["OurAirports"]=dict(url=OA,sha256=sha(raw),role="independent airport cross-check; not authority for current AIRAC")
        results=[]
        for code,a in sorted(aps.items()):
            matches=by.get(code,[])
            if len(matches)!=1:
                results.append(dict(icao=code,status="missing-or-ambiguous",count=len(matches)));continue
            r=matches[0]
            _,_,distance=GEOD.inv(a[5],a[4],float(r["longitude_deg"]),float(r["latitude_deg"]))
            results.append(dict(icao=code,status="cross-check-only",distanceM=round(distance,1),
                 elevationDifferenceFt=(round(float(r["elevation_ft"])-a[6],1) if r["elevation_ft"] else None),
                 sourceType=r["type"],iata=r["iata_code"]))
        report["checks"]["airports"]=results
    except Exception as ex:report["errors"]["OurAirports"]=str(ex)
    # Historical FIR geometries are not redistributed: only discrepancies.
    firs={}
    try:
        url=GIS+"?"+urlencode(dict(where="ICAOCODE IN ('VVHN','VVHM','VLVT','VDPP') OR UPPER(FIRname) LIKE '%HA NOI%' OR UPPER(FIRname) LIKE '%HANOI%' OR UPPER(FIRname) LIKE '%HO CHI MINH%'",outFields="ICAOCODE,FIRname",returnGeometry="true",outSR=4326,f="geojson"))
        raw=get(url);data=json.loads(raw)
        for f in data["features"]:
            key=f["properties"]["ICAOCODE"]
            name=re.sub(r"[^A-Z]","",str(f["properties"].get("FIRname","")).upper())
            if "HANOI" in name:key="VVHN"
            elif "HOCHIMINH" in name:key="VVHM"
            firs.setdefault(key,[]).append(force_2d(shape(f["geometry"])))
        firs={k:unary_union(v) for k,v in firs.items()}
        report["sources"]["ICAO2020"]=dict(url=GIS,query=url,sha256=sha(raw),edition="2020-12-18",role="historical comparison only; not redistributed")
        for code,row in [("VVHN",sections["ENR-2.1"]["text"].split("HA NOI FIR")[1].split("SECTOR 1")[0]),("VVHM",sections["ENR-2.1"]["text"].split("HO CHI MINH FIR (")[1].split("SECTOR 1")[0])]:
            if code not in firs:
                report["errors"][code]="No matching historical FIR geometry; not independently checked"
                continue
            pts=re.findall(r"(\d{6}N)\s+(\d{7}E)",row)
            results=[]
            for a,b in pts:
                lon,lat=point(a,b);fw,_=projection(lon,lat)
                dst=transform(fw,firs[code].boundary).distance(Point(0,0))
                results.append(dict(published=[a,b],distanceFromHistoricalBoundaryM=round(dst,1)))
            report["checks"][code]=results
    except Exception as ex:report["errors"]["ICAO2020"]=str(ex)
    # Use open geographic data only for explicit approximate border shapes,
    # never present it as a surveyed aviation boundary.
    try:
        mraw=get(LAO);meta=json.loads(mraw)
        url=meta["gjDownloadURL"]
        if not url.startswith(("https://www.geoboundaries.org/","https://raw.githubusercontent.com/","https://github.com/")):raise ValueError("unexpected geometry origin")
        raw=get(url);data=json.loads(raw)
        lao=unary_union([shape(f["geometry"]) for f in data["features"]])
        if not lao.is_valid:raise ValueError("invalid boundary")
        licence=meta["boundaryLicense"]
        report["sources"]["geoBoundariesLAO"]=dict(metadata=LAO,url=url,sha256=sha(raw),metadataSHA256=sha(mraw),boundaryID=meta["boundaryID"],year=meta["boundaryYear"],license=licence,source=meta["boundarySource"],attribution="© OpenStreetMap contributors; via geoBoundaries",role="approximate land border display geometry only")
        # Dong Hoi: geodesic 60-km disk clipped by external Lao land border.
        a=aps["VVDH"];lon,lat=a[5],a[4];fw,rv=projection(lon,lat)
        circle=transform(fw,ring(lon,lat,60000));l=transform(fw,lao);geom=circle.difference(l)
        if not circle.intersects(l):raise ValueError("Dong Hoi border exclusion absent")
        features.append(feature("VVDH CTR approximation",transform(rv,geom),classification="D",verticalText="SFC–2750 M inclusive",source=sections["VVDH-AD-2.17"]["sourceUrl"],boundarySource=url,boundaryLicense=licence,approximate=True))
        report["checks"]["VVDH"]=dict(excludedSqKm=round(circle.intersection(l).area/1e6,3))
        if "VLVT" in firs:
            historic=circle.intersection(transform(fw,firs["VLVT"]))
            report["checks"]["VVDH"]["excludedAreaDifferenceVsHistoricalFIRSqKm"]=round(historic.symmetric_difference(circle.intersection(l)).area/1e6,3)
        # Dien Bien: join published P5 to P1 along shortest adjacent border path.
        pts=[point(a,b) for a,b in [("214103N","1025923E"),("213750N","1031811E"),("213033N","1032428E"),("211808N","1032836E"),("210900N","1032417E"),("205735N","1031203E"),("205735N","1030505E")]]
        a=aps["VVDB"];fw,rv=projection(a[5],a[4]);l=transform(fw,lao)
        bounds=list(l.boundary.geoms) if hasattr(l.boundary,"geoms") else [l.boundary]
        p1,p5=Point(fw(*pts[0])),Point(fw(*pts[-1]))
        b=min(bounds,key=lambda x:x.distance(p1)+x.distance(p5))
        s,t=b.project(p5),b.project(p1);d1,d5=b.distance(p1),b.distance(p5)
        report["checks"]["VVDB"]=dict(p1DistanceM=round(d1,1),p5DistanceM=round(d5,1))
        if max(d1,d5)>2000:raise ValueError("published border endpoints mismatch >2 km")
        # Choose the shorter of the two pathways around the external ring.
        if abs(s-t)<=b.length/2:
            part=substring(b,s,t)
            coords=list(part.coords)
        else:
            if s>t:coords=list(substring(b,s,b.length).coords)+list(substring(b,0,t).coords)
            else:coords=list(substring(b,s,0).coords)+list(substring(b,b.length,t).coords)
        poly=Polygon([fw(*p) for p in pts]+coords)
        # Diagnose microscopic border/endpoint overlaps, but never accept a
        # repaired shape as AIP-quality aviation data. Keep only a separately
        # flagged display approximation if the removed fragments are tiny.
        arp=Point(fw(a[5],a[4]))
        if not poly.is_valid:
            report["checks"]["VVDB"]["topologyIssue"]=explain_validity(poly)
            repaired=make_valid(poly)
            parts=[g for g in getattr(repaired,"geoms",[repaired]) if g.geom_type=="Polygon"]
            hits=[g for g in parts if g.covers(arp)]
            discarded=sum(g.area for g in parts if g not in hits)
            report["checks"]["VVDB"]["discardedAreaSqM"]=round(discarded,1)
            if len(hits)!=1 or discarded>10000:raise ValueError("Dien Bien candidate invalid topology; no trivial repair")
            poly=hits[0]
            report["checks"]["VVDB"]["topologyRepair"]="display approximation only; original source endpoints preserved in report"
        if not poly.covers(arp):raise ValueError("Dien Bien candidate does not cover airport")
        features.append(feature("VVDB CTR approximation",transform(rv,poly),classification="D",verticalText="SFC–FL135",source=sections["VVDB-AD-2.17"]["sourceUrl"],boundarySource=url,boundaryLicense=licence,approximate=True))
    except Exception as ex:report["errors"]["border"]=str(ex)
    # Source-exact geometrical review candidates: preserve vertical limitations.
    pk=sections["VVPK-AD-2.17"];nav=sections["ENR-4.1"]["text"]
    if "R-045" not in pk["text"] or "R-156" not in pk["text"] or "PLEIKU DVOR/DME NIL PLK" not in nav:raise ValueError("Pleiku source changed")
    lon,lat=point("140021.8N","1080127.9E")
    if "140021.8N 1080127.9E" not in sections["VVPK-AD-2.19"]["text"]:raise ValueError("PLK coordinate mismatch")
    wedge=Polygon(arc(lon,lat,50000,45,156)+list(reversed(arc(lon,lat,30000,45,156))))
    fw,rv=projection(lon,lat)
    circ=transform(fw,ring(lon,lat,50000));excluded=transform(fw,wedge);main=circ.difference(excluded)
    features.append(feature("VVPK CTR lateral candidate",transform(rv,main),classification="D",verticalText="SFC–3050 M inclusive; excluded annular sector SFC–FL100 inclusive",source=pk["sourceUrl"],radialDatum="ENR 4.1 PLK DVOR/DME declared NIL variation; radial 045–156",approximate=False,verticalAllocationReview=True))
    features.append(feature("VVPK CTR excluded annular sector",transform(rv,excluded),source=pk["sourceUrl"],verticalText="GND/Water–FL100 inclusive",approximate=False))
    report["checks"]["VVPK"]=dict(excludedSqKm=round(excluded.area/1e6,2),outerRadiusM=50000,innerRadiusM=30000,radialStart=45,radialEnd=156)
    # Da Nang and Phu Bai lateral overlap; keep the overlap distinct from
    # nonoverlap rather than misstate responsibility for all altitudes.
    a,b=sections["VVDN-AD-2.17"],sections["VVPB-AD-2.17"]
    if "1 550 M" not in b["text"] or "60 KM" not in a["text"] or "30 KM" not in b["text"]:raise ValueError("Da Nang/Phu Bai source changed")
    lon,lat=point("160310N","1081154E");ap=aps["VVPB"]
    fw,rv=projection(lon,lat)
    dan=transform(fw,ring(lon,lat,60000));hue=transform(fw,ring(ap[5],ap[4],30000));overlap=dan.intersection(hue)
    for n,p,c,vertical in [("VVDN nonoverlap",dan.difference(hue),"C","SFC–2750 M"),("VVPB nonoverlap",hue.difference(dan),"D","SFC–2150 M"),("VVDN/VVPB overlap",overlap,"UNRESOLVED","AIP overlap vertical limit 1550 M; responsibility allocation retained for review")]:
        features.append(feature(n,transform(rv,p),classification=c,verticalText=vertical,sourceUrls=[a["sourceUrl"],b["sourceUrl"]],approximate=False,verticalAllocationReview=True))
    report["checks"]["VVDN_VVPB"]=dict(overlapSqKm=round(overlap.area/1e6,2),publishedOverlapLimitM=1550)
    write(out/"external-reference.review.json",report)
    write(out/"ats-geometry.crosscheck.geojson",dict(type="FeatureCollection",features=features,releaseReady=False,notForNavigation=True))
    print(json.dumps(dict(errors=report["errors"],sourceCount=len(report["sources"]),geometryCandidates=len(features),airportCrosschecks=len(report["checks"].get("airports",[])),releaseReady=False)))
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("database",type=Path);p.add_argument("refs",type=Path);p.add_argument("out",type=Path);p.add_argument("--patch",type=Path);a=p.parse_args();build(a.database,a.refs,a.out,a.patch)
