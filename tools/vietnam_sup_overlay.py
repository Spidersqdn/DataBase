"""Source-pinned airport/ATS patch for selected VATM supplements. Review only."""
import argparse, hashlib, json, re
from pathlib import Path
import fitz

TARGET="2026-12-24"
def load(p): return json.loads(Path(p).read_text())
def save(p,d): Path(p).write_text(json.dumps(d,ensure_ascii=False,indent=2)+"\n")
def norm(s): return re.sub(r"[^A-Z0-9.]","",s.upper())
def dms(s):
    m=re.fullmatch(r"(\d{2,3})(\d{2})(\d{2}(?:\.\d+)?)([NE])",s)
    if not m:raise ValueError(s)
    d,mi,se=map(float,m.groups()[:3])
    if not (mi<60 and se<60 and d <= (90 if m[4]=="N" else 180)):raise ValueError(s)
    return round(d+mi/60+se/3600,8)
def coords(p):return [dms(x) for x in p]
def build(src, manifest, database, ats, ats_source, out):
    out.mkdir(parents=True,exist_ok=False)
    meta=load(manifest)
    if meta["targetDate"]!=TARGET or meta["releaseReady"]:raise ValueError("wrong manifest")
    entries={x["id"]:x for x in meta["records"]}
    sources={}
    def page(s,p,values):
        sid=s if "/" in s else s+"/26";e=entries[sid];f=src/(sid.replace("/","-")+".pdf")
        if e["listingStatus"]!="listed-valid" or e["coverEffectiveDate"]>TARGET:raise ValueError("invalid source status")
        if s not in sources:
            if hashlib.sha256(f.read_bytes()).hexdigest()!=e["sha256"]:raise ValueError("source changed "+s)
            sources[s]=dict(url=e["pdf"],sha256=e["sha256"],effective=e["coverEffectiveDate"])
        with fitz.open(f) as doc:
            text=norm(doc[p-1].get_text())
            missing=[v for v in values if norm(v) not in text]
            if missing:raise ValueError(f"{s} p{p} missing {missing}")
    def ref(s,p):return entries[s if "/" in s else s+"/26"]["pdf"]+f"#page={p}"
    cmarp=("091038N","1051130E")
    cmrwy=[("09","091.55","2400x45","091038.84N","1051051.12E"),("27","271.54","2400x45","091036.73N","1051209.71E")]
    pqrwy=[("10L","095.71","3300x45","101027.95N","1035847.24E"),("28R","275.71","3300x45","101017.26N","1040035.12E")]
    page("64",1,[*cmarp,"3 M/36","24 DEC 2026"])
    for s,p,rr in [("64",4,cmrwy),("70",15,pqrwy)]:
        for rid,brg,dim,lat,lon in rr:page(s,p,[rid,brg,dim,lat,lon])
    page("64",6,["ICM","329.300","108.900","CMA","112.200"])
    page("65",1,["Withdrawal of Ca Mau NDB","QL","26 NOV 2026","W18"])
    page("70",1,["10R/28L","Estimated until 2359 on 9 JUN 2027","13 DEC 2026"])
    page("71",1,["temporarily suspended","10R/28L","13 DEC 2026"])
    page("50",2,["Replace item VVPQ AD 2.17","120.375","119.575","2 500 FT","1 500 FT","FL 155"])
    page("41",1,["10 KM (5 NM)","except prohibited area VVP2","Van Don DVOR/DME","126.525","124.825","600 M"])
    page("41",2,["Cat Bi CTR and Van Don CTR: Class D"])
    cm=[("093024N","1045222E"),("092958N","1052951E"),("090521N","1053129E"),("085100N","1052000E"),("085112N","1050121E"),("085820N","1045402E")]
    pq=[("101340N","1035152E"),("101205N","1040754E"),("100654N","1040723E"),("100829N","1035121E")]
    page("65",2,[v for pair in cm for v in pair]+["6 500 FT","2300 - 1100","Airspace classification D"])
    page("50",2,[v for pair in pq for v in pair]+["2 500 FT","Airspace classification D"])
    ts=[("104401N","1063258E"),("104945N","1064809E"),("105426N","1064620E"),("104842N","1063109E")]
    page("27/25",1,[v for pair in ts for v in pair]+["Tan Son Nhat CTR","2 500 FT","Airspace classification C"])
    db=load(database); a=load(ats); refs=load(ats_source)
    if db["effectiveDate"]!=TARGET or db["releaseReady"] or len(db["airports"]["airports"])!=22:raise ValueError("base mismatch")
    aps=db["airports"]; by={x[0]:x for x in aps["airports"]}
    by["VVCM"][4:7]=[*coords(cmarp),round(3/.3048)]
    # SUP 71/26 pp 24,26,27,29: all four printed ILS charts agree on AD elevation.
    by["VVPQ"][6]=27
    oldrwy=aps["rwy"].splitlines()
    removed=[r for r in oldrwy if r.split(" | ")[0] in ("VVCM","VVPQ")]
    if len(removed)!=4:raise ValueError("unexpected base runway count")
    aps["rwy"]="\n".join(sorted([r for r in oldrwy if r not in removed]+[" | ".join((i,*r)) for i,rr in [("VVCM",cmrwy),("VVPQ",pqrwy)] for r in rr]))
    oldad=aps["ad"].splitlines()
    withheld=[r for r in oldad if r.startswith(("VVCM | NDB","VVCM | MORSE","VVPQ | ILS","VVPQ | DME","VVPQ | MORSE","VVCI | APP","VVVD | APP","VVPQ | APP"))]
    newad=["VVCM | VOR | 112.200 MHZ [CMA]","VVCM | ILS | 108.900 MHZ [ICM]","VVCM | GP | 329.300 MHZ [ICM]","VVCM | MORSE | CMA ICM","VVCI | APP | 126.525 / 124.825 / 121.500","VVVD | APP | 126.525 / 124.825 / 121.500","VVPQ | APP | 120.375 / 119.575 / 121.500","VVPQ | ILS | 110.700 MHZ [IQC]","VVPQ | GP | 330.200 MHZ [IQC]","VVPQ | DME | CH 44X [IQC]","VVPQ | ILS | 109.500 MHZ [IQU]","VVPQ | GP | 332.600 MHZ [IQU]","VVPQ | DME | CH 32X [IQU]","VVPQ | MORSE | PQU IQC IQU"]
    aps["ad"]="\n".join(sorted([r for r in oldad if r not in withheld]+newad))
    def poly(i,pts,vertical,s,p,hours,classification="D"):
        points=[coords(v) for v in pts]
        # Source geometry preserved without simplification.
        if len(set(map(tuple,points)))!=len(points):raise ValueError("duplicate vertices")
        return dict(id=i,type="CTR",classification=classification,shape="polygon",points=points,verticalText=vertical,activationHours=hours,sourceUrl=ref(s,p),reviewRequired=True)
    replacements=[poly("VVCM CTR",cm,"GND/water–6500 FT inclusive","65",2,"2300–1100"),poly("VVPQ CTR",pq,"GND/water–2500 FT inclusive","50",2,"H24"),poly("VVTS CTR",ts,"GND/water–2500 FT inclusive","27/25",1,"H24","C")]
    vdo=("210423.9N","1072323.8E")
    if not all(n in refs["VVVD-AD-2.19"]["text"] for n in vdo):raise ValueError("VDO source mismatch")
    replacements.append(dict(id="VVVD CTR",type="CTR",classification="D",shape="circle",lat=dms(vdo[0]),lng=dms(vdo[1]),radiusNM=10000/1852,verticalText="GND/water–600 M AMSL",sourceUrl=ref("41",1),centreSource=refs["VVVD-AD-2.19"]["sourceUrl"],publishedRadiusText="10 KM (5 NM)",reviewRequired=True))
    # Preserve VVP2 subtraction as an explicit compound definition rather than
    # silently representing the complete circle as the CTR.
    vvp2=next(x for x in db["airspace"]["airspace"] if x["id"]=="VVP2")
    catbi=dict(id="VVCI CTR",type="CTR",classification="D",shape="circle-minus-polygon",lat=by["VVCI"][4],lng=by["VVCI"][5],radiusM=10000,excludedAirspace=vvp2,verticalText="GND/water–600 M AMSL",sourceUrl=ref("41",1),publishedRadiusText="10 KM (5 NM)",reviewRequired=True)
    replaced={x["id"] for x in replacements}|{"VVCI CTR"}
    a["airspace"]=[x for x in a["airspace"] if x["id"] not in replaced]+replacements
    # Shape schema does not support the compound exclusion; keep it separate.
    a["compoundCandidates"]=[catbi]
    for key in ("VVCM","VVPQ","VVVD","VVTS"):a["omitted"].pop(key,None)
    a["omitted"]["VVCI"]="SUP 41/26 compound circle-minus-VVP2; not in simple shape schema"
    a["reviewRequired"]=True;a["releaseReady"]=False;a["notForNavigation"]=True
    a["supersededBaseIds"]=sorted(replaced)
    a["unresolvedTMA"]=["VVPQ: exact HCM/Phnom Penh FIR segment and CTR exclusion","VVCI/VVVD: tangent geometry excluding Noi Bai TMA"]
    patch=dict(code="VN",effectiveDate=TARGET,releaseReady=False,notForNavigation=True,applicabilityVerified=False,sources=sources,
        airportARP={"VVCM":{"coordinates":coords(cmarp),"elevationM":3,"source":ref("64",1)}},
        manualChartVerification={"VVPQ":{"elevationFt":27,"RWY10L":{"locMHz":110.7,"gpMHz":330.2,"dmeChannel":"44X","identifier":"IQC","sourcePages":[ref("71",24),ref("71",26)]},"RWY28R":{"locMHz":109.5,"gpMHz":332.6,"dmeChannel":"32X","identifier":"IQU","sourcePages":[ref("71",27),ref("71",29)]},"method":"Independent visual transcription across Y and Z charts, original SUP 71 SHA256 pinned; not a positional antenna survey."}},
        replacementRunways={"VVCM":cmrwy,"VVPQ":pqrwy},withdrawnBaseRunwayRows=removed,
        runwayClosure={"VVPQ":{"closed":["10R","28L"],"estimatedUntilUTC":"2027-06-09T23:59:00Z","source":ref("70",1),"associatedProceduresSuspended":True}},
        withheldADRows=withheld,newADRows=newad,replacementCTR=replacements,compoundCTR=catbi,
        pending=["Confirm VVPQ new ARP and radio aid antenna coordinates if required; procedure chart frequencies verified and replaced","Confirm AIP SUP date-specific applicability (NOTAM ingestion excluded by owner)","Complete missing ATS/PRD geometries","Publish corrected charts and enroute","Exclude VVLT SUP 61/26 and 62/26 (listed-invalid)"])
    db["supplementReview"]=patch
    db["releaseReady"]=False;db["notForNavigation"]=True
    save(out/"database-sup.review.json",db);save(out/"ats-sup.review.json",a);save(out/"sup-overlay.review.json",patch)
    print(json.dumps(dict(airports=len(by),runwayEnds=len(aps["rwy"].splitlines()),adRows=len(aps["ad"].splitlines()),ctrSimple=len(a["airspace"]),ctrCompound=1,releaseReady=False)))
if __name__=="__main__":
 p=argparse.ArgumentParser();p.add_argument("src",type=Path);p.add_argument("manifest",type=Path);p.add_argument("database",type=Path);p.add_argument("ats",type=Path);p.add_argument("ats_source",type=Path);p.add_argument("out",type=Path);x=p.parse_args();build(x.src,x.manifest,x.database,x.ats,x.ats_source,x.out)
