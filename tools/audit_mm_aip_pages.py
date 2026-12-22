'''Conservative PDF page metadata index; not an operational data parser.'''
import collections, json, re, pathlib, fitz
import argparse
args=argparse.ArgumentParser()
args.add_argument("source",type=pathlib.Path)
args.add_argument("output",type=pathlib.Path)
opts=args.parse_args()
ROOT=opts.source
OUT=opts.output
OUT.mkdir(parents=True,exist_ok=True)
LABEL=re.compile(r'(?<![A-Z0-9])(?:GEN\s*\d\.\d+\s*-\s*\d+|ENR\s*\d\.\d+\s*-\s*\d+|AD\s*\d\.\d+\s*-\s*\d+|AD\s*2\s*\.\s*VY[A-Z]{2}\s*-\s*\d+)(?![\dA-Z])',re.I)
DATE=re.compile(r'(?<!\d)(\d{1,2})\s*(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)\s*(20\d{2})(?!\d)',re.I)
months={m:i+1 for i,m in enumerate('JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC'.split())}
def label(v): return re.sub(r'\s+','',v.upper())
def date(m): return f'{m[3]}-{months[m[2].upper()]:02d}-{int(m[1]):02d}'
def row_groups(words,tolerance=2.4):
 groups=[]
 for w in sorted(words,key=lambda w:(w[1],w[0])):
  cy=(w[1]+w[3])/2
  if not groups or abs(cy-groups[-1][0])>tolerance: groups.append([cy,[w]])
  else: groups[-1][1].append(w)
 return [' '.join(w[4] for w in sorted(g[1],key=lambda w:w[0])) for g in groups]
def checklist(path):
 result=collections.defaultdict(set)
 with fitz.open(path) as d:
  for pg in d:
   t=pg.get_text()
   if not ('GEN 0.4' in t and ('CHECKLIST OF AIP PAGES' in t or 'GEN 0.4-2' in t or 'GEN 0.4-3' in t)): continue
   # Only table-like rows; layout boundaries adapted to the actual checklist page.
   # Avoid treating a date found on a different row as verification.
   bounds=([48,221,389,pg.rect.width] if pg.number in [2,3] else [65,240,pg.rect.width])
   for x0,x1 in zip(bounds,bounds[1:]):
    rows=row_groups([w for w in pg.get_text('words') if x0<=w[0]<x1 and 55<w[1]<pg.rect.height-32])
    for row in rows:
     labels=list(LABEL.finditer(row)); dates=list(DATE.finditer(row))
     if len(labels)==1 and len(dates)==1: result[label(labels[0].group())].add(date(dates[0]))
 return result
def index():
 out=collections.defaultdict(list); errors=[]; scanned=0
 for file in sorted([*ROOT.glob('base-section-pdf/*.pdf'),*ROOT.glob('amdt/*/*.pdf')]):
  try:
   with fitz.open(file) as d:
    for pg in d:
     scanned+=1
     w,h=pg.rect.width,pg.rect.height
     text=pg.get_text(clip=fitz.Rect(0,0,w,min(55,h*.07)))+'\n'+pg.get_text(clip=fitz.Rect(0,max(0,h-45),w,h))
     text=re.sub(r"~~~eaip-amdt~~~ver-date-\d{4}-\d{2}-\d{2}T\d{2}-\d{2}-\d{2}-\d{3}", " ", text)
     ids=set(label(m.group()) for m in LABEL.finditer(text)); dates=set(date(m) for m in DATE.finditer(text))
     if len(ids)==1 and len(dates)==1:
      out[next(iter(ids))].append({'date':next(iter(dates)),'file':str(file.relative_to(ROOT)),'page':pg.number+1})
  except Exception as e: errors.append({'file':str(file.relative_to(ROOT)),'error':str(e)})
 return out,errors,scanned
if __name__=='__main__':
 c=checklist(ROOT/'amdt/2026/Cover-Page.pdf'); idx,errors,scanned=index(); matches={}; missing={}; ambiguous={}
 for k,v in c.items():
  if len(v)!=1: ambiguous[k]=sorted(v);continue
  expected=next(iter(v)); sources=[i for i in idx.get(k,[]) if i['date']==expected]
  if sources: matches[k]={'date':expected,'sources':sources}
  else: missing[k]=expected
 data={'status':'preliminary-machine-match-not-release-approval','candidateEffectiveDate':'2026-12-24','checklistNumericRowsCaptured':len(c),'pdfPagesScanned':scanned,'matchingNumericRows':len(matches),'unmatchedNumericRows':len(missing),'ambiguousNumericRows':len(ambiguous),'errors':errors,'matches':matches,'unmatched':missing,'ambiguous':ambiguous,'limitations':['Only unambiguous numeric page/date rows are indexed; chart identifiers and irregular rows omitted.','Text header and date matches do not establish completeness, accuracy or chart alignment.','Manual GEN 0.4 review still required.']}
 (OUT/'page-match-review.json').write_text(json.dumps(data,indent=2)); print(json.dumps({k:v for k,v in data.items() if k not in ('matches','unmatched','ambiguous')},indent=2))
