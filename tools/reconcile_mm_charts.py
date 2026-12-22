"""Match checklist chart label and edition date to actual PDF page text.
Conservative candidates only; no chart georeferencing or release eligibility."""
import argparse,json,re
from pathlib import Path
import fitz
p=argparse.ArgumentParser();p.add_argument('source',type=Path);p.add_argument('rows',type=Path);p.add_argument('out',type=Path);a=p.parse_args()
rows=json.loads(a.rows.read_text())
# These OCR spellings were compared with the checklist raster and/or PDF printed label.
corrections={
"AD2.VYYY-ADG":"AD2.VYYY-ADC","AD2.VYAN-VAG":"AD2.VYAN-VAC","AD2.VYBG-ADCG":"AD2.VYBG-ADC","AD2.VYBP-VAG":"AD2.VYBP-VAC","AD2.VYDW-ADG":"AD2.VYDW-ADC","AD2.VYHLADC":"AD2.VYHL-ADC","VYKLADNDB28":"AD2.VYKL-NDB28","AD2.VYKP-ADG":"AD2.VYKP-ADC","AD2.VYKT-ADG":"AD2.VYKT-ADC","AD2.VYLK-ADG":"AD2.VYLK-ADC","AD2.VYLS-VAG":"AD2.VYLS-VAC","AD2.VYMD-ADG":"AD2.VYMD-ADC","AD2.VYME-ADC.":"AD2.VYME-ADC","VYMM-ADC":"AD2.VYMM-ADC","AD2.VYPN-ADG":"AD2.VYPN-ADC","AD2.VYTD-ADG":"AD2.VYTD-ADC"}
for r in rows:
 if r["key"] in corrections:
  r["ocrRawKey"]=r["key"];r["key"]=corrections[r["key"]]

months={v:i for i,v in enumerate('JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC'.split(),1)}
date_re=re.compile(r'(?<!\d)(\d{1,2})\s*(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)\s*(20\d{2}|\d{2})(?!\d)',re.I)
def normalized(t):return re.sub(r'\s+','',t.upper()).replace('–','-').replace('—','-').replace(':','')
def dates(t):
 return {f'{int(m[3])+(2000 if len(m[3])==2 else 0):04d}-{months[m[2].upper()]:02d}-{int(m[1]):02d}' for m in date_re.finditer(t)}
# Only AD chart references; do not infer chart ID from file name.
targets=[r for r in rows if re.match(r'^(?:AD2[.-]VY[A-Z]{2}|VY[A-Z]{2})',r['key'])]
byid={normalized(r['key']):[] for r in targets}
for f in sorted([*a.source.glob('base-pdf/*.pdf'),*a.source.glob('amdt/*/AD-2.*.pdf')]):
 with fitz.open(f) as d:
  for pg in d:
   t=pg.get_text(); norm=normalized(t)
   if f.parent.name!='base-pdf' and not (re.search(r'(?i)chart|feeder routes|parking layout',t) or len(pg.get_drawings())>80 or pg.get_images()):continue
   # Exclude table of chart references (often dotted leaders).
   if t.count('........')>2:continue
   ds=dates(t)
   for label in byid:
    if label and label in norm:
     byid[label].append({'file':f.relative_to(a.source).as_posix(),'page':pg.number+1,'printedDateCandidates':sorted(ds)})
matches=[];unmatched=[]
for r in targets:
 candidates=byid[normalized(r['key'])]
 exact=[x for x in candidates if r['date'] in x['printedDateCandidates']]
 if exact:matches.append({**r,'sources':exact,'reviewRequired':True})
 else:unmatched.append({**r,'sourceLabelCandidates':candidates,'reason':'No exact label/date match; visual review needed'})
out={'code':'MM','effectiveDate':'2026-12-24','releaseReady':False,'notForNavigation':True,'matchedChartRows':matches,'unmatchedChartRows':unmatched,'limitations':['OCR checklist includes errors and missing rows; chart matching is not a verified consolidated edition. Chart visual identity/alignment, amendments and supplements still require review.']}
a.out.write_text(json.dumps(out,indent=2))
print('AD chart rows',len(targets),'exact matches',len(matches),'unmatched',len(unmatched))
