"""Extract ordered waypoint review rows with exact source-page traceability.
No route authority, segment validation, procedures, or publishable geometry."""
import argparse,json,re
from pathlib import Path
import fitz
p=argparse.ArgumentParser();p.add_argument('source',type=Path);p.add_argument('index',type=Path);p.add_argument('output',type=Path);a=p.parse_args()
d=json.loads(a.index.read_text());items=[];omitted=[]
pat=re.compile(r'(?<!\d)(\d{2})(\d{2})(\d{2}(?:\.\d+)?)\s*N\s*(\d{3})(\d{2})(\d{2}(?:\.\d+)?)\s*E\b',re.I)
def dms(m):
 v=list(map(float,m.groups()))
 if v[0]>90 or v[3]>180 or any(v[i]>=60 for i in (1,2,4,5)):return None
 return [round(v[0]+v[1]/60+v[2]/3600,8),round(v[3]+v[4]/60+v[5]/3600,8)]
for item in d['entries']:
 src=item['source']
 if len(item['routeDesignators'])!=1:
  omitted.append({**item,'reason':'multiple route designators'});continue
 with fitz.open(a.source/src['file']) as doc:
  page=doc[src['page']-1]
  expected=[dms(m) for m in pat.finditer(page.get_text())]
  rows=[]
  for table in page.find_tables().tables:
   data=table.extract()
   if not data or not any('Coordinates' in (c or '') for r in data[:4] for c in r):continue
   for r in data:
    if len(r)<3 or not r[1] or not r[2]:continue
    m=pat.fullmatch(' '.join(r[2].split()))
    if m and dms(m):rows.append({'name':' '.join(r[1].split()),'latLon':dms(m)})
 if len(rows)<2 or [r['latLon'] for r in rows]!=expected:
  omitted.append({**item,'reason':'source/table coordinate sequences disagree or fewer than two rows','pairedRows':len(rows),'textCoordinates':len(expected)});continue
 items.append({**item,'waypoints':rows,'reviewRequired':True})
out={'code':'MM','effectiveDate':'2026-12-24','releaseReady':False,'notForNavigation':True,'routes':items,'omittedRoutes':omitted,'limitations':['Page-local candidate sequences only; not a validated connectivity graph. Route remarks, availability and vertical limits not consolidated. Independent check against official ENR and NOTAM required.']}
a.output.write_text(json.dumps(out,indent=2,ensure_ascii=False)+'\n')
print(len(items),len(omitted),sum(len(i['waypoints']) for i in items))
