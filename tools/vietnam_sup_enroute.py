"""Build review PMTiles from superseding ERC-1 / ERC-2 supplement charts.
ERC-2 scan is registered against the labeled base-chart graticule, not assumed
to share the same PDF pixel origin. The two PDFs remain authoritative.
"""
import argparse, hashlib, json
from pathlib import Path
import fitz, numpy as np
from scipy.signal import fftconvolve
from scipy.ndimage import uniform_filter
from vietnam_enroute_review import extract, project, make_tiles
import vietnam_enroute_review as enr

def pix(page,scale=2):
    p=page.get_pixmap(matrix=fitz.Matrix(scale,scale),colorspace=fitz.csGRAY,alpha=False)
    return np.frombuffer(p.samples,dtype=np.uint8).reshape(p.height,p.width).astype(np.float32)

def register_south(base, page, source):
    old,new=pix(base),pix(page)
    found=[]
    for lon,lat,x,y in source["gcps"]:
        if (lon<106 and lat>13) or lat==7 or lon==103:continue
        cx,cy=round(2*x),round(2*y); R,W=38,75
        patch=old[cy-R:cy+R+1,cx-R:cx+R+1].copy()
        if patch.shape!=(2*R+1,)*2 or patch.std()<1:continue
        px,py=cx+124,cy+104
        l,t=px-W-R,py-W-R
        search=new[t:py+W+R+1,l:px+W+R+1]
        if search.shape!=(2*(W+R)+1,)*2:continue
        patch-=patch.mean()
        cross=fftconvolve(search,patch[::-1,::-1],mode="valid")
        mean=uniform_filter(search,size=2*R+1)[R:-R,R:-R]
        sq=uniform_filter(search**2,size=2*R+1)[R:-R,R:-R]
        score=cross/(np.sqrt(np.maximum(sq-mean**2,.0001))*patch.std()*patch.size)
        iy,ix=np.unravel_index(score.argmax(),score.shape)
        X,Y=(l+ix+R+(2*x-cx))/2,(t+iy+R+(2*y-cy))/2
        # Reject local mismatches independently of the fitted model. These
        # tolerances are pinned to the visually inspected matching grid.
        if score[iy,ix]>.55 and abs(X-x-61)<3 and abs(Y-y-58.7)<3:
            found.append([lon,lat,x,y,X,Y,float(score[iy,ix])])
    d=np.array(found)
    if len(d)<60 or len(set(d[:,0]))<8 or len(set(d[:,1]))<7:raise ValueError("insufficient registration controls")
    train=np.array([(int(x[0]+x[1])%3)!=0 for x in d])
    xy=np.c_[np.array([project(*x[:2]) for x in d]),np.ones(len(d))]
    af=np.linalg.lstsq(xy[train],d[train,4:6],rcond=None)[0]
    e=np.linalg.norm(xy[~train]@af-d[~train,4:6],axis=1)/np.linalg.svd(af[:2],compute_uv=False).min()/1852
    rms,mx=float(np.sqrt(np.mean(e**2))),float(e.max())
    if rms>.15 or mx>.25:raise ValueError(f"ERC-2 holdout {rms}/{mx} NM")
    # Determine map frame from the measured translation/scale of the grid.
    oldxy=np.c_[d[train,2:4],np.ones(train.sum())]
    relative=np.linalg.lstsq(oldxy,d[train,4:6],rcond=None)[0]
    x0,y0,x1,y1=source["bounds"]
    corners=np.array([[x0,y0,1],[x1,y1,1]])@relative
    bounds=[*corners[0],*corners[1]]
    return dict(page=2,affine=af.tolist(),bounds=bounds,holdoutRmsNM=rms,holdoutMaxNM=mx,
                fitPoints=int(train.sum()),holdoutPoints=int((~train).sum()),matchedControls=d.tolist(),
                method="normalized grayscale template matching on labeled base graticule, held-out LCC fit")

def build(src,manifest,base,out,fit_only=False):
    out.mkdir(parents=True,exist_ok=False)
    m=json.loads(manifest.read_text()); e={r["id"]:r for r in m["records"]}
    sources=[]
    with fitz.open() as merged:
        for id in ("46/26","63/26"):
            rec=e[id];f=src/(id.replace("/","-")+".pdf")
            if rec["listingStatus"]!="listed-valid" or rec["coverEffectiveDate"]>"2026-12-24":raise ValueError("source status")
            if hashlib.sha256(f.read_bytes()).hexdigest()!=rec["sha256"]:raise ValueError("source hash")
            with fitz.open(f) as doc:
                if len(doc)!=2:raise ValueError("unexpected chart pages")
                before=doc[1].get_pixmap(matrix=fitz.Matrix(.3,.3),alpha=False).samples
                merged.insert_pdf(doc,from_page=1,to_page=1)
                if merged[-1].get_pixmap(matrix=fitz.Matrix(.3,.3),alpha=False).samples!=before:raise ValueError("chart copy rendering changed")
            sources.append(dict(id=id,source=rec["pdf"],sha256=rec["sha256"],page=2))
        path=out/"ERC-supplement.review.pdf"
        merged.save(path)
        with fitz.open(base) as b:
            reference=extract(b[1])
            north=extract(merged[0]);south=register_south(b[1],merged[1],reference)
        report=dict(code="VN",effectiveDate="2026-12-24",releaseReady=False,notForNavigation=True,
                    applicabilityVerified=False,sourceScope="SUP 46/26 and 63/26 replacement charts",sources=sources,
                    pdfSHA256=hashlib.sha256(path.read_bytes()).hexdigest(),pages=[north,south])
        # Source-specific mask rectangles visually checked against rendered sheets.
        enr.MASKS=[[(2475,167,3238,808),(475,2134,1025,2280)],
                   [(365,123,904,617),(1914,1509,2302,1613)]]
        if not fit_only:make_tiles(merged,report,out,5,11,300)
        (out/"enroute-supplement.georef.review.json").write_text(json.dumps(report,indent=2))
        print(json.dumps(dict(sources=[x["id"] for x in sources],rms=[p["holdoutRmsNM"] for p in report["pages"]],max=[p["holdoutMaxNM"] for p in report["pages"]],pmtiles=report.get("pmtiles"),releaseReady=False)))
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("src",type=Path);p.add_argument("manifest",type=Path);p.add_argument("base",type=Path);p.add_argument("out",type=Path);p.add_argument("--fit-only",action="store_true");a=p.parse_args();build(a.src,a.manifest,a.base,a.out,a.fit_only)
