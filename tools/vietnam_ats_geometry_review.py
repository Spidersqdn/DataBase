"""Source-defined ATS geometry components, without guessing unresolved borders.
Coordinates use GeoJSON lon/lat. Explicit inner exclusions/vertical constraints remain review metadata.
"""
import argparse,json,re,hashlib
from pathlib import Path
from pyproj import Geod
import fitz
from vietnam_sup_overlay import dms
G=Geod(ellps='WGS84')
PAIRS=r'(\d{6}(?:\.\d+)?N)\s+(\d{7}(?:\.\d+)?E)'
def xy(a,b):return [dms(b),dms(a)]
def pts(text):return [xy(a,b) for a,b in re.findall(PAIRS,text)]
def circle(lon,lat,r):
    return [list(G.fwd(lon,lat,i,r)[:2]) for i in range(360)]
def close(x):
    return x if x[0]==x[-1] else x+[x[0]]
def cap(a,b,r):
    az,back,_=G.inv(*a,*b)
    # Approximate ellipsoidal tangent via dense geodesic circles and tangent segments.
    # Keep separate from operational airspace; tangent refinement still needed.
    first=[list(G.fwd(*a,az+90+i,r)[:2]) for i in range(181)]
    second=[list(G.fwd(*b,back+90+i,r)[:2]) for i in range(181)]
    return first+second
def main():
 p=argparse.ArgumentParser();p.add_argument('refs',type=Path);p.add_argument('database',type=Path);p.add_argument('sup',type=Path);p.add_argument('dates',type=Path);p.add_argument('out',type=Path);a=p.parse_args()
 refs=json.loads(a.refs.read_text());db=json.loads(a.database.read_text());date=json.loads(a.dates.read_text())
 sec=refs['ENR-2.1'];txt=sec['text'];source=sec['sourceUrl']
 airports={e[0]:[e[5],e[4]] for e in db['airports']['airports']}
 def sup(id,p):
    info=next(x for x in date['records'] if x['id']==id);file=a.sup/(id.replace('/','-')+'.pdf')
    assert hashlib.sha256(file.read_bytes()).hexdigest()==info['sha256'] and info['listingStatus']=='listed-valid'
    with fitz.open(file) as d:return ' '.join(d[p-1].get_text().split()),info['pdf']+f'#page={p}'
 fs=[]; definitions=[]
 def add(id,coords,source,vertical,**properties):
    fs.append(dict(type='Feature',geometry=dict(type='Polygon',coordinates=[close(coords)]),properties=dict(id=id,source=source,verticalText=vertical,reviewOnly=True,notForNavigation=True,**properties)))
 def defn(id,**props):definitions.append(dict(id=id,reviewRequired=True,**props))
 # 13-point APP envelope with three named published lower-limit radial bands.
 t=txt.split('Cam Ranh Appoach ( Cam Ranh APP )')[1].split('Upper limit:')[0]
 p13=pts(t)[:13];assert len(p13)==13
 add('Cam Ranh APP envelope',p13,source,'Upper FL155; lower varies by distance bands',lowerBands=[{'radiusM':[0,15000],'lowerM':750},{'radiusM':[15000,30000],'lowerM':450},{'radiusM':[30000,74000],'lowerM':750}],lateralEnvelopeOnly=True)
 for r in [15000,30000,74000]:
    add(f'Cam Ranh radial limit {r}m',circle(*airports['VVCR'],r),source,'Boundary reference only',radialReference=True)
 # Geodesic envelopes: AIP requires exceptions that are kept as properties, not silently omitted.
 nob=xy('211246.8N','1055005.7E');assert '211246.8N 1055005.7E' in refs['VVNB-AD-2.19']['text']
 add('Noi Bai TMA outer envelope',circle(*nob,75000),source,'750 M to FL155',classification='C',exclude=['Noi Bai ARR','Noi Bai TWR','Gia Lam TWR','Kep TWR','Hoa Lac TWR','Kien An TWR'],lateralEnvelopeOnly=True)
 tsh=xy('104906N','1063902E'); assert '104906N 1063902E' in txt
 add('Tan Son Nhat TMA outer envelope',circle(*tsh,75000),source,'600 M to FL166',classification='C',exclude=['Bien Hoa TWR','Vung Tau TWR','Tan Son Nhat TWR','Phnom Penh FIR'],lateralEnvelopeOnly=True)
 s,src=sup('41/26',1);assert 'Two semicircles with a radius of 55 KM' in s and 'except the airspace of Noi Bai TMA' in s
 vdo=xy('210423.9N','1072323.8E');assert '210423.9N 1072323.8E' in refs['VVVD-AD-2.19']['text']
 add('Cat Bi TMA tangent envelope',cap(airports['VVCI'],vdo,55000),src,'600 M–4100 M (FL135)',classification='C',exclude=['Noi Bai TMA'],lateralEnvelopeOnly=True,tangentInterpolationReview=True)
 # Phu Quoc TMA requires a FIR boundary segment; do not connect the endpoints.
 s,src=sup('50/26',1);c=s.split('The Phu Quoc TMA is bounded by a polygon joining the following points:')[1];q=pts(c);assert len(q)>=6 and q[0]==q[5]
 defn('Phu Quoc TMA',source=src,publishedPoints=q[:5],closingBoundary='HCM/Phnom Penh FIR',exclude=['Phu Quoc CTR'],verticalText='1500 FT to FL155',geometryStatus='unclosed boundary')
 for title,start,end in [('Ha Noi FIR','HA NOI FIR ( VVHN )','SECTOR 1'),('Ho Chi Minh FIR','HO CHI MINH FIR ( VVHM )','SECTOR 1')]:
    t=txt.split(start)[1].split(end)[0];q=pts(t)
    defn(title,source=source,publishedPoints=q,geometryStatus='requires authoritative shared land/FIR boundary',duplicatePrintedPoints=len(set(map(tuple,q)))!=len(q))
 defn('ACC sectors',source=source,geometryStatus='some sector vertices are chart-local alphanumeric references; validated coordinate registry and shared FIR segments required')
 defn('VVR19',source=refs['ENR-5.1']['sourceUrl'],geometryStatus='legacy airway and runway references not independently resolved; do not invent polygon')
 a.out.write_text(json.dumps(dict(type='FeatureCollection',features=fs,definitions=definitions,code='VN',effectiveDate='2026-12-24',releaseReady=False,notForNavigation=True),indent=2)+'\n')
 print('review envelopes',len(fs),'unresolved definitions',len(definitions))
if __name__=='__main__':main()
