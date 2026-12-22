"""Build private, non-operational chart-page review archive from approved source intake.
Do not publish this archive or rename it as a production pack.
"""
import argparse,hashlib,json,re,zipfile
from pathlib import Path
import fitz
p=argparse.ArgumentParser();p.add_argument('source',type=Path);p.add_argument('catalogue',type=Path);p.add_argument('output',type=Path);a=p.parse_args()
cat=json.loads(a.catalogue.read_text())
assert cat['releaseReady'] is False and cat['notForNavigation'] is True
assert not cat['unmatchedChartRows'], 'Resolve the captured chart checklist rows before assembling review PDFs'
entries=[];seen=set()
with zipfile.ZipFile(a.output,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=3) as z:
 for r in cat['matchedChartRows']:
  name=re.sub(r'[^A-Z0-9_-]+','_',r['key'])+'.pdf'
  if name.casefold() in seen:raise ValueError('duplicate chart output '+name)
  seen.add(name.casefold())
  chosen=sorted(r['sources'],key=lambda s:(s['file'].startswith('amdt/'),s['file'],s['page']))[-1]
  src=(a.source/chosen['file']).resolve()
  if not src.is_relative_to(a.source.resolve()):raise ValueError('source path outside intake')
  with fitz.open(src) as d,fitz.open() as out:
   page=chosen['page']-1
   out.insert_pdf(d,from_page=page,to_page=page)
   payload=out.tobytes(garbage=4,deflate=True)
  with fitz.open(stream=payload,filetype='pdf') as check: assert len(check)==1
  z.writestr('charts-review/'+name,payload)
  entries.append({'f':name,'checklistLabel':r['key'],'date':r['date'],'source':chosen,'bytes':len(payload),'sha256':hashlib.sha256(payload).hexdigest(),'reviewRequired':True})
 z.writestr('index.review.json',json.dumps({'releaseReady':False,'notForNavigation':True,'effectiveDate':'2026-12-24','entries':entries,'limitations':['Captured chart checklist rows only; not a consolidated chart set. No georeferencing; no current SUP/NOTAM verification.']},indent=2))
with zipfile.ZipFile(a.output) as z:
 assert z.testzip() is None and len(z.namelist())==len(entries)+1
print(len(entries),'review pages',a.output.stat().st_size)
