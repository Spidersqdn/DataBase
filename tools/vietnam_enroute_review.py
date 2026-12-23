import fitz, numpy as np, json, math, hashlib, sys, argparse, io
from PIL import Image
from scipy.ndimage import map_coordinates
from pathlib import Path
A=6378137.; E=math.sqrt(1-(1-1/298.257223563)**2)
def t(lat): return np.tan(np.pi/4-lat/2)/((1-E*np.sin(lat))/(1+E*np.sin(lat)))**(E/2)
def m(lat): return np.cos(lat)/np.sqrt(1-E*E*np.sin(lat)**2)
p1,p2=np.radians([19+39/60,12+17/60]); N=np.log(m(p1)/m(p2))/np.log(t(p1)/t(p2)); F=m(p1)/(N*t(p1)**N)
def project(lon,lat):
 rho=A*F*t(np.radians(lat))**N; theta=N*np.radians(lon-106.75)
 return rho*np.sin(theta), A*F*t(np.radians(16))**N-rho*np.cos(theta)
def intersect(a,b,c,d):
 a,b,c,d=map(lambda v:np.array(v,dtype=float),(a,b,c,d))
 mat=np.column_stack([b-a,c-d])
 try: u,v=np.linalg.solve(mat,c-a)
 except np.linalg.LinAlgError: return None
 if -1e-6<=u<=1+1e-6 and -1e-6<=v<=1+1e-6:return a+u*(b-a)
def extract(page):
 h={};v={}
 for d in page.get_drawings():
  x0,y0,x1,y1=d['rect']; k=tuple(round(x,2) for x in d['rect']); items=d['items']
  if x1-x0>1600 and 10<y1-y0<80 and len(items)==7 and all(i[0]=='l' for i in items): h[k]=items
  if y1-y0>1300 and 1<x1-x0<100 and len(items)==1 and items[0][0]=='l': v[k]=items
 h=sorted(h.items(),key=lambda x:x[0][1]); v=sorted(v.items(),key=lambda x:x[0][0])
 assert len(h)==9 and len(v)==12,(len(h),len(v))
 lat0,lon0=((23,102),(15,103))[page.number]
 # Verify actual PDF declares the projection and all labeled meridians.
 words=[w[4] for w in page.get_text('words')]
 assert all(f"{i}°00'E" in words for i in range(lon0,lon0+12))
 assert all(f"{i:02}°" in words or f"{i}°" in words for i in range(lat0-8,lat0+1))
 assert 'LAMBERT CONFORMAL CONIC PROJECTION' in page.get_text()
 assert "STANDARD PARALLELS 19°39' N  AND 12°17' N" in page.get_text()
 gcps=[]
 for i,(_,lines) in enumerate(h):
  for j,(_,vert) in enumerate(v):
   solutions=[p for seg in lines if (p:=intersect(seg[1],seg[2],vert[0][1],vert[0][2])) is not None]
   assert len(solutions)==1,(i,j,len(solutions))
   gcps.append((lon0+j,lat0-i,*solutions[0],i,j))
 fit=[];check=[]
 for lon,lat,x,y,i,j in gcps:
  (check if (i+j)%3==0 else fit).append((lon,lat,x,y))
 def xy(v):
  q=np.array([project(lon,lat) for lon,lat,*_ in v]); return np.column_stack((q,np.ones(len(q))))
 af=np.linalg.lstsq(xy(fit),np.array(fit)[:,2:4],rcond=None)[0]
 for n,vv in [('fit',fit),('holdout',check)]:
  res=np.linalg.norm(xy(vv)@af-np.array(vv)[:,2:4],axis=1)
  print(page.number+1,n,'max pt',res.max(),'rms',np.sqrt(np.mean(res**2)))
 res=np.linalg.norm(xy(check)@af-np.array(check)[:,2:4],axis=1)
 scale=np.linalg.svd(af[:2],compute_uv=False).min()
 rms=float(np.sqrt(np.mean(res**2))/scale/1852); mx=float(res.max()/scale/1852)
 if rms>.15 or mx>.25: raise ValueError(f'Grid holdout RMS {rms} NM / max {mx} NM')
 print('affine',af.tolist(), 'holdout RMS/max NM',rms,mx)
 # map frame excludes legend and margins
 bounds=[h[0][0][0],v[0][0][1],h[0][0][2],v[0][0][3]]
 return dict(page=page.number+1,affine=af.tolist(),bounds=bounds,holdoutRmsNM=rms,holdoutMaxNM=mx,gcps=[list(x[:4]) for x in gcps])
# Table and scale boxes measured from the two rendered original sheets.
# Omit them from the geospatial overlay, preserve them in the source PDFs.
MASKS=[[(1680,61,2218,510),(282,1445,669,1540)],[(306,67,841,532),(1855,1452,2237,1549)]]
SOURCES=[
 ('188531','c25d7be403aaafe073ce92a179325ef9c2e20279e2f52a484e63dd8d3fa20342'),
 ('169715','9a33ec77cea947d88a381cda4b5246f4c4dafb0b3eac062dd5fccf0ee7489240')]
def inverse(x,y,coef):
 q=(np.array([x,y])-coef[2])@np.linalg.inv(coef[:2])
 rho0=A*F*t(np.radians(16))**N
 rho=np.hypot(q[0],rho0-q[1])
 theta=np.arctan2(q[0],rho0-q[1]); tt=(rho/(A*F))**(1/N)
 phi=np.pi/2-2*np.arctan(tt)
 for _ in range(8):
  phi=np.pi/2-2*np.arctan(tt*((1-E*np.sin(phi))/(1+E*np.sin(phi)))**(E/2))
 return [float(np.degrees(theta/N)+106.75),float(np.degrees(phi))]
def load_sources(out):
 from vietnam_charts_review import fetch, BASE, page_fingerprint
 with fitz.open() as merged:
  for name,sha in SOURCES:
   raw=fetch(BASE+'graphics/'+name)
   if hashlib.sha256(raw).hexdigest()!=sha:raise ValueError('Pinned chart source changed: '+name)
   with fitz.open(stream=raw,filetype='pdf') as doc:
    if len(doc)!=1:raise ValueError('Unexpected sheet page count')
    before=page_fingerprint(doc[0])
    merged.insert_pdf(doc)
    if page_fingerprint(merged[-1])!=before:raise ValueError('Source and copied PDF differ')
  merged.save(out)
def tile_xy(lon,lat,z):
 n=2**z;return (lon+180)/360*n,(1-math.asinh(math.tan(math.radians(lat)))/math.pi)/2*n
def grid(tx,ty,z):
 s=256*2**z
 lon=(tx*256+np.arange(256)+.5)/s*360-180
 lat=np.degrees(np.arctan(np.sinh(np.pi*(1-2*(ty*256+np.arange(256)+.5)/s))))
 return np.meshgrid(lon,lat)
def sample(sheet,lon,lat):
 E,N=project(lon,lat)
 coef=sheet['coef']; X=E*coef[0,0]+N*coef[1,0]+coef[2,0];Y=E*coef[0,1]+N*coef[1,1]+coef[2,1]
 x0,y0,x1,y1=sheet['bounds']
 good=(X>=x0)&(X<=x1)&(Y>=y0)&(Y<=y1)
 for a,b,c,d in sheet['masks']:good&=~((X>=a)&(X<=c)&(Y>=b)&(Y<=d))
 return X,Y,good
def make_tiles(doc,report,out,zmin,zmax,dpi):
 from pmtiles.writer import Writer
 from pmtiles.tile import zxy_to_tileid,TileType,Compression
 sheets=[];allbounds=[]
 for p,g in zip(doc,report['pages']):
  coef=np.array(g['affine']);x0,y0,x1,y1=g['bounds']
  frame=[inverse(x,y,coef) for x,y in [(x,y0) for x in np.linspace(x0,x1,21)]+[(x,y1) for x in np.linspace(x0,x1,21)]+[(x0,y) for y in np.linspace(y0,y1,21)]+[(x1,y) for y in np.linspace(y0,y1,21)]]
  allbounds.extend(frame); sc=dpi/72
  pix=p.get_pixmap(matrix=fitz.Matrix(sc,sc),clip=fitz.Rect(*g['bounds']),colorspace=fitz.csRGB,alpha=False)
  arr=np.array(Image.frombytes('RGB',(pix.width,pix.height),pix.samples))
  sheets.append(dict(coef=coef,bounds=g['bounds'],masks=MASKS[p.number],arr=arr,origin=(pix.x,pix.y),sc=sc))
  g['frameLonLat']=frame;g['maskedPdfRects']=MASKS[p.number]
 west,south=np.min(allbounds,axis=0);east,north=np.max(allbounds,axis=0)
 if not (100<west<102 and 6<south<8 and 114<east<116 and 23<north<25):raise ValueError(f'Unexpected coverage {west,south,east,north}')
 report['bounds']=[float(west),float(south),float(east),float(north)]
 tiles=[];counts={}
 for z in range(zmin,zmax+1):
  # Downsample source for low zoom; exact coordinates use scaled pixel origin.
  factor=min(1,2**(z-zmax)); imgs=[]
  for sh in sheets:
   arr=sh['arr'];im=Image.fromarray(arr)
   if factor<1:im=im.resize((max(1,round(im.width*factor)),max(1,round(im.height*factor))),Image.Resampling.LANCZOS)
   imgs.append((np.asarray(im),im.width/arr.shape[1],im.height/arr.shape[0]))
  x0,y1=tile_xy(west,south,z);x1,y0=tile_xy(east,north,z)
  count=0
  for ty in range(math.floor(y0),math.floor(y1)+1):
   for tx in range(math.floor(x0),math.floor(x1)+1):
    lon,lat=grid(tx,ty,z)
    hits=[sample(sh,lon,lat) for sh in sheets]
    # North sheet above 15.5N; south below, fall back to other sheet if masked.
    use0=hits[0][2]&((lat>=15.5)|~hits[1][2]);use1=hits[1][2]&~use0
    if not (use0|use1).any():continue
    rgba=np.full((256,256,4),255,dtype=np.uint8);rgba[...,3]=0
    for sh,(arr,sx,sy),(X,Y,_),use in zip(sheets,imgs,hits,[use0,use1]):
     if not use.any():continue
     px=(X[use]*sh['sc']-sh['origin'][0])*sx
     py=(Y[use]*sh['sc']-sh['origin'][1])*sy
     for c in range(3):rgba[...,c][use]=map_coordinates(arr[...,c],[py,px],order=1,mode='nearest')
     rgba[...,3][use]=255
    b=io.BytesIO();Image.fromarray(rgba).save(b,'WEBP',quality=90,method=3)
    tiles.append((zxy_to_tileid(z,tx,ty),b.getvalue()));count+=1
  counts[str(z)]=count;print('zoom',z,count,'tiles',flush=True)
 tiles.sort()
 target=out/'enroute.review.pmtiles';tmp=target.with_suffix('.tmp')
 with tmp.open('wb') as fp:
  writer=Writer(fp)
  for tid,data in tiles:writer.write_tile(tid,data)
  writer.finalize(dict(tile_type=TileType.WEBP,tile_compression=Compression.NONE,min_zoom=zmin,max_zoom=zmax,min_lon_e7=math.floor(west*1e7),min_lat_e7=math.floor(south*1e7),max_lon_e7=math.ceil(east*1e7),max_lat_e7=math.ceil(north*1e7),center_zoom=6,center_lon_e7=int((west+east)/2*1e7),center_lat_e7=int((south+north)/2*1e7)),dict(name='Vietnam ERC-1 / ERC-2 (REVIEW ONLY)',attribution='VATM Viet Nam AIP ENR 6',reviewRequired=True,releaseReady=False,notForNavigation=True))
 tmp.replace(target)
 report['pmtiles']=dict(bytes=target.stat().st_size,sha256=hashlib.sha256(target.read_bytes()).hexdigest(),tileCounts=counts,zoom=[zmin,zmax])
def main():
 ap=argparse.ArgumentParser(description='Validate and tile the two pinned Vietnam AIP ERC charts for review only')
 ap.add_argument('out',type=Path);ap.add_argument('--pdf',type=Path);ap.add_argument('--fit-only',action='store_true')
 ap.add_argument('--zmin',type=int,default=5);ap.add_argument('--zmax',type=int,default=11);ap.add_argument('--dpi',type=int,default=300)
 args=ap.parse_args();args.out.mkdir(parents=True,exist_ok=False)
 p=args.pdf or args.out/'ENR.source.pdf'
 if not args.pdf:load_sources(p)
 report=dict(sourceSHA256=hashlib.sha256(p.read_bytes()).hexdigest(),sourceGraphics=SOURCES,effectiveDate='2026-12-24',releaseReady=False,notForNavigation=True,projection='Lambert conformal conic, WGS84, 19°39 N / 12°17 N',seamLatitude=15.5,status='review-only')
 with fitz.open(p) as doc:
  if len(doc)!=2:raise ValueError('Expected ERC-1 and ERC-2')
  report['pages']=[extract(page) for page in doc]
  if not args.fit_only:make_tiles(doc,report,args.out,args.zmin,args.zmax,args.dpi)
 (args.out/'enroute.georef.review.json').write_text(json.dumps(report,indent=2))
 print(json.dumps({k:v for k,v in report.items() if k!='pages'}))
if __name__=='__main__':main()
