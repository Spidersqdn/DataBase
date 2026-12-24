"""CAAM ENR 6-3 chart-specific raster georeference for review, not navigation.
Only published vector graticule ticks are used; no guessed coordinate labels.
Actual chart PDFs and derived tiles stay in authorized private storage."""
import argparse, hashlib, io, json, math
from pathlib import Path
import pymupdf, numpy as np
from PIL import Image,ImageDraw
from scipy.ndimage import map_coordinates
from scipy.optimize import root
from pmtiles.writer import Writer
from pmtiles.tile import zxy_to_tileid,TileType,Compression
SOURCE='https://aip.caam.gov.my/aip/eAIP/2026-11-03/graphics/288678.pdf'
# Source chart frame and inset measured from the actual rendered sheet, PDF points.
FRAME=(607.5,230.5,3324.5,1679.5)
INSET=(2811.0,1096.0,3310.0,1674.5)
# Seed locations only used to identify the published grid marks in vector paths.
# They are not final fit points. Actual tick endpoints are recovered from source.
SEEDS=[
(95,10,828.35,338.32),(100,10,1322.49,344.07),(105,10,1816.66,346.67),(110,10,2310.84,345.96),(115,10,2804.95,342.17),
(95,5,820.88,835.35),(100,5,1318.70,841.04),(105,5,1815.69,843.59),(110,5,2313.09,843.01),(115,5,2810.06,839.16),
(95,0,813.42,1331.76),(100,0,1314.11,1337.39),(105,0,1814.78,1339.93),(110,0,2315.34,1339.36)]
def terms(lon,lat,degree=3):
 x=(np.asarray(lon)-105)/10;y=(np.asarray(lat)-5)/5
 return np.stack([x**i*y**j for i in range(degree+1) for j in range(degree+1-i)],axis=-1)
def fit(points,degree):
 a=np.array(points,float);return np.linalg.lstsq(terms(a[:,0],a[:,1],degree),a[:,2:4],rcond=None)[0]
def forward(lon,lat,coef,degree):
 return terms(lon,lat,degree)@coef
def inside(x,y,margin=0):
 x0,y0,x1,y1=FRAME
 return x0+margin<x<x1-margin and y0+margin<y<y1-margin and not (INSET[0]<=x<=INSET[2] and INSET[1]<=y<=INSET[3])
def recover(page):
 h=[];v=[];mer=[];par=[];excluded=[]
 for dr in page.get_drawings():
  c=dr.get('color');w=dr.get('width') or 0
  if c is None or max(c)>.025 or not (1.8<w<2.2 or 0.40<w<0.55):continue
  for it in dr['items']:
   # Actual graticule parallels are long shallow Bezier curves, not tick endpoints.
   if it[0]=='c' and abs(it[-1].x-it[1].x)>200 and abs(it[-1].y-it[1].y)<40:
    points=np.array([(q.x,q.y) for q in it[1:]])
    t=np.linspace(0,1,4001)[:,None]
    sample=(1-t)**3*points[0]+3*(1-t)**2*t*points[1]+3*(1-t)*t**2*points[2]+t**3*points[3]
    par.append(sample[np.argsort(sample[:,0])])
   if it[0]!='l':continue
   a,b=it[1:3];dx=b.x-a.x;dy=b.y-a.y
   if 15.0<abs(dx)<20.5 and abs(dy)<1.2:
    # left endpoint of the east-facing latitude tick on meridians
    q=a if a.x<b.x else b;h.append((q.x,q.y))
   if 15.0<abs(dy)<20.5 and abs(dx)<1.2:
    # lower endpoint of north-facing longitude tick on parallels
    q=a if a.y>b.y else b;v.append((q.x,q.y))
   if abs(dy)>120 and abs(dx)<.06*abs(dy):mer.append((a.x,a.y,b.x,b.y))
 initial=fit(SEEDS,2);found={}
 def near(q,points,r):
  hits=[(math.hypot(x-q[0],y-q[1]),x,y) for x,y in points if abs(x-q[0])<=r and abs(y-q[1])<=r]
  if not hits:return None
  d,x,y=min(hits)
  if d>r:return None
  # Dedup identical overdrawn strokes; refuse genuinely competing endpoints.
  if any(math.hypot(x-a,y-b)>0.7 and z<d+0.6 for z,a,b in hits):return None
  return x,y
 for lon in (95,100,105,110,115):
  for lat in np.arange(-3,11.01,.5):
   q=forward(lon,lat,initial,2)
   if not inside(*q,3):continue
   p=near(q,h,3.2)
   if p is None:continue
   x,y=p
   # Need a meridian stroke through or very close to the tick; no arbitrary black line.
   evidence=[abs(a+(y-b)*(c-a)/(d-b)-x) for a,b,c,d in mer if min(b,d)-8<y<max(b,d)+8]
   if not evidence or min(evidence)>1.1:continue
   found[(float(lon),float(lat))]=(x,y,'latitude tick')
 for lat in (0,5,10):
  for lon in np.arange(93,120.01,.5):
   q=forward(lon,lat,initial,2)
   if not inside(*q,3):continue
   p=near(q,v,3.2)
   if p is None:continue
   # A tick must actually meet a published parallel. Detached endpoints are not GCPs.
   x,y=p
   distances=[abs(np.interp(x,s[:,0],s[:,1])-y) for s in par if s[0,0]<=x<=s[-1,0]]
   if not distances or min(distances)>.8:
    excluded.append({'lon':float(lon),'lat':float(lat),'pdfX':x,'pdfY':y,'reason':'Tick endpoint does not meet source parallel within 0.8 PDF pt','nearestParallelDistancePt':min(distances) if distances else None})
    continue
   key=(float(lon),float(lat))
   if key in found:
    if math.hypot(found[key][0]-p[0],found[key][1]-p[1])>1.1:continue
    # prefer latitude tick observed directly on meridian
   else:found[key]=(*p,'longitude tick')
 points=[[lon,lat,x,y] for (lon,lat),(x,y,t) in sorted(found.items())]
 types=[t for _,(_,_,t) in sorted(found.items())]
 if len(points)<40:raise ValueError(f'Only {len(points)} source grid control points')
 return points,types,excluded
def error_nm(actual,xy,coef,degree):
 # Convert image-space residual to local geographic displacement using model Jacobian.
 lon,lat=actual[:2];p=np.array(xy)-np.array(actual[2:4])
 h=1e-4;base=forward(lon,lat,coef,degree)
 J=np.column_stack(((forward(lon+h,lat,coef,degree)-base)/h,(forward(lon,lat+h,coef,degree)-base)/h))
 d=np.linalg.solve(J,p)
 return float(math.hypot(d[0]*60*math.cos(math.radians(lat)),d[1]*60))
def validate(points):
 a=np.array(points,float)
 # Spatially distributed holdout (about 20%) and full fit; keep conservative rejection.
 errors=[]
 for degree in (2,3):
  tr=a[np.arange(len(a))%5!=0];te=a[np.arange(len(a))%5==0];coef=fit(tr,degree)
  err=[error_nm(row,forward(*row[:2],coef,degree),coef,degree) for row in te]
  errors.append((float(np.sqrt(np.mean(np.square(err)))),max(err),degree))
 rms,mx,degree=min(errors)
 if rms>.5 or mx>1.2:raise ValueError(f'Graticule holdout insufficient: RMS={rms:.3f} NM max={mx:.3f} NM')
 coef=fit(a,degree)
 final=[error_nm(row,forward(*row[:2],coef,degree),coef,degree) for row in a]
 print(f'{len(a)} verified source-grid ticks; degree={degree}, holdout RMS={rms:.3f} NM max={mx:.3f} NM; full RMS={np.sqrt(np.mean(np.square(final))):.3f} NM')
 return coef,degree,dict(holdoutRmsNM=rms,holdoutMaxNM=mx,fullRmsNM=float(np.sqrt(np.mean(np.square(final)))),fullMaxNM=max(final),modelTrials=[dict(degree=d,rmsNM=r,maxNM=m) for r,m,d in errors])
def inv(x,y,coef,degree):
 q=root(lambda z:forward(z[0],z[1],coef,degree)-[x,y],[105+(x-1816)/100,5+(840-y)/100])
 if not q.success or np.linalg.norm(q.fun)>.05:raise ValueError('Cannot invert chart warp')
 return list(map(float,q.x))
def tile_latlon(z,tx,ty):
 s=256*2**z
 xx=(tx*256+np.arange(256)+.5)/s
 yy=(ty*256+np.arange(256)+.5)/s
 lon=xx*360-180;lat=np.rad2deg(np.arctan(np.sinh(np.pi*(1-2*yy))))
 return np.meshgrid(lon,lat)
def tile_xy(lon,lat,z):
 n=2**z;return (lon+180)/360*n,(1-math.asinh(math.tan(math.radians(lat)))/math.pi)/2*n
Image.MAX_IMAGE_PIXELS=None
def render_tiles(page,coef,degree,out,report,zmin,zmax,dpi=650):
 from concurrent.futures import ThreadPoolExecutor
 x0,y0,x1,y1=FRAME
 # Render chart main frame in 2x2 clips so high DPI stays below MuPDF single-pixmap limits.
 sc=dpi/72
 gx0,gy0=math.floor(x0*sc),math.floor(y0*sc)
 gx1,gy1=math.ceil(x1*sc),math.ceil(y1*sc)
 orig_w,orig_h=gx1-gx0,gy1-gy0
 pixorigin=(gx0,gy0)
 cur=Image.new('RGB',(orig_w,orig_h),(255,255,255))
 xm,ym=(x0+x1)/2,(y0+y1)/2
 for rx0,rx1 in ((x0,xm),(xm,x1)):
  for ry0,ry1 in ((y0,ym),(ym,y1)):
   pix=page.get_pixmap(matrix=pymupdf.Matrix(sc,sc),clip=pymupdf.Rect(rx0,ry0,rx1,ry1),colorspace=pymupdf.csRGB,alpha=False)
   cur.paste(Image.frombytes('RGB',(pix.width,pix.height),pix.samples),(pix.x-gx0,pix.y-gy0))
   del pix
 frame=[inv(x,y,coef,degree) for x,y in
  [(x,y0) for x in np.linspace(x0,x1,17)]+[(x1,y) for y in np.linspace(y0,y1,17)]+[(x,y1) for x in np.linspace(x1,x0,17)]+[(x0,y) for y in np.linspace(y1,y0,17)]]
 w,s=np.min(frame,axis=0);e,n=np.max(frame,axis=0)
 if not (90<w<96 and 118<e<123 and -5<s<0 and 10<n<13):raise ValueError('Unexpected chart coverage')
 report['bounds']=[float(w),float(s),float(e),float(n)];report['frameLonLat']=frame
 alltiles=[]
 for z in range(zmax,zmin-1,-1):
  # Top-down pyramid: downsample by 2x per zoom step to save memory and prevent aliasing.
  if z<zmax:
   cur=cur.resize((max(1,cur.width//2),max(1,cur.height//2)),Image.Resampling.LANCZOS)
  a=np.asarray(cur);sx=cur.width/orig_w;sy=cur.height/orig_h
  xt0,yt1=tile_xy(w,s,z);xt1,yt0=tile_xy(e,n,z)
  jobs=[(tx,ty) for ty in range(math.floor(yt0),math.floor(yt1)+1) for tx in range(math.floor(xt0),math.floor(xt1)+1)]
  def build_one(job):
   tx,ty=job
   lon,lat=tile_latlon(z,tx,ty);xy=forward(lon,lat,coef,degree);X,Y=xy[...,0],xy[...,1]
   good=(X>=x0)&(X<=x1)&(Y>=y0)&(Y<=y1)&~((X>=INSET[0])&(X<=INSET[2])&(Y>=INSET[1])&(Y<=INSET[3]))
   if not good.any():return None
   px=(X*sc-pixorigin[0])*sx;py=(Y*sc-pixorigin[1])*sy
   chans=[map_coordinates(a[...,c],[py,px],order=1,mode='constant',cval=255) for c in range(3)]
   rgba=np.dstack(chans+[good.astype(np.uint8)*255]);rgba[~good,:3]=255
   buf=io.BytesIO();Image.fromarray(rgba,'RGBA').save(buf,'WEBP',lossless=False,quality=86,method=2)
   return (zxy_to_tileid(z,tx,ty),buf.getvalue())
  with ThreadPoolExecutor(max_workers=4) as ex:
   res=[r for r in ex.map(build_one,jobs) if r is not None]
  alltiles.extend(res);del a
  print(f'z{z} {len(res)} tiles',flush=True)
 alltiles.sort()
 tmp=out.with_suffix('.tmp')
 with tmp.open('wb') as fp:
  writer=Writer(fp)
  for tid,tile in alltiles:writer.write_tile(tid,tile)
  writer.finalize(dict(tile_type=TileType.WEBP,tile_compression=Compression.NONE,min_zoom=zmin,max_zoom=zmax,min_lon_e7=int(w*1e7),min_lat_e7=int(s*1e7),max_lon_e7=int(e*1e7),max_lat_e7=int(n*1e7),center_zoom=6,center_lon_e7=int((w+e)/2*1e7),center_lat_e7=int((s+n)/2*1e7)),dict(name='ENROUTE CHART - MALAYSIAN AIRSPACE - ICAO (REVIEW ONLY)',attribution='CAAM AIP Malaysia ENR 6-3',source=SOURCE,frame=frame,reviewRequired=True,releaseReady=False,maskedInset=True))
 tmp.replace(out)
 report['pmtiles']={'bytes':out.stat().st_size,'tileCount':len(alltiles),'minZoom':zmin,'maxZoom':zmax,'dpi':dpi,'sha256':hashlib.sha256(out.read_bytes()).hexdigest()}
 print(f'{out.name} {out.stat().st_size} bytes',flush=True)
def main():
 ap=argparse.ArgumentParser();ap.add_argument('pdf',type=Path);ap.add_argument('out',type=Path);ap.add_argument('--zmin',type=int,default=5);ap.add_argument('--zmax',type=int,default=11);ap.add_argument('--dpi',type=int,default=650);ap.add_argument('--fit-only',action='store_true');a=ap.parse_args()
 with pymupdf.open(a.pdf) as doc:
  if len(doc)!=1 or (round(doc[0].rect.width),round(doc[0].rect.height))!=(3454,1845):raise ValueError('Unexpected ENR 6-3 sheet size')
  page=doc[0];pts,types,excluded=recover(page);coef,degree,stats=validate(pts)
  report=dict(source=SOURCE,effectiveDate='2026-11-03',chartDate='2025-09-09',sourceSha256=hashlib.sha256(a.pdf.read_bytes()).hexdigest(),status='review-only',releaseReady=False,controlPoints=[{'lon':p[0],'lat':p[1],'pdfX':p[2],'pdfY':p[3],'source':t} for p,t in zip(pts,types)],polynomialDegree=degree,coefficients=coef.tolist(),normalization={'lonOffset':105,'lonScale':10,'latOffset':5,'latScale':5},fitValidation=stats,chartFramePdfPoints=FRAME,maskedTablePdfPoints=INSET,limitations='Graticule validation only; independent real-world control points and visual review still required; not for navigation.')
  report['rejectedDetachedTicks']=excluded
  # Local review illustration, never upload CAAM chart image to public repo.
  pix=page.get_pixmap(matrix=pymupdf.Matrix(.8,.8),colorspace=pymupdf.csRGB);im=Image.frombytes('RGB',(pix.width,pix.height),pix.samples);d=ImageDraw.Draw(im)
  for lon,lat,x,y in pts:
   px=x*.8;py=y*.8;d.ellipse((px-3,py-3,px+3,py+3),outline='#f00000',width=2)
  im.save(a.out.with_name('enroute-georef.preview.png'))
  if not a.fit_only:render_tiles(page,coef,degree,a.out,report,a.zmin,a.zmax,dpi=a.dpi)
  a.out.with_name('enroute-georef.review.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
if __name__=='__main__':main()


