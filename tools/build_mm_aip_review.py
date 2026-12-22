"""Generate non-operational Myanmar staging data from local DCA source PDFs.
Requires PyMuPDF. No raw publications are written to the repository.
"""
import argparse, json, re, math
from pathlib import Path
import fitz
from geometry_qa import valid_ring, sector_geometry

parser=argparse.ArgumentParser()
parser.add_argument("source",type=Path)
parser.add_argument("audit",type=Path)
parser.add_argument("output",type=Path)
args=parser.parse_args()
root=args.source
out=args.output; out.mkdir(parents=True,exist_ok=True)
audit=json.loads(args.audit.read_text())
def write(name,obj):
    (out/name).write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n")
def ref(p,i): return {"file":p.relative_to(root).as_posix(),"page":i+1}
def latest(name):
    paths=[root/'base-section-pdf'/name]
    for year in ('2024','2025','2026'):
        paths += [root/'amdt'/year/name,root/'amdt'/year/name.replace('.pdf','_.pdf')]
    return [p for p in paths if p.exists()][-1]
def points(text):
    # Compact or separated DMS, with strict degree/minute/second bounds.
    t=text.translate(str.maketrans({"′":"'","’":"'","″":'"','°':' '}))
    t=re.sub(r"['\"]"," ",t)
    pat=r"(?<!\d)(\d{2})\s*(\d{2})\s*(\d{2}(?:\.\d+)?)\s*N\s*(\d{3})\s*(\d{2})\s*(\d{2}(?:\.\d+)?)\s*E\b"
    a=[]
    for m in re.finditer(pat,t):
        x=list(map(float,m.groups()))
        if x[1]>=60 or x[2]>=60 or x[4]>=60 or x[5]>=60: continue
        lat=round(x[0]+x[1]/60+x[2]/3600,8); lon=round(x[3]+x[4]/60+x[5]/3600,8)
        if 5<lat<30 and 88<lon<103:a.append([lat,lon])
    return a
def page_match(code,n,p):
    rec=audit['matches'].get(f'AD2.{code}-{n}',{})
    return any(s['file']==p.relative_to(root).as_posix() and s['page']==n for s in rec.get('sources',[]))
base={"code":"MM","name":"ANF-Myanmar","effectiveDate":"2026-12-24","publicationDate":"2026-11-11","source":"Myanmar DCA AIS","sourceUrl":"https://www.ais.gov.mm/eAIP/history-en-GB.html","releaseReady":False,"notForNavigation":True,"status":"future-effective-machine-review"}
aps=[]; provenance=[]; missing=[]
for f in sorted((root/'base-section-pdf').glob('AD-2.VY*.pdf')):
    code=f.stem.split('.')[-1]
    matches=audit['matches'].get(f'AD2.{code}-1',{}).get('sources',[])
    # Prefer latest publication among checklist-matched copies.
    # If checklist missed a row, use the most recent page explicitly containing AD 2.2,
    # keep the separate flag false, and require manual review before release.
    matched=bool(matches)
    if matched:
        chosen=sorted(matches,key=lambda x: (x['file'].startswith('amdt/'),x['file']))[-1]
        p=root/chosen['file']; page=chosen['page']-1
    else:
        options=[f]+sorted((root/'amdt').glob(f'*/{f.stem}_.pdf'))
        candidates=[]
        for source in options:
            with fitz.open(source) as dd:
                for pg in dd:
                    if 'AERODROME GEOGRAPHICAL AND ADMINISTRATIVE DATA' in pg.get_text() and 'ARP coordinates' in pg.get_text():
                        candidates.append((source,pg.number))
        if not candidates:
            missing.append({"icao":code,"reason":"AD 2.2 page unavailable"}); continue
        p,page=candidates[-1]
    with fitz.open(p) as d:
        t=d[page].get_text()
        m=re.search(rf'{code}\s*[—–-]\s*([^\n]+)',t)
        i=t.find('AERODROME GEOGRAPHICAL AND ADMINISTRATIVE DATA')
        s=t[i:i+700] if i>=0 else ''
        pts=points(s.split('Direction and distance')[0])
        elev=re.search(r'\(\s*([\d,.]+)\s*FT\s*\)',s,re.I)
        if not m or len(pts)!=1 or not elev:
            missing.append({"icao":code,"source":ref(p,page),"reason":"ARP/name/elevation requires manual extraction"}); continue
        lat,lon=pts[0]; feet=float(elev[1].replace(',','')); name=m[1].strip()
        aps.append([code,"",name,"",lat,lon,feet,"DCA AD 2.2 — unverified"])
        provenance.append({"icao":code,"source":ref(p,page),"checklistMatch":matched})
# Restricted-area review: only explicit single polygons with exact closing coordinate.
# Complex sectors/arcs, vertical layers and all ambiguous entries stay omitted.
p=latest('ENR-5.1.pdf')
zones=[]; omitted=[]; inventory=[]
with fitz.open(p) as d:
    for pg in d:
        t=pg.get_text()
        if 'Vertical limits' not in t or 'Identification' not in t: continue
        # Only identifier at start of line; avoid introduction examples.
        matches=list(re.finditer(r'(?m)^\s*(VY[PRD]\s*\d+[A-Z]?)\s+([^\n]+)',t))
        for j,m in enumerate(matches):
            ident=re.sub(r"\s+","",m[1]); block=t[m.end():matches[j+1].start() if j+1<len(matches) else len(t)]
            inventory.append({"id":ident,"source":ref(p,pg.number)})
            coords=points(block)
            limits=re.findall(r'(?im)^\s*(FL\s*\d+\s*(?:STD)?|\d[\d,]*\s*FT\s*(?:AMSL|AGL|ALT)?|GND|SFC|UNL)\s*$',block)
            prohibited=re.search(r'\b(?:arc|radius|sector|circle|border|boundary|coast)\b',block,re.I)
            basezone={"id":ident,"type":ident[2],"color":{"P":"#ff1a1a","R":"#ff8800","D":"#e6bc00"}[ident[2]],"limits":" / ".join(x.strip() for x in limits),"activity":"Verify current AIP and NOTAM","desc":"Machine-extracted geometry; not verified."}
            geometry=None
            if len(coords)>=4 and coords[0]==coords[-1] and len(set(map(tuple,coords[:-1])))==len(coords)-1 and len(limits)==2 and not prohibited:
                geometry={"shape":"polygon","points":coords[:-1]}
            # Explicitly bounded coordinate lists need not repeat their first vertex.
            if geometry is None and len(coords)>=3 and len(set(map(tuple,coords)))==len(coords) and len(limits)==2 and not prohibited and re.search(r"bounded by (?:the )?coordinates",block,re.I):
                geometry={"shape":"polygon","points":coords}
            # Single center, exact two true bearings and two radii: annular sector.
            # No implicit center, mixed altitude sectors or cross-page continuation.
            bearings=[float(x) for x in re.findall(r"(\d{1,3}(?:\.\d+)?)\s*°",block)]
            radii=[float(x) for x in re.findall(r"(\d+(?:\.\d+)?)\s*NM\b",block,re.I)]
            if len(coords)==1 and len(limits)==2 and re.search(r"\bsector\b|\barcs?\b",block,re.I) and len(bearings)==2 and 0<=bearings[0]<=360 and 0<=bearings[1]<=360 and len(radii) in [1,2] and all(0<x<=200 for x in radii) and not re.search(r"Sector\s*\d",block,re.I):
                start,end=bearings; sweep=(end-start)%360
                if 0<sweep<360 and (len(radii)==1 or radii[0]<radii[1]):
                    lat,lon=coords[0]; inner=0 if len(radii)==1 else radii[0]; outer=radii[-1]
                    if inner==0:
                        geometry={"shape":"sector","lat":lat,"lng":lon,"radiusNM":outer,"startBearing":start,"endBearing":end}
                    else:
                        def dest(bearing,radius):
                            phi,lam,br=map(math.radians,[lat,lon,bearing]); delta=radius*1852/6371008.8
                            p2=math.asin(math.sin(phi)*math.cos(delta)+math.cos(phi)*math.sin(delta)*math.cos(br))
                            l2=lam+math.atan2(math.sin(br)*math.sin(delta)*math.cos(phi),math.cos(delta)-math.sin(phi)*math.sin(p2))
                            return [round(math.degrees(p2),8),round(math.degrees(l2),8)]
                        n=max(2,math.ceil(sweep/10))
                        values=[start+sweep*k/n for k in range(n+1)]
                        geometry={"shape":"polygon","points":[dest(v,outer) for v in values]+[dest(v,inner) for v in reversed(values)]}
                    basezone["desc"]="Single-sector mathematical approximation; independently verify geometry, limits, and Garmin simplification."
            if geometry and geometry.get("shape")=="polygon" and not valid_ring(geometry["points"]):
                omitted.append({"id":ident,"source":ref(p,pg.number),"reason":"Published vertex order makes a self-intersecting or degenerate polygon; seek clarification, do not reorder silently"})
                continue
            if geometry: zones.append({**basezone,**geometry,"reviewRequired":True,"source":ref(p,pg.number)})
            else: omitted.append({"id":ident,"source":ref(p,pg.number),"reason":"Geometry or vertical limits not unambiguously machine-readable"})
# Identify duplicate IDs; exclude all their polygons to avoid silently losing layers.
from collections import Counter
counts=Counter(x['id'] for x in inventory)
zones=[x for x in zones if counts[x['id']]==1]
for x in inventory:
    if counts[x['id']]>1: omitted.append({**x,"reason":"Multiple source entries require layer review"})
omitted += [{"id":x,"reason":"Not yet consolidated/validated"} for x in ["ENR 2 ATS airspace","ENR 5.2 military exercise/training","AIP SUP / NOTAM"]]
db={**base,"provinces":{"type":"FeatureCollection","features":[]},"airports":{"airports":aps},"airspace":{"airspace":zones},"omittedAirspace":omitted,"airportSourceReview":provenance,"omittedAirports":missing,"limitations":["Do not import as a live pack. No current NOTAM reconciliation, runway/frequency audit, provincial geometry, or chart georeferencing.","Aerodrome list and restricted area geometry are candidate-only. Other airspace deliberately excluded."]}
write("database.review.json",db)
# Index all base graphic files plus amendment chart pages identified by title.
chart=[]
for f in sorted((root/'base-pdf').glob('*.pdf')):
    with fitz.open(f) as d: chart.append({"file":f.relative_to(root).as_posix(),"pages":len(d),"status":"base-graphic-candidate; check supersession"})
for f in sorted((root/'amdt').rglob('*.pdf')):
    if not (f.name.startswith('AD-2.') or f.name.startswith('ENR-')): continue
    with fitz.open(f) as d:
        for pg in d:
            t=pg.get_text()
            if re.search(r'(?i)AERODROME CHART\s*[-–]?\s*ICAO|INSTRUMENT APPROACH CHART\s*[-–]?\s*ICAO|VISUAL APPROACH CHART|STANDARD (?:DEPARTURE|ARRIVAL) CHART|ENROUTE CHART',t):
                chart.append({**ref(f,pg.number),"status":"amendment-chart-title candidate; checklist/visual audit needed"})
for f in sorted((root/'sup').glob('*.pdf')):
    with fitz.open(f) as d: chart.append({"file":f.relative_to(root).as_posix(),"pages":len(d),"status":"supplement candidate; applicability not reconciled"})
write("charts-index.review.json",{**base,"entries":chart,"limitations":["Candidate inventory, not unique current charts. Some image-only charts may be missed. No georeferencing or PMTiles."]})
write("coverage.review.json",{**base,"numericChecklist":{"captured":audit['checklistNumericRowsCaptured'],"matched":audit['matchingNumericRows'],"unmatched":audit['unmatched']},"aerodromes":len(aps),"aerodromesOmitted":len(missing),"aerodromesChecklistMatched":sum(x["checklistMatch"] for x in provenance),"enr51Identifiers":len(counts),"candidateGeometries":len(zones),"chartCandidates":len(chart),"unresolved":["Confirm VYFS SURBUNG (2026 cover announcement) and AD index","Reconcile chart identifiers including scanned pages","Complete ENR geometry and route chart, current SUP/NOTAM, province features","Independent verification and preflight"]})
print("Airports",len(aps),"missing",missing,"polygons",len(zones),"ENR5.1 ids",len(counts),"chart candidates",len(chart))
