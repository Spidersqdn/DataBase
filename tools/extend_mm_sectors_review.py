"""Conservative additional multi-sector review, maintaining distinct vertical layers.
No active database output. Source order and common limits are never silently inferred."""
import argparse,json,re
from pathlib import Path
import fitz
from geometry_qa import sector_geometry
p=argparse.ArgumentParser();p.add_argument('source',type=Path);p.add_argument('database',type=Path);a=p.parse_args()
db=json.loads(a.database.read_text())
f=a.source/'amdt/2025/ENR-5.1.pdf'
# Selected single-page tables; limits are visually distinguishable per sector or shared.
targets={'VYR13':3,'VYR42':5,'VYR47':8,'VYR17':10,'VYR18':11,'VYR20':14,'VYR54':17}
def center(t):
 m=re.findall(r'(?<!\d)(\d{2})(\d{2})(\d{2}(?:\.\d+)?)?\s*N\s*(\d{3})(\d{2})(\d{2}(?:\.\d+)?)?\s*E\b',t)
 if len(m)!=1:return None
 d1,m1,s1,d2,m2,s2=m[0];return [int(d1)+int(m1)/60+float(s1 or 0)/3600,int(d2)+int(m2)/60+float(s2 or 0)/3600]
limpat=re.compile(r'(?im)^\s*(FL\s*\d+\s*STD|\d[\d,]*\s*FT\s*(?:AMSL|AGL)|GND|UNL)\s*$')
added=[]; rejected=[]
with fitz.open(f) as doc:
 for ident,page in targets.items():
  t=doc[page-1].get_text()
  match=re.search(r'(?m)^\s*'+ident[:3]+r'\s*'+ident[3:]+r'\b[^\n]*',t)
  if not match:continue
  tail=t[match.end():]
  m=re.search(r'(?m)^\s*VY[PRD]\s*\d+[A-Z]?\b',tail)
  if m:tail=tail[:m.start()]
  parts=list(re.finditer(r'(?i)Sector\s+(\d+)\s*:',tail))
  limits=limpat.findall(tail)
  # VYR54 has one upper limit before the label; only accept pairs wholly in the block.
  if len(parts)<2 or len(limits) not in (2,2*len(parts)):
   rejected.append({'id':ident,'reason':'vertical limits do not map unambiguously','page':page});continue
  candidates=[]
  for i,m in enumerate(parts):
   segment=tail[m.end():parts[i+1].start() if i+1<len(parts) else len(tail)]
   c=center(segment)
   br=[float(x) for x in re.findall(r'(\d{1,3})\s*°\s*true',segment,re.I)]
   rad=[float(x) for x in re.findall(r'(\d+(?:\.\d+)?)\s*NM\b',segment,re.I)]
   lim=limits if len(limits)==2 else limits[2*i:2*i+2]
   if c is None or len(br)!=2 or len(rad) not in (1,2):break
   g=sector_geometry(c,br[0],br[1],rad[0] if len(rad)==2 else 0,rad[-1])
   if g is None:break
   candidates.append({'id':ident+'-S'+m[1],'parentId':ident,'type':'R','color':'#ff8800','limits':' / '.join(lim),'activity':'Verify current AIP and NOTAM','desc':'Source sector mathematical approximation; vertical layer ordering requires independent review.','source':{'file':f.relative_to(a.source).as_posix(),'page':page},'reviewRequired':True,**g})
  if len(candidates)!=len(parts):
   rejected.append({'id':ident,'reason':'at least one sector not unambiguous','page':page});continue
  added+=candidates
  db['omittedAirspace']=[x for x in db['omittedAirspace'] if x['id']!=ident]
db['airspace']['airspace']+=added
db['sectorExtractionReview']={'addedRecords':len(added),'parentIdentifiers':sorted({x['parentId'] for x in added}),'rejected':rejected}
a.database.write_text(json.dumps(db,indent=2,ensure_ascii=False)+'\n')
print(db['sectorExtractionReview'])
