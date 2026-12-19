"""Private/local CAAM chart catalogue, download and review-only compact airport bundles.

No source PDFs or rendered charts are published to a public repository.
Run only for chart material the user is authorized to store and use.
"""
import argparse, concurrent.futures, datetime as dt, hashlib, json, os, re, sys, time
from collections import defaultdict, Counter
from pathlib import Path
from urllib.parse import urljoin, urlparse
from urllib.request import Request, HTTPSHandler, HTTPRedirectHandler, build_opener
from bs4 import BeautifulSoup

ISSUE='2026-11-03'
BASE=f'https://aip.caam.gov.my/aip/eAIP/{ISSUE}/html/eAIP/'
PREFIX=f'/aip/eAIP/{ISSUE}/'
REF_AD=re.compile(r'\bAD\s*2\s*[-–]\s*((?:WM|WB)[A-Z]{2})\s*[-–]\s*(\d+(?:\s*[-–]\s*\d+)*)\b',re.I)
REF_ENR=re.compile(r'\bENR\s*6\s*[-–]\s*(\d+)\b',re.I)
META=re.compile(r'\bT[A-Z0-9_]+;[^\s;<>]+;\d+\b')
PACK_LIMIT=200_000_000
def clean(s):return re.sub(r'\s+',' ',META.sub(' ',str(s))).strip()
def allowed(url):
 u=urlparse(url)
 if u.scheme!='https' or u.hostname!='aip.caam.gov.my' or u.username or u.password or not u.path.startswith(PREFIX):raise ValueError('Unexpected source '+url)
 return url
class CAAMOnlyRedirect(HTTPRedirectHandler):
 def redirect_request(self,req,fp,code,msg,headers,newurl):
  allowed(newurl)
  return super().redirect_request(req,fp,code,msg,headers,newurl)
# Restrict download HTTP requests and redirects to the pinned CAAM AIP path.
opener=build_opener(HTTPSHandler(),CAAMOnlyRedirect())
def fetch(url,maxbytes=80_000_000):
 allowed(url)
 for i in range(3):
  try:
   with opener.open(Request(url, headers={'User-Agent':'AirNavFlow chart source review (private processing)'}),timeout=45) as r:
    allowed(r.geturl())
    data=r.read(maxbytes+1)
    if len(data)>maxbytes:raise ValueError('Source exceeds byte limit')
    return data
  except Exception:
   if i==2:raise
   time.sleep(2**i)
def soup(url):
 s=BeautifulSoup(fetch(url,8_000_000),'html.parser')
 for t in s.select('del, s, strike, .AmdtDeleted, .amdtDeleted, .SDParams, .sdParams'):t.decompose()
 return s
def category(s):
 s=s.upper()
 if 'ENROUTE CHART' in s:return 'ENROUTE'
 if 'DEPARTURE' in s or re.search(r'\bSID\b',s):return 'SID'
 if 'ARRIVAL' in s or re.search(r'\bSTAR\b',s):return 'STAR'
 if 'APPROACH' in s or re.search(r'\b(ILS|LOC|RNP|RNAV|VOR|NDB)\b',s):return 'APPROACH'
 if 'PARKING' in s or 'GROUND MOVEMENT' in s or 'TAXI' in s:return 'GROUND'
 if 'AERODROME CHART' in s or 'HELIPORT CHART' in s:return 'AIRPORT'
 if 'OBSTACLE' in s:return 'OBSTACLE'
 if 'WORLD AERONAUTICAL' in s:return 'WAC'
 return 'OTHER'
def parse_rows(s,url,icao=None):
 result=[]
 for row in s.select('tr'):
  cells=row.find_all(['td','th'],recursive=False)
  if len(cells)<2:continue
  title=clean(cells[0].get_text(' ',strip=True))
  for a in row.select('a[href]'):
   ref=clean(a.get_text(' ',strip=True)); m=(REF_AD if icao else REF_ENR).search(ref)
   if not m:continue
   if icao and m[1].upper()!=icao:continue
   link=allowed(urljoin(url,a['href']))
   u=urlparse(link)
   if '/graphics/' not in u.path or not u.path.lower().endswith('.pdf'):continue
   canonical=('AD 2-'+icao+'-'+re.sub(r'\s+','',m[2]).replace('–','-')) if icao else 'ENR 6-'+m[1]
   result.append(dict(icao=icao,reference=canonical,title=title,category=category(title),url=link,source=url))
 return result
def run_catalog(out):
 rows=[];errors=[]
 idx=BASE+'WM-AD-1.3-en-MS.html'; s=soup(idx)
 codes=sorted(set(re.findall(r'\bAD\s*2[\s-]+((?:WM|WB)[A-Z]{2})\b',clean(s.get_text(' ',strip=True)),re.I)))
 codes=[c.upper() for c in codes]
 if not codes:raise ValueError('No official AD 2 index recognized')
 def airport(code):
  url=BASE+'WM-AD-2.'+code+'-en-MS.html'
  return code,parse_rows(soup(url),url,code)
 with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
  fut={pool.submit(airport,c):c for c in codes}
  for task in concurrent.futures.as_completed(fut):
   c=fut[task]
   try:
    _,v=task.result();rows+=v;print(c,len(v),flush=True)
   except Exception as e:errors.append({'icao':c,'error':str(e)})
 enr_url=BASE+'WM-ENR-6-en-MS.html';enr=parse_rows(soup(enr_url),enr_url)
 if not any(r['reference']=='ENR 6-3' for r in enr):raise ValueError('ENR 6-3 chart not recognized')
 rows+=enr
 # A chart reference is the identity; duplicate references with different URLs are not guessed.
 grouped=defaultdict(list)
 for r in rows:grouped[(r['icao'],r['reference'])].append(r)
 charts=[];conflicts=[]
 for _,rr in sorted(grouped.items(),key=lambda v:(v[0][0] or '',v[0][1])):
  unique={r['url']:r for r in rr}
  if len(unique)!=1:conflicts.append({'icao':rr[0]['icao'],'reference':rr[0]['reference'],'urls':sorted(unique)});continue
  charts.append(next(iter(unique.values())))
 # GEN 3.2 issue-date index: factual dates only, never assume publication date equals chart date.
 try:
  g=soup(BASE+'WM-GEN-3.2-en-MS.html'); dates=defaultdict(set)
  for row in g.select('tr'):
   values=[clean(c.get_text(' ',strip=True)) for c in row.find_all(['td','th'],recursive=False)]
   for v in values:
    m=REF_AD.search(v); n=REF_ENR.search(v)
    ref=('AD 2-'+m[1].upper()+'-'+re.sub(r'\s+','',m[2]).replace('–','-')) if m else ('ENR 6-'+n[1] if n else None)
    if ref:
     for cell in values:
      match=re.fullmatch(r'\d{1,2}\s+[A-Z]{3}\s+\d{4}',cell,re.I)
      if match:dates[ref].add(match[0].upper())
  for c in charts:
   if len(dates[c['reference']])==1:c['chartDate']=next(iter(dates[c['reference']]))
 except Exception as e:errors.append({'section':'GEN 3.2','error':str(e)})
 cat={'code':'MY','name':'ANF-Malaysia','effectiveDate':ISSUE,'source':BASE,'status':'review-only','releaseReady':False,'airportIndex':codes,'charts':charts,'conflicts':conflicts,'errors':errors,'summary':{'airportCount':len(codes),'airportChartCount':sum(bool(c['icao']) for c in charts),'enrouteChartCount':sum(not c['icao'] for c in charts),'categoryCounts':dict(Counter(c['category'] for c in charts))}}
 out.mkdir(parents=True,exist_ok=True)
 (out/'chart.catalogue.json').write_text(json.dumps(cat,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 print(json.dumps(cat['summary']),f"conflicts={len(conflicts)} errors={len(errors)}",flush=True)
 return cat
def digest(data):return hashlib.sha256(data).hexdigest()
def pdf_name(url):return Path(urlparse(url).path).name
def download_all(cat,out,limit=None):
 import pymupdf
 raw=out/'source-pdf';raw.mkdir(exist_ok=True)
 charts=cat['charts']
 if limit is not None:charts=charts[:limit]
 unique={c['url']:c for c in charts};results={};errors=[]
 def one(item):
  url,c=item;path=raw/pdf_name(url)
  if not path.exists():
   data=fetch(url)
   if not data.startswith(b'%PDF-'):raise ValueError('Non-PDF source')
   tmp=path.with_suffix('.part');tmp.write_bytes(data);tmp.replace(path)
  data=path.read_bytes()
  if not data.startswith(b'%PDF-'):raise ValueError('Non-PDF source')
  with pymupdf.open(stream=data,filetype='pdf') as pdf:
   if not pdf.page_count or pdf.is_encrypted:raise ValueError('Empty or encrypted chart')
   return url,{'file':path.name,'bytes':len(data),'sha256':digest(data),'pages':pdf.page_count}
 with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
  jobs={pool.submit(one,item):item[0] for item in unique.items()}
  for i,t in enumerate(concurrent.futures.as_completed(jobs),1):
   try:u,d=t.result();results[u]=d
   except Exception as e:errors.append({'url':jobs[t],'error':str(e)})
   if i%25==0 or i==len(jobs):
    print(f'Download {i}/{len(jobs)} ok={len(results)} errors={len(errors)} bytes={sum(v["bytes"] for v in results.values())}',flush=True)
    (out/'download.review.json').write_text(json.dumps({'files':results,'errors':errors},indent=2)+'\n',encoding='utf-8')
 return results,errors
def page_match(a,b,exact=True):
 import pymupdf, numpy as np
 if a.rect!=b.rect or a.get_text('words')!=b.get_text('words'):return False
 dpi=150 if exact else 200
 if a.rect.get_area()*(dpi/72)**2>24_000_000:return False
 aa=a.get_pixmap(dpi=dpi,colorspace=pymupdf.csRGB);bb=b.get_pixmap(dpi=dpi,colorspace=pymupdf.csRGB)
 if (aa.width,aa.height)!=(bb.width,bb.height):return False
 if aa.samples_mv==bb.samples_mv:return True
 if exact:return False
 x=np.frombuffer(aa.samples_mv,dtype=np.uint8).reshape(aa.height,aa.width,3)
 y=np.frombuffer(bb.samples_mv,dtype=np.uint8).reshape(bb.height,bb.width,3)
 for i in range(0,aa.height,64):
  delta=np.max(np.abs(x[i:i+64].astype(np.int16)-y[i:i+64]),axis=2)
  for j in range(0,aa.width,64):
   tile=delta[:,j:j+64]
   if np.mean(tile)>3 or np.mean(tile>24)>.03:return False
 return True
def compare(a,b,exact=True):
 return len(a)==len(b) and a.get_toc()==b.get_toc() and all(page_match(x,y,exact) for x,y in zip(a,b))
def bundle(cat,results,out,compact,georef=False,arps=None,georef_cache=None):
 import pymupdf
 if georef:
  sys.path.insert(0,str(Path(__file__).resolve().parent))
  from malaysia_georef import my_page_geo
 charts=out/'airport-charts';charts.mkdir(exist_ok=True)
 raw=out/'source-pdf';by=defaultdict(list);arps=arps or {};georef_cache=georef_cache or {}
 for c in cat['charts']:
  if c['icao']:by[c['icao']].append(c)
 save=dict(garbage=4,deflate=True,deflate_images=True,deflate_fonts=True,use_objstms=1)
 report=[];errors=[];done_by_icao={}
 rev_path=out/'bundle.review.json'
 if rev_path.is_file():
  try:
   for b in json.loads(rev_path.read_text(encoding='utf-8')).get('bundles',[]):
    p=charts/(b['icao']+'.pdf')
    if p.is_file() and digest(p.read_bytes())==b.get('sha256'):done_by_icao[b['icao']]=b
  except Exception:pass
 def build_one(icao,group):
  if icao in done_by_icao:
   report.append(done_by_icao[icao])
   print(f'{icao} resumed ({done_by_icao[icao]["pages"]} pages, {done_by_icao[icao]["bytes"]} bytes)',flush=True)
   return
  if any(c['url'] not in results for c in group):
   raise ValueError('Incomplete source files')
  labels=[];refs=[];toc=[];used=set();path=charts/(icao+'.pdf')
  def order(c):return [int(v) for v in re.findall(r'\d+',c['reference'])]
  with pymupdf.open() as d:
   for c in sorted(group,key=order):
    if c['url'] in used:continue
    used.add(c['url']);label=f"{c['title']} ({c['reference']})";source=raw/results[c['url']]['file']
    with pymupdf.open(source) as p:
     toc.append([1,label,len(d)+1]);labels.extend([label]*len(p));refs.extend([(c['reference'],pi) for pi in range(len(p))]);d.insert_pdf(p)
   if not len(d):raise ValueError('No source pages')
   d.set_toc(toc);d.set_metadata({'title':icao,'subject':f'Malaysia eAIP {ISSUE}, review only'})
   base=d.tobytes(**save)
  final=base;mode='lossless'
  with pymupdf.open(stream=base,filetype='pdf') as baseline:
   # Verify each assembled PDF page against corresponding raw source before any compression.
   pos=0
   for c in sorted(group,key=order):
    if c['url'] not in used:continue
    used.remove(c['url'])
    with pymupdf.open(raw/results[c['url']]['file']) as p:
     for page in p:
      # PDF insertion can adjust metadata; rendered content and exact extracted words must match.
      if not page_match(page,baseline[pos]):raise ValueError(f'{icao} raw page differs at {pos+1}')
      pos+=1
   assert pos==len(baseline)
   try:
    with pymupdf.open(stream=base,filetype='pdf') as d:
     d.subset_fonts();trial=d.tobytes(**save)
    if len(trial)<len(final):
     with pymupdf.open(stream=trial,filetype='pdf') as revised:
      if compare(baseline,revised):final=trial;mode='lossless+font-subset'
   except Exception:pass
   if compact:
    try:
     with pymupdf.open(stream=final,filetype='pdf') as d:
      d.rewrite_images(dpi_threshold=260,dpi_target=220,quality=90,bitonal=False)
      trial=d.tobytes(**save)
     if len(trial)<len(final):
      with pymupdf.open(stream=trial,filetype='pdf') as revised:
       if compare(baseline,revised,exact=False):final=trial;mode+='+compact-reviewed'
    except Exception:pass
  tmp=path.with_suffix('.tmp');tmp.write_bytes(final);tmp.replace(path)
  geo=[None]*len(labels);nts=[None]*len(labels)
  with pymupdf.open(path) as d:
   assert len(d)==len(labels)
   if georef or georef_cache:
    arp=arps.get(icao)
    for i,pg in enumerate(d):
     ref,pi=refs[i];cached_ref=georef_cache.get(ref)
     if cached_ref and pi<len(cached_ref.get('geo',[])):
      geo[i]=cached_ref['geo'][pi]
      nts[i]=cached_ref['nts'][pi] if pi<len(cached_ref.get('nts',[])) else None
     elif georef:
      g,n=my_page_geo(pg,title=labels[i],arp=arp)
      geo[i]=g;nts[i]=n
  geo_ok=sum(x is not None for x in geo);nts_ok=sum(x is not None for x in nts)
  meta={'f':path.name,'k':'MY/'+path.name,'title':icao,'aip':True,'bytes':len(final),'pages':len(labels),'labels':labels,'geo':geo,'nts':nts,'reviewRequired':True}
  report.append({'icao':icao,'rawBytes':sum(results[c['url']]['bytes'] for c in group),'baselineBytes':len(base),'bytes':len(final),'pages':len(labels),'georefPages':geo_ok,'ntsPages':nts_ok,'mode':mode,'sha256':digest(final),'index':meta})
  print(f'{icao} bundle {len(labels)} pages (geo={geo_ok}, nts={nts_ok}), {len(base)} -> {len(final)} {mode}',flush=True)
 for icao,group in sorted(by.items()):
  try:build_one(icao,group)
  except Exception as e:
   errors.append({'icao':icao,'error':str(e)})
   print(f'{icao} held for review: {e}',flush=True)
  (out/'bundle.review.json').write_text(json.dumps({'bundles':report,'errors':errors},ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 total_geo=sum(x['georefPages'] for x in report);total_nts=sum(x['ntsPages'] for x in report)
 summary={'releaseReady':False,'airportBundles':len(report),'pages':sum(x['pages'] for x in report),'georefPages':total_geo,'ntsPages':total_nts,'bytes':sum(x['bytes'] for x in report),'baselineBytes':sum(x['baselineBytes'] for x in report),'targetBytes':PACK_LIMIT,'errors':errors,'chartGeoreference':'graticule OCR/vector fit (review required)' if (georef or georef_cache) else 'not generated; view-only charts'}
 (charts/'index.json').write_text(json.dumps({'charts':[b['index'] for b in report]},ensure_ascii=False,separators=(',',':'))+'\n',encoding='utf-8')
 (out/'bundle.summary.json').write_text(json.dumps(summary,indent=2)+'\n',encoding='utf-8')
 print(json.dumps(summary),flush=True)
def load_arps(source_review):
 if not source_review or not source_review.is_file():return {}
 data=json.loads(source_review.read_text(encoding='utf-8'))
 return {a['icao']:(a['latitude'],a['longitude']) for a in data.get('airports',[]) if 'icao' in a and 'latitude' in a and 'longitude' in a}
def load_georef_cache(path):
 if not path or not path.is_file():return {}
 data=json.loads(path.read_text(encoding='utf-8'))
 return data.get('charts',data) if isinstance(data,dict) else {}
def main():
 ap=argparse.ArgumentParser();ap.add_argument('out',type=Path);ap.add_argument('--download',action='store_true');ap.add_argument('--authorized-private-use',action='store_true');ap.add_argument('--compact',action='store_true');ap.add_argument('--georef',action='store_true');ap.add_argument('--georef-cache',type=Path,help='Optional charts-georef.review.json to reuse precomputed geo/nts');ap.add_argument('--source-review',type=Path,help='Optional source-review.json for ARP proximity validation during --georef');ap.add_argument('--reuse-catalogue',action='store_true');ap.add_argument('--download-only',action='store_true');ap.add_argument('--bundle-only',action='store_true',help='Use only previously verified local source PDFs; no HTTP requests');args=ap.parse_args()
 if (args.download or args.bundle_only) and not args.authorized_private_use:ap.error('For private authorized use only; no public redistribution.')
 if args.download and args.bundle_only:ap.error('Choose either download or local-only bundling.')
 cat=json.loads((args.out/'chart.catalogue.json').read_text(encoding='utf-8')) if args.reuse_catalogue or args.bundle_only else run_catalog(args.out)
 arps=load_arps(args.source_review)
 gcache=load_georef_cache(args.georef_cache)
 if args.bundle_only:
  cached=json.loads((args.out/'download.review.json').read_text(encoding='utf-8'))['files'];verified={}
  for url,record in cached.items():
   path=args.out/'source-pdf'/pdf_name(allowed(url))
   if path.is_file() and record['file']==path.name and digest(path.read_bytes())==record['sha256']:verified[url]=record
  bundle(cat,verified,args.out,args.compact,georef=args.georef,arps=arps,georef_cache=gcache)
 if args.download:
  files,errors=download_all(cat,args.out)
  if not args.download_only:bundle(cat,files,args.out,args.compact,georef=args.georef,arps=arps,georef_cache=gcache)
if __name__=='__main__':main()


