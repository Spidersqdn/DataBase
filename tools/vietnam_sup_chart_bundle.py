"""Create isolated official SUP chart pages with explicit withdrawal and comparison metadata.
No production index changes; possible incorporation matches are not approval.
"""
import argparse, json, re, hashlib, shutil
from pathlib import Path
from collections import defaultdict
import fitz
from PIL import Image, ImageOps
import numpy as np

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def rst(g,s,n):return [f'AD 2-{g}-{s}-{i}' for i in range(1,n+1)]
def fmt(id):return id.replace('/','-')
GROUPS={
'27/25':dict(airport='VVTS',referencePages=list(range(1,10)),newPages=list(range(10,115)),withdrawals=rst('VVTS',9,54)+rst('VVTS',11,25)+rst('VVTS',13,44),otherWithdrawals=rst('VVTS',1,74)[69:],action='withdraw/establish; compare current base because 2025 SUP may be incorporated'),
'52/26':dict(airport='VVPC',referencePages=[11,12,13,14],newPages=list(range(15,64)),withdrawals=['AD 2-VVPC-'+x for x in ['2-1','3-1','3-2','4-1','5-1','8-1','14-1']]+rst('VVPC',9,15)+rst('VVPC',11,5)+rst('VVPC',13,19),action='withdraw/establish; compare current base for incorporation'),
'65/26':dict(airport='VVCM',referencePages=[3,4],newPages=list(range(5,25)),withdrawals=['AD 2-VVCM-'+x for x in ['3-1','8-1','14-1','14-3']]+rst('VVCM',9,4)+rst('VVCM',11,4)+rst('VVCM',13,12),action='withdraw/establish'),
'70/26':dict(airport='VVPQ',referencePages=[22],newPages=[23,24,25,26],withdrawals=[],action='adjust aerodrome, parking, ground movement, obstacle charts; old runway closed',chartTypes=['Aerodrome Chart','Aircraft Parking/Docking Chart','Aerodrome Ground Movement Chart','Aerodrome Obstacle Chart Type A']),
'71/26':dict(airport='VVPQ',referencePages=[1,2,3],newPages=list(range(4,31)),withdrawals=[],action='consolidated currently effective IFP and minima, old runway procedures suspended',baseSectionsForReview=[3,9,11,13]),
}
def norm(p):
    # source PDF and cropped AIP charts have different margins; comparison is
    # heuristic, not evidence of unchanged minima or flight procedures.
    pix=p.get_pixmap(matrix=fitz.Matrix(.35,.35),colorspace=fitz.csGRAY,alpha=False)
    im=Image.frombytes('L',(pix.width,pix.height),pix.samples)
    a=np.asarray(im)
    ys,xs=np.where(a<210)
    if len(xs)>200:
        # trim only edge outliers, including supplement pagination.
        x0,x1=np.quantile(xs,[.015,.985]);y0,y1=np.quantile(ys,[.015,.985])
        if x1>x0 and y1>y0: im=im.crop((int(x0),int(y0),int(x1)+1,int(y1)+1))
    b=np.asarray(im.resize((80,100),Image.Resampling.BILINEAR),dtype=np.float32)/255.
    return 1.-b
def sim(a,b):
    a=a.ravel();b=b.ravel();a=a-a.mean();b=b-b.mean()
    return float(np.dot(a,b)/(np.linalg.norm(a)*np.linalg.norm(b)+1e-9))
def read(p):return json.loads(p.read_text())
def main():
    p=argparse.ArgumentParser()
    p.add_argument('--inventory',type=Path,required=True);p.add_argument('--review',type=Path,required=True);p.add_argument('--dates',type=Path,required=True);p.add_argument('--base',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    ds={r['id']:r for r in read(a.dates)['records']}
    review=read(a.review)
    result=dict(code='VN',effectiveDate=review['effectiveDate'],releaseReady=False,notForNavigation=True,scope='Review only: all source-referenced supplemental pages (not all are navigation charts). Never replace base data solely from similarity scores.',groups=GROUPS,documents=[],excluded=[],comparisons=[])
    result['supplementSupersession']=[{'id':d['id'],'replacement':c} for d in review['documents'] for c in d.get('supplementPageReplacements',[])]
    result['partialMinimaUpdates']=[d['partialMinimaUpdate'] for d in review['documents'] if 'partialMinimaUpdate' in d]
    base={}
    for g in sorted({v['airport'] for v in GROUPS.values()}|{'VVCI','VVDH','VVVD','VVCT'}):
        directory=a.base/g
        if not (directory/'index.json').exists():raise ValueError(f'missing base group {g}')
        base[g]=[]
        for c in read(directory/'index.json')['charts']:
            with fitz.open(directory/c['f']) as d:
                base[g].append((c,norm(d[0])))
    for doc in review['documents']:
        id=doc['id'];r=ds[id]
        if not doc['staticReviewEligible'] or r['reviewStatus'].startswith('printed-end-before-target'):
            result['excluded'].append(dict(id=id,reason=r['reviewStatus']));continue
        f=a.inventory/(fmt(id)+'.pdf')
        if sha(f)!=doc['sha256']:raise ValueError(f'{id}: digest mismatch')
        pages=sorted(set(c['pdfPage'] for c in doc['referencedPageRenderChecks']))
        group=GROUPS.get(id)
        if group and not set(group['newPages'])<=set(pages):raise ValueError(f'group page gap: {id}')
        if not pages:continue
        item=dict(id=id,scope=r['scope'],source=r['pdf'],sourceSHA256=r['sha256'],pages=[])
        result['documents'].append(item)
        with fitz.open(f) as source:
            for n in pages:
                ref=[x['basePage'] for x in doc['exactReferenceCandidates'] if x['pdfPage']==n]
                filename=f'SUP-{fmt(id)}-p{n:03d}.pdf'
                out=a.out/filename
                with fitz.open() as split:
                    split.insert_pdf(source,from_page=n-1,to_page=n-1)
                    if out.exists():out.unlink()
                    split.save(out,garbage=4,deflate=True)
                with fitz.open(out) as split:
                    pix=split[0].get_pixmap(matrix=fitz.Matrix(.3,.3),alpha=False)
                    orig=source[n-1].get_pixmap(matrix=fitz.Matrix(.3,.3),alpha=False)
                    expected=next(x['renderSHA256'] for x in doc['referencedPageRenderChecks'] if x['pdfPage']==n)
                    if hashlib.sha256(orig.samples).hexdigest()!=expected:raise ValueError(f'source render changed {id}:{n}')
                    if (pix.width,pix.height)!=(orig.width,orig.height):raise ValueError(f'page size changed {id}:{n}')
                    delta=np.abs(np.frombuffer(orig.samples,dtype=np.uint8).astype(np.int16)-np.frombuffer(pix.samples,dtype=np.uint8).astype(np.int16))
                    check=dict(meanPixelDifference=round(float(delta.mean()),5),maxPixelDifference=int(delta.max()))
                    if delta.mean()>.5 or delta.max()>25:
                        # Original PDF with exact page reference remains available;
                        # do not deliver a materially mismatched extracted chart.
                        out.unlink()
                        original=a.out/f'SUP-{fmt(id)}-original.pdf'
                        if not original.exists():shutil.copyfile(f,original)
                        if sha(original)!=doc['sha256']:raise ValueError('original copy digest differs')
                        item['pages'].append(dict(pdfPage=n,sourceOnly=True,file=original.name,sha256=doc['sha256'],baseReferences=ref,renderCheck=check))
                        continue
                item['pages'].append(dict(pdfPage=n,file=filename,sha256=sha(out),baseReferences=ref,renderCheck=check))
                g=group['airport'] if group else (ref[0].split('-')[1] if ref else None)
                if g in base:
                    b=norm(source[n-1]); scores=sorted([(sim(b,v),c) for c,v in base[g]],key=lambda x:x[0],reverse=True)[:3]
                    result['comparisons'].append(dict(id=id,pdfPage=n,airport=g,baseRefs=ref,visualCandidates=[dict(score=round(score,4),labels=c['labels'],title=c['title'],file=c['f']) for score,c in scores]))
    (a.out/'bundle.review.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print('SUP docs',len(result['documents']),'split pages',sum(len(d['pages']) for d in result['documents']),'comparisons',len(result['comparisons']))
if __name__=='__main__':main()
