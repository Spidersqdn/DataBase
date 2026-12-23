"""Georeference Myanmar ENR 3.1 INTL and DOM source charts for private offline review.
Not a navigation product. Separate chart layers, never overlay or substitute the editions.
Requires PyMuPDF, NumPy, SciPy, Pillow, pyproj and pmtiles.
"""
import argparse,hashlib,io,fitz,numpy as np,json,math,re
from pathlib import Path
from PIL import Image
from scipy.ndimage import map_coordinates
from pmtiles.writer import Writer
from pmtiles.tile import zxy_to_tileid,TileType,Compression
from pmtiles.reader import Reader,MmapSource
from scipy.optimize import least_squares
from pyproj import Proj
SHEETS={
 'INTL':{'frame':(75.48,50.21,552.,819.89),'anchors':{'top':(83.40,88.,.5,29),'bottom':(80.76,88.5,.5,26),'left':(56.33,28.5,-.5,42),'right':(66.53,28.,-.5,41)},'central':93},
 'DOM':{'frame':(68.4,54.53,548.88,819.89),'anchors':{'top':(76.08,90.,.5,26),'bottom':(82.68,90.5,.5,24),'left':(70.25,28.5,-.5,38),'right':(55.85,28.5,-.5,38)},'central':93}}
def ticks(page,cfg):
 L,T,R,B=cfg['frame'];hits={e:set() for e in ('left','right','top','bottom')}
 for d in page.get_drawings():
  for it in d['items']:
   if it[0]!='l':continue
   a,b=it[1:];dx=b.x-a.x;dy=b.y-a.y
   if abs(dx)<.3 and 2.6<abs(dy)<7.5 and L<a.x<R:
    if abs(min(a.y,b.y)-T)<.2:hits['top'].add(round(a.x,2))
    if abs(max(a.y,b.y)-B)<.2:hits['bottom'].add(round(a.x,2))
   if abs(dy)<.3 and 2.6<abs(dx)<7.5 and T<a.y<B:
    if abs(min(a.x,b.x)-L)<.2:hits['left'].add(round(a.y,2))
    if abs(max(a.x,b.x)-R)<.2:hits['right'].add(round(a.y,2))
 points=[]
 for side,vals in hits.items():
  pos,base,step,count=cfg['anchors'][side];vals=sorted(vals)
  print(side,len(vals),vals[0],vals[-1], 'expected',count)
  assert len(vals)==count and abs(vals[0]-pos)<.1,(side,vals)
  for i,v in enumerate(vals):
   x,y={'left':(L,v),'right':(R,v),'top':(v,T),'bottom':(v,B)}[side]
   points.append([x,y,base+step*i,side])
 return points
def projection(params,kind):
 if kind=='tmerc':return Proj(proj='tmerc',lon_0=params[4],lat_0=0,ellps='WGS84')
 if kind=='lcc':return Proj(proj='lcc',lon_0=params[4],lat_0=0,lat_1=params[6],lat_2=params[7],ellps='WGS84')
def inv(params,kind,x,y):
 # pt per km, source y decreases north
 x=(x-params[0])/params[2]*1000;y=(params[1]-y)/params[3]*1000
 angle=params[5]
 X=x*np.cos(angle)-y*np.sin(angle);Y=x*np.sin(angle)+y*np.cos(angle)
 return projection(params,kind)(X,Y,inverse=True)
def fwd(params,kind,lon,lat):
 X,Y=projection(params,kind)(lon,lat);X=np.asarray(X);Y=np.asarray(Y)
 a=params[5];x=X*np.cos(a)+Y*np.sin(a);y=-X*np.sin(a)+Y*np.cos(a)
 return np.stack([params[0]+x*params[2]/1000,params[1]-y*params[3]/1000],-1)
def fit(pts,cfg,kind):
 pts=np.array(pts,dtype=object);x=pts[:,0].astype(float);y=pts[:,1].astype(float);v=pts[:,2].astype(float)
 lonaxis=np.isin(pts[:,3],['top','bottom'])
 def errors(p,idx):
  lo,la=inv(p,kind,x[idx],y[idx]);target=v[idx];islo=lonaxis[idx]
  return np.where(islo,(lo-target)*np.cos(np.radians(la)),la-target)*60
 initial=[245,1105,.335,.335,cfg['central'],0.]
 low=[-2000,500,.1,.1,85,-.15];high=[2000,2500,.8,.8,105,.15]
 if kind=='lcc':initial +=[10,30];low +=[1,3];high +=[45,55]
 train=np.arange(len(x))%5!=0;test=~train
 r=least_squares(lambda p:errors(p,train),initial,bounds=(low,high),max_nfev=300)
 if not r.success:raise ValueError('Projection fit did not converge')
 e=errors(r.x,test);print(kind,'holdout rms',np.sqrt((e**2).mean()),'max',abs(e).max(),r.x)
 r2=least_squares(lambda p:errors(p,np.ones(len(x),bool)),r.x,bounds=(low,high),max_nfev=300)
 e2=errors(r2.x,np.ones(len(x),bool));print('all rms',np.sqrt((e2**2).mean()),'max',abs(e2).max())
 return r2.x,dict(rmsNM=float(np.sqrt((e**2).mean())),maxNM=float(abs(e).max()),allRmsNM=float(np.sqrt((e2**2).mean())),allMaxNM=float(abs(e2).max()))
# Published symbols checked in the source vector artwork; bounding boxes are measured
# PDF points, not fitted coordinates. Triangle centroid is the waypoint symbol center.
SYMBOLS={
 'INTL':[
  ('ANSOS','route',None,[258.72,242.69,263.76,247.01],'triangle'),
  ('LSO','nav','VYLS',[404.64,258.17,409.68,262.37],'center'),
  ('BGO','nav','VYYY',[366.96,467.45,372.,471.65],'center'),
  ('PUMEK','route',None,[404.52,517.25,409.56,521.69],'triangle'),
  ('LATAD','route',None,[415.44,477.17,420.48,481.49],'triangle')],
 'DOM':[
  ('PT','nav','VYPT',[340.08,114.89,342.36,117.17],'center'),
  ('MKN','nav','VYMK',[338.76,192.41,343.8,196.61],'center'),
  ('MIA','nav','VYMD',[291.48,341.45,296.52,345.65],'center'),
  ('HHO','nav','VYHH',[322.92,379.49,327.96,383.69],'center'),
  ('NPT','nav','VYNT',[301.32,425.09,306.36,429.29],'center'),
  ('BGO','nav','VYYY',[315.,517.13,321.,522.29],'center'),
  ('STW','nav','VYSW',[174.6,405.41,180.6,410.57],'center'),
  ('KT','nav','VYKT',[401.76,809.57,404.04,811.85],'center'),
  ('BGN','nav','VYBG',[251.76,363.29,257.76,368.45],'center')]}
def dms(s):
 m=re.search(r'(\d{2})(\d{2})(\d{2}(?:\.\d+)?)N\s*(\d{3})(\d{2})(\d{2}(?:\.\d+)?)E',s or '')
 if not m:return None
 a,b,c,d,e,f=map(float,m.groups());return d+e/60+f/3600,a+b/60+c/3600
def check_interior(page,label,params,review):
 nav=json.loads((review/'airport-details.review.json').read_text())
 routes=json.loads((review/'routes.review.json').read_text())
 drawings=page.get_drawings();results=[]
 for ident,kind,icao,box,shape in SYMBOLS[label]:
  if not any(max(abs(a-b) for a,b in zip(d['rect'],box))<.08 for d in drawings):
   raise ValueError('Expected chart symbol vector bounding box missing: '+ident)
  x=(box[0]+box[2])/2
  y=(box[1]+2*box[3])/3 if shape=='triangle' else (box[1]+box[3])/2
  candidates=[]
  if kind=='nav':
   for t in nav['airports'][icao]:
    if t['kind']=='navigationAid':
     for row in t['rows']:
      if row[1]==ident and row[0] in ('NDB','DVOR/DME','VOR/DME') and dms(row[4]):
       candidates.append((row[0],dms(row[4]),t['source']))
   # A chart square is a VOR/DME (not a colocated NDB). Circle means NDB.
   ndb=ident in ('PT','KT')
   candidates=[c for c in candidates if (c[0]=='NDB')==ndb]
  else:
   for t in routes['routes']:
    for w in t['waypoints']:
     if w['name'].split()[0]==ident and w.get('latLon'):
      candidates.append((w['name'],tuple(w['latLon'][::-1]),t['source']))
  if not candidates:raise ValueError('Missing separate source coordinate '+ident)
  # Reject incompatible repeated coordinates rather than opportunistically choosing nearest symbol.
  coords={tuple(round(v,6) for v in c[1]) for c in candidates}
  if len(coords)!=1:raise ValueError('Conflicting separate source coordinates '+ident)
  typ,(lo,la),source=candidates[0];o,a=inv(params,'tmerc',x,y)
  err=math.hypot((o-lo)*60*math.cos(math.radians(la)),(a-la)*60)
  results.append({'ident':ident,'type':typ,'source':source,'lon':lo,'lat':la,'pdfSymbolCenter':[x,y],'errorNM':err})
 rms=math.sqrt(sum(x['errorNM']**2 for x in results)/len(results));mx=max(x['errorNM'] for x in results)
 print(label,'interior controls',len(results),'RMS',round(rms,3),'max',round(mx,3),flush=True)
 if rms>.6 or mx>1.2:raise ValueError('Interior symbol validation failed')
 return {'points':results,'rmsNM':rms,'maxNM':mx}
def tile_geo(z,tx,ty):
 n=256*2**z
 x=(tx*256+np.arange(256)+.5)/n;y=(ty*256+np.arange(256)+.5)/n
 return np.meshgrid(x*360-180,np.rad2deg(np.arctan(np.sinh(np.pi*(1-2*y)))))
def txy(lon,lat,z):
 n=2**z;return (lon+180)/360*n,(1-math.asinh(math.tan(math.radians(lat)))/math.pi)/2*n
def make_tiles(page,label,cfg,p,out,zmin,zmax,dpi):
 L,T,R,B=cfg['frame'];sc=dpi/72
 pix=page.get_pixmap(matrix=fitz.Matrix(sc,sc),clip=fitz.Rect(L,T,R,B),colorspace=fitz.csRGB,alpha=False)
 arr=np.frombuffer(pix.samples,dtype=np.uint8).reshape(pix.height,pix.width,3).copy()
 origin=(pix.x,pix.y);del pix
 frame=[]
 for (xa,ya),(xb,yb) in [((L,T),(R,T)),((R,T),(R,B)),((R,B),(L,B)),((L,B),(L,T))]:
  for t in np.linspace(0,1,32,endpoint=False):
   lon,lat=inv(p,'tmerc',xa+(xb-xa)*t,ya+(yb-ya)*t);frame.append([float(lon),float(lat)])
 w,s=np.min(frame,axis=0);e,n=np.max(frame,axis=0)
 if not (85<w<95 and 99<e<106 and 6<s<11 and 27<n<30):raise ValueError('Unexpected chart bounds')
 proj=projection(p,'tmerc');co,si=np.cos(p[5]),np.sin(p[5]);tiles=[];counts={}
 for z in range(zmin,zmax+1):
  rate=min(1.,2.**(z-zmax))
  if rate<1:
   im=np.asarray(Image.fromarray(arr).resize((max(1,round(arr.shape[1]*rate)),max(1,round(arr.shape[0]*rate))),Image.Resampling.LANCZOS))
  else:im=arr
  sx=im.shape[1]/arr.shape[1];sy=im.shape[0]/arr.shape[0]
  x0,y1=txy(w,s,z);x1,y0=txy(e,n,z);count=0
  for ty in range(math.floor(y0),math.floor(y1)+1):
   for tx in range(math.floor(x0),math.floor(x1)+1):
    lon,lat=tile_geo(z,tx,ty);X,Y=proj(lon,lat)
    x=p[0]+(X*co+Y*si)*p[2]/1000;y=p[1]-(-X*si+Y*co)*p[3]/1000
    good=(x>=L)&(x<R)&(y>=T)&(y<B)
    if not good.any():continue
    ix=(x*sc-origin[0]-.5)*sx;iy=(y*sc-origin[1]-.5)*sy
    rgba=np.dstack([map_coordinates(im[...,c],[iy,ix],order=1,mode='nearest',prefilter=False) for c in range(3)]+[good.astype('uint8')*255])
    rgba[~good,:3]=255
    buf=io.BytesIO();Image.fromarray(rgba,'RGBA').save(buf,'WEBP',quality=90,method=2)
    tiles.append((zxy_to_tileid(z,tx,ty),buf.getvalue(),z,tx,ty));count+=1
  counts[str(z)]=count;print(label,'z',z,'tiles',count,flush=True)
 tiles.sort(key=lambda t:t[0])
 with out.open('wb') as f:
  wr=Writer(f)
  for tid,data,*_ in tiles:wr.write_tile(tid,data)
  wr.finalize({'tile_type':TileType.WEBP,'tile_compression':Compression.NONE,'min_zoom':zmin,'max_zoom':zmax,'min_lon_e7':int(w*1e7),'min_lat_e7':int(s*1e7),'max_lon_e7':int(e*1e7),'max_lat_e7':int(n*1e7),'center_zoom':6,'center_lon_e7':int((w+e)/2*1e7),'center_lat_e7':int((s+n)/2*1e7)},
  {'name':'Myanmar ENR 3.1 '+label+' (REVIEW ONLY)','attribution':'Myanmar DCA AIS','frame':frame,'releaseReady':False,'notForNavigation':True,'projection':'fitted Transverse Mercator / WGS84 assumption','sourceChart':'ENR 3.1-'+label})
 # Test every archived tile by lookup; sampled image decode and dimensions.
 with out.open('rb') as f:
  rd=Reader(MmapSource(f));h=rd.header()
  assert h['min_zoom']==zmin and h['max_zoom']==zmax and h['tile_type']==TileType.WEBP
  for i,(_,b,z,x,y) in enumerate(tiles):
   got=rd.get(z,x,y)
   if got!=b:raise ValueError('PMTiles lookup mismatch')
   with Image.open(io.BytesIO(got)) as im:im.load();assert im.size==(256,256) and im.format=='WEBP'
 return {'bytes':out.stat().st_size,'sha256':hashlib.sha256(out.read_bytes()).hexdigest(),'tileCount':len(tiles),'countsByZoom':counts,'minZoom':zmin,'maxZoom':zmax,'dpi':dpi,'bounds':[float(w),float(s),float(e),float(n)],'frameLonLat':frame,'allTileLookupsVerified':True,'allImagesDecoded':True}
def main():
 a=argparse.ArgumentParser();a.add_argument('enr',type=Path);a.add_argument('review',type=Path);a.add_argument('out',type=Path);a.add_argument('--zmin',type=int,default=5);a.add_argument('--zmax',type=int,default=10);a.add_argument('--dpi',type=int,default=720);a.add_argument('--fit-only',action='store_true');a.add_argument('--sheet',choices=('INTL','DOM'));a=a.parse_args()
 a.out.mkdir(exist_ok=True,parents=True)
 index=json.loads((a.enr/'index.review.json').read_text())
 result={'code':'MM','effectiveDate':'2026-12-24','releaseReady':False,'notForNavigation':True,'sourceSha256':index['sourceSha256'],'model':'Source-fitted Transverse Mercator; WGS84 ellipsoid assumption, not publisher-certified CRS','charts':[],'limitations':['Separate chart layers, not validated route connectivity. Old printed chart dates carried in amendment checklist. Independent human aeronautical review and app/device integration pending. Static review only; do not use for navigation.']}
 for label,cfg in SHEETS.items():
  if a.sheet and a.sheet!=label:continue
  src=a.enr/f'ENR-3.1-{label}.pdf';entry=next(v for v in index['entries'] if Path(v['name']).name==src.name)
  digest=hashlib.sha256(src.read_bytes()).hexdigest()
  if digest!=entry['sha256']:raise ValueError('PDF hash mismatch')
  with fitz.open(src) as doc:
   assert len(doc)==1 and 'ENR 3.1-'+label in doc[0].get_text()
   page=doc[0];pts=ticks(page,cfg);p,qa=fit(pts,cfg,'tmerc')
   if qa['rmsNM']>.2 or qa['maxNM']>.5:raise ValueError('Grid fit failed')
   interior=check_interior(page,label,p,a.review)
   rec={'label':'ENR 3.1-'+label,'printedDate':entry['printedDate'],'pdfSha256':digest,'framePdfPoints':cfg['frame'],'edgeObservations':pts,'projectionParameters':p.tolist(),'parameterOrder':['xOriginPt','yOriginPt','xPtPerKm','yPtPerKm','centralMeridianDeg','rotationRad'],'edgeHoldout':qa,'interiorValidation':interior}
   if not a.fit_only:rec['pmtiles']=make_tiles(page,label,cfg,p,a.out/f'enroute-{label.lower()}.review.pmtiles',a.zmin,a.zmax,a.dpi)
   result['charts'].append(rec)
   (a.out/'enroute-georef.review.json').write_text(json.dumps(result,indent=2)+'\n')
if __name__=='__main__':main()
