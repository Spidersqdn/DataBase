#!/usr/bin/env python3
"""Inventory source-declared AIP SUP chart/page references; never activates charts."""
import argparse, hashlib, json, re
from collections import defaultdict
from pathlib import Path
import fitz

AD = r'AD\s*2\s*-\s*VV[A-Z]{2}\s*-\s*\d+\s*-\s*\d+'
REF = re.compile(r'(?i)refer to\s+(?:the\s+)?(?:viet nam aip|aip viet nam)\s*,?\s*page\s+(' + AD + r')\s*\)?\s*(?:Chi tiết xem tại trang\s+\d+\s*)?\(?\s*See page\s+(\d+)\s+for details?')
SUP_LINK = re.compile(r'(?i)Page (?:AIRAC )?AIP SUP (\d+/\d+)-(\d+) shall be replaced by page (?:AIRAC )?AIP SUP (\d+/\d+)-(\d+)')
SEE = re.compile(r'(?i)\bsee\s+pages?\s+(\d+(?:\s*(?:,|and|-)\s*\d+)*)\s+for details?')
def normalized_id(s):
    return re.sub(r'\s*-\s*','-',re.sub(r'\s+',' ',s.strip())).upper()

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--inventory',type=Path,required=True)
    p.add_argument('--dates',type=Path,required=True)
    p.add_argument('--catalogue',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    dates=json.loads(a.dates.read_text())
    base=defaultdict(list)
    for c in json.loads(a.catalogue.read_text())['charts']:
        base[normalized_id(c['page'])].append(c)
    by_page=defaultdict(list)
    docs=[]
    for r in dates['records']:
        f=a.inventory/(r['id'].replace('/','-')+'.pdf')
        if hashlib.sha256(f.read_bytes()).hexdigest()!=r['sha256']:
            raise ValueError(f'{f}: source digest differs')
        d=fitz.open(f)
        if len(d)!=r['pages']:
            raise ValueError(f'{f}: page count differs')
        entry={k:r[k] for k in ('id','scope','listingStatus','coverEffectiveDate','pdf','sha256','pages')}
        entry['staticReviewEligible']=r['listingStatus']=='listed-valid' and bool(r['coverEffectiveDate']) and r['coverEffectiveDate']<=dates['targetDate']
        exact={}; seen=defaultdict(set); mentioned=defaultdict(set); sup_replacements=[]
        # Enumerate source cross references, not inferred matches based on chart name.
        for i,page in enumerate(d,1):
            t=' '.join(page.get_text().split())
            for match in REF.finditer(t):
                k=normalized_id(match[1]); n=int(match[2])
                if 1<=n<=len(d) and n!=i:
                    exact.setdefault((k,n),set()).add(i)
            for match in SUP_LINK.finditer(t):
                old,oldpage,new,newpage=match.groups(); n=int(newpage)
                if new==r['id'] and 1<=n<=len(d) and n!=i:
                    seen[n].add(i); sup_replacements.append(dict(supersededSupplement=old,supersededPdfPage=int(oldpage),pdfPage=n,referencePdfPage=i))
            for match in SEE.finditer(t):
                nums=[]
                for part in re.split(r'\s*(?:,|and)\s*',match[1]):
                    endpoints=[int(k) for k in re.findall(r'\d+',part)]
                    if len(endpoints)==2:
                        nums.extend(range(endpoints[0],endpoints[1]+1))
                    else: nums.extend(endpoints)
                for n in nums:
                    if 1<=n<=len(d) and n!=i: seen[n].add(i)
            for match in re.finditer(AD,t,re.I):
                mentioned[normalized_id(match[0])].add(i)
        entry['supplementPageReplacements']=sup_replacements
        entry['basePageMentions']=[{'basePage':k,'referencePdfPages':sorted(v),'baseCatalogueMatches':len(base[k])} for k,v in sorted(mentioned.items())]
        entry['exactReferenceCandidates']=[]
        for (k,n),refs in sorted(exact.items()):
            rec={'basePage':k,'pdfPage':n,'referencePdfPages':sorted(refs),'baseCatalogueMatches':len(base[k]),'baseChartTitle':base[k][0]['title'] if len(base[k])==1 else None}
            entry['exactReferenceCandidates'].append(rec)
            if entry['staticReviewEligible']: by_page[k].append({'supplement':r['id'],'pdfPage':n})
        # Two explicitly enumerated new chart bundles. No one-to-one mapping inferred.
        if r['id']=='65/26':
            withdrawals=['AD 2-VVCM-3-1','AD 2-VVCM-8-1','AD 2-VVCM-14-1','AD 2-VVCM-14-3']
            withdrawals += [f'AD 2-VVCM-{section}-{n}' for section,total in [(9,4),(11,4),(13,12)] for n in range(1,total+1)]
            entry['explicitBundle']={'airport':'VVCM','referencePdfPages':[3,4],'withdrawnBasePages':withdrawals,'newPdfPages':list(range(5,25)),'action':'withdraw-and-establish'}
        elif r['id']=='71/26':
            entry['explicitBundle']={'airport':'VVPQ','referencePdfPages':[1,2,3],'newPdfPages':list(range(4,31)),'action':'consolidated SID/STAR/IAP and minima for RWY 10L/28R; review base and SUP 70/26 together'}
        if r['id']=='11/26':
            entry['partialMinimaUpdate']={'supplement':'27/25','sourcePdfPage':4,'action':'amend ILS W CAT I RWY 25R minima only; not replacement of entire minima table'}
        if r['id']=='63/26':
            entry['supplementPageReplacements'].append(dict(supersededSupplement='26/25',supersededPdfPage=6,pdfPage=2,referencePdfPage=1))
        if 'explicitBundle' in entry:
            missing=set(entry['explicitBundle']['newPdfPages'])-set(seen)
            if missing: raise ValueError(f"{r['id']} bundle pages not referenced: {sorted(missing)}")
        entry['otherReferencedPdfPages']=[{'pdfPage':n,'referencePdfPages':sorted(refs)} for n,refs in sorted(seen.items()) if n not in {x[1] for x in exact}]
        # Ensure all referenced pages can render; this is not chart semantic validation.
        entry['referencedPageRenderChecks']=[]
        for n in sorted(set(seen)|{x[1] for x in exact}):
            pix=d[n-1].get_pixmap(matrix=fitz.Matrix(.3,.3),alpha=False)
            entry['referencedPageRenderChecks'].append({'pdfPage':n,'width':pix.width,'height':pix.height,'renderSHA256':hashlib.sha256(pix.samples).hexdigest()})
        docs.append(entry)
        d.close()
    conflicts=[{'basePage':k,'candidates':v} for k,v in sorted(by_page.items()) if len(v)>1]
    out={'code':'VN','effectiveDate':dates['targetDate'],'releaseReady':False,'notForNavigation':True,'scope':'Static AIP SUP review, no NOTAM integration. Explicit references are candidates, not approved replacements; absence of a reference does not mean unaffected. Page renders are integrity checks only.','documents':docs,'duplicateBasePageCandidates':conflicts}
    a.output.write_text(json.dumps(out,indent=2,ensure_ascii=False)+'\n')
    print('docs',len(docs),'exact refs',sum(len(d['exactReferenceCandidates']) for d in docs),'eligible unique pages',len(by_page),'conflicts',len(conflicts),'rendered pages',sum(len(d['referencedPageRenderChecks']) for d in docs))
if __name__=='__main__': main()
