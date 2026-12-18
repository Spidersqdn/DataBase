"""CAAM pinned-edition airspace review dataset; not an operational airspace product."""
import json, math, re, sys
from pathlib import Path
from collections import Counter
from pyproj import Geod
from shapely.geometry import Polygon, mapping, shape
G=Geod(ellps="WGS84"); NM=1852
source=Path(sys.argv[1] if len(sys.argv)>1 else 'airspace-source/source-tables.json')
out=Path(sys.argv[2] if len(sys.argv)>2 else 'airspace-detail-review')
sections=json.loads(source.read_text())['sections']
seed=json.loads(Path('AirNavFlow/packs/MY/airspace.seed.json').read_text())
records={}; features=[]; partial=[]; arc_audit=[]
colors={'P':'#ff1a1a','R':'#ff944d','D':'#ffcc00','CTR':'#38bdf8','TMA':'#a78bfa','FIR':'#60a5fa','FIZ':'#22c55e','AFIS':'#22c55e','CORRIDOR':'#94a3b8','ATS':'#94a3b8'}
def dec(s):
 h=s[-1]; v=s[:-1]; n=2 if h in 'NS' else 3
 d=int(v[:n]); rest=v[n:]; m=float(rest) if len(rest.split('.')[0])==2 else int(rest[:2]); sec=0 if len(rest.split('.')[0])==2 else float(rest[2:])
 if m>=60 or sec>=60 or d>(90 if h in 'NS' else 180):raise ValueError('Invalid DMS: '+s)
 return (d+m/60+sec/3600)*(-1 if h in 'SW' else 1)
def p(s):
 if isinstance(s,str):s=s.split()
 if isinstance(s[0],str):return [dec(s[1]),dec(s[0])]
 return list(s)
def pairs(s):
 return [p((a,b)) for a,b in re.findall(r'(?<!\d)(\d{4,6}(?:\.\d+)?[NS])\s*[,;]?\s*(\d{5,7}(?:\.\d+)?[EW])\b',s)]
def bearing(c,q):
 a,_,dist=G.inv(*c,*q);return a%360,dist/NM
def pt(c,a,r):
 lon,lat,_=G.fwd(*c,a,r*NM);return [lon,lat]
def arc(c,a,b,r,direction='short'):
 c,a,b=p(c),p(a),p(b);az1,d1=bearing(c,a);az2,d2=bearing(c,b)
 res=max(abs(d1-r),abs(d2-r))
 arc_audit.append({'radiusNM':r,'maxEndpointResidualNM':round(res,4),'sweep':direction})
 if res>.6:raise ValueError(f'Arc endpoints {d1:.3f}/{d2:.3f} NM do not match {r} NM')
 cw=(az2-az1)%360
 sw=cw if direction=='cw' else cw-360 if direction=='ccw' else cw if cw<=180 else cw-360
 n=max(2,math.ceil(abs(sw)/2))
 return [a]+[pt(c,az1+sw*i/n,r) for i in range(1,n)]+[b]
def circ(c,r):
 c=p(c);return [pt(c,a,r) for a in range(0,360,3)]
def capsule(a,b,r):
 a,b=p(a),p(b);az,_=bearing(a,b);rev,_=bearing(b,a)
 return [pt(a,az+90+i*3,r) for i in range(61)]+[pt(b,rev+90+i*3,r) for i in range(61)]
def poly(q):
 cleaned=[]
 for x in q:
  x=p(x)
  if not cleaned or abs(x[0]-cleaned[-1][0])+abs(x[1]-cleaned[-1][1])>1e-10:cleaned.append(x)
 if len(cleaned)<3:raise ValueError('Insufficient vertices')
 g=Polygon(cleaned)
 if not g.is_valid or g.is_empty or g.area<=0:raise ValueError('Invalid or self-intersecting ring')
 return g
def record(id,kind,sec,limits,coords,reason,**extra):
 if id in records:raise ValueError('Duplicate ID: '+id)
 records[id]={'id':id,'type':kind,'source':sections[sec]['url'],'sourceSection':sec,'limits':limits or None,'publishedCoordinateAnchors':coords,'reviewRequired':True,'geometryStatus':'manual-review','reviewReason':reason,**extra}
def A(id):return records[id]['publishedCoordinateAnchors']
def getgeom(id):
 f=next((f for f in features if f['properties']['id']==id),None)
 if not f:raise ValueError('Referenced geometry unavailable: '+id)
 return shape(f['geometry'])
def add(id,fn,method='Published vertices and WGS84 geodesic arcs'):
 x=records[id]
 if x['geometryStatus']=='candidate':return
 try:
  arc_audit.clear()
  g=fn()
  if isinstance(g,list):g=poly(g)
  if g.is_empty or not g.is_valid or g.geom_type not in ('Polygon','MultiPolygon'):raise ValueError('Invalid geometry')
  x.update(geometryStatus='candidate',geometryMethod=method,geometryConfidence='approximate-preview' if any(a['maxEndpointResidualNM']>.24 for a in arc_audit) or 'approximate' in method.lower() else 'source-derived-preview')
  if arc_audit:x['arcAudit']=list(arc_audit)
  x.pop('reviewReason',None)
  features.append({'type':'Feature','properties':{'id':id,'type':x['type'],'color':colors[x['type']],'geometryStatus':'candidate','reviewRequired':True,'geometryConfidence':x['geometryConfidence']},'geometry':mapping(g)})
 except (ValueError,IndexError,KeyError) as err:x['reviewReason']=str(err)
# AD 2.17: every distinct non-NIL aerodrome ATS airspace, plus source/limits/class.
admap={'WBGB':('BINTULU CTR','CTR'),'WBGG':('KUCHING CTR','CTR'),'WBGJ':('LIMBANG CTR','CTR'),'WBGK':('MUKAH CTR','CTR'),'WBGM':('MARUDI FIZ','FIZ'),'WBGR':('MIRI CTR','CTR'),'WBGS':('SIBU CTR','CTR'),'WBGW':('LAWAS FIZ','FIZ'),'WBKD':('LAHAD DATU FIZ','FIZ'),'WBKK':('KOTA KINABALU CTR','CTR'),'WBKL':('LABUAN CTR','CTR'),'WBKS':('SANDAKAN CTR','CTR'),'WBKW':('TAWAU CTR','CTR'),'WMBT':('TIOMAN AFIS','AFIS'),'WMGK':('GONG KEDAK CTR','CTR'),'WMKA':('ALOR STAR CTR','CTR'),'WMKB':('BUTTERWORTH CTR','CTR'),'WMKC':('KOTA BHARU CTR','CTR'),'WMKD':('KUANTAN CTR','CTR'),'WMKE':('KERTEH CTR','CTR'),'WMKI':('IPOH CTR','CTR'),'WMKJ':('JOHOR BAHRU CTR','CTR'),'WMKK':('KUALA LUMPUR CTR','CTR'),'WMKL':('LANGKAWI CTR','CTR'),'WMKM':('MALACCA CTR','CTR'),'WMKN':('KUALA TERENGGANU CTR','CTR'),'WMSA':('SUBANG CTR','CTR')}
circs={'WBGB':('030914.3N 1130047.5E',25),'WBGK':('025334.33N 1120210.00E',13),'WBGM':('041044N 1141940E',5),'WBGS':('021448N 1120012E',20),'WBGW':('045047N 1152426E',5),'WBKD':('050146N 1181945E',5),'WBKK':('055357.3N 1160202.3E',20),'WBKS':('055413.62N 1180429.55E',25),'WMKD':('034611N 1031234E',20),'WMKI':('043409N 1010535E',27)}
for code,(id,kind) in admap.items():
 sec=code+' AD 2.17'
 rows=sections[sec]['rows'];lat=rows[0][2]
 lim=next((r[2] for r in rows if len(r)>=3 and 'Vertical limits' in r[1]),None)
 cls=next((r[2] for r in rows if len(r)>=3 and 'Airspace classification' in r[1]),None)
 record(id,kind,sec,lim,pairs(lat),'Referenced boundary or ambiguous source requires review',icao=code,airspaceClass=cls)
 if code in circs:
  c,r=circs[code];add(id,lambda:circ(c,r),'Published centre and radius')
 if code=='WMKE':
  c='043218N 1032536E';add(id,lambda:arc(c,'042736N 1033746E','044450N 1032804E',13,'ccw')+arc(c,'051133N 1033246E','042501N 1040500E',40,'cw'))
 if code=='WMKK':
  add(id,lambda:arc('024328N 1014417E','024450N 1015913E','023709N 1013041E',15,'cw')+arc('030752N 1013253E','030134N 1011921E','032245N 1013454E',15,'cw')+arc('030641N 1014209E','032133N 1014406E','030803N 1015706E',15,'cw'))
 if code=='WMKB':
  add(id,lambda:arc('052837.19N 1002335.81E','053653N 1001113E','051947N 1003555E',15,'cw')+arc('051646.7N 1001537.4E','050817N 1002755E','052517N 1000319E',15,'cw')+[p('053654N 1001118E')])
 if code=='WMGK':
  add(id,lambda:[p(s) for s in ['055605N 1021238E','055752N 1022801E','055925N 1024438E']]+arc('060949N 1021851E','054500N 1025025E','053012N 1021212E',40,'cw')+arc('054749.3N 1022845E','054548N 1021047E','055605N 1021238E',18))
 if code=='WMKM':
  add(id,lambda:arc('021529N 1021445E','023734.30N 1021345.64E','023438.50N 1022549.35E',22,'cw')+[p('022343.48N 1022724.81E')]+arc('021529N 1021445E','021257.24N 1023941.29E','021358.59N 1014952.41E',25)+arc('024328N 1014417E','021358.59N 1014952.41E','023734.30N 1021345.64E',30))
 if code=='WMKN':
  add(id,lambda:arc('052138.4N 1030454.2E','045350N 1030804E','050708N 1024104E',28,'cw')+arc('052138.4N 1030454.2E','055737N 1030656E','054331N 1033337E',36))
 if code=='WMSA':
  add(id,lambda:arc('030752N 1013253E','031253N 1013258E','030253N 1013258E',5,'ccw')+arc('030642N 1014215E','030342N 1014215E','030942N 1014215E',3,'cw'))
 if code=='WMKC':
  add(id,lambda:arc('060948N 1021851E','055605N 1021238E','055752N 1022801E',15,'cw'),'Approximate preview: published arc and straight closure; verify FIR reference')
# ENR 5.1: all source IDs. Use exact row retrieval, never copy raw source prose.
def getrow(id):
 for row in sections['ENR 5.1']['rows']:
  if row and (re.match(r'^'+re.escape(id)+r'(?:\s|$)',row[0],re.I) or id.startswith('LINK ROUTE') and row[0].startswith(id)):return row
 return []
for r in seed['records']:
 id=r['id'];row=getrow(id);kind=r.get('type','CORRIDOR')
 coords=[p(q) for q in r.get('coordinatePairsDms',[])] or (pairs(row[0]) if row else [])
 record(id,kind,'ENR 5.1',r.get('verticalLimitCandidate') or (row[1] if len(row)>1 else None),coords,r.get('reason','Source review required'),sourceLine=r.get('sourceLine'))
 x=records[id]
 if len(row)>3:
  m=re.search(r'Activity\s*[:\-]\s*([^.;]{1,100})',row[3],re.I)
  if m:x['activityCandidate']=m[1].strip()
  elif 'Permanent' in row[3]:x['activityCandidate']='Permanent'
 if r.get('geometry'):
  g=r['geometry'];add(id,lambda:circ([g['lng'],g['lat']],g['radiusNM']) if g['shape']=='circle' else [[lon,lat] for lat,lon in g['points']],r['reason'])
add('WBP503',lambda:capsule(*A('WBP503'),.5),'Published racetrack with two half-NM endpoints')
add('WBP504',lambda:circ(A('WBP504')[0],915/NM),'Published 915 m radius')
add('WBP602',lambda:circ(A('WBP602')[0],1000*.3048/NM),'Published 1000 ft radius')
for id in ['WMD105','WMD224','WMD411','WMD421','WSD11','WBR560/520']:add(id,lambda id=id:A(id),'Published ordered vertices; closing edge candidate')
for id in ['WMD8','WMD12','WMD21','WSD13','WSD14','WSD15','WSD20','WSD44','WSD45']:
 row=getrow(id)
 if row:
  lat=[dec(s) for s in re.findall(r'\b\d{6}[NS]\b',row[0])];lon=[dec(s) for s in re.findall(r'\b\d{7}[EW]\b',row[0])]
  if len(lat)==len(lon)==2:add(id,lambda:[[min(lon),min(lat)],[max(lon),min(lat)],[max(lon),max(lat)],[min(lon),max(lat)]],'Published latitude/longitude rectangle')
vkb='060949N 1021851E';vkg='012824N 1101830E'
def indexed(id,ops):
 q=A(id);pts=[]
 for o in ops:
  if isinstance(o,int):pts.append(q[o])
  else:
   c,a,b,r,*direction=o;pts+=arc(q[c] if isinstance(c,int) else c,q[a],q[b],r,direction[0] if direction else 'short')
 return pts
specs={'WMR105':[0,1,(vkb,2,3,20),4,5],'WMR106':[0,1,2,3,(vkb,4,5,40),6],'WMR108':[(vkb,0,1,40),(vkb,2,3,60),4],'WMR225A':[0,(2,1,3,35),(5,4,6,20)],'WMR225B':[0,1,2,3,(5,4,6,6)],'WMR226':[(0,1,2,20),(3,5,4,6)],'WBR508':[0,(2,1,3,25),(5,4,6,15)],'WBR509':[0,(2,1,3,25),(5,4,6,15)],'WBR510':[0,(2,1,3,25),(5,4,6,15)],'WBR511':[0,(2,1,3,25),(5,4,6,15)],'WBR523':[(0,1,2,40),(3,5,4,20)],'WBR603':[0,(vkg,1,2,50,'cw'),(vkg,3,4,25,'ccw')],'WBR604':[0,1,2,(vkg,3,4,20,'ccw')],'WMD222':[(1,0,2,10,'cw'),3,4]}
for id,ops in specs.items():add(id,lambda id=id,ops=ops:indexed(id,ops))
add('WMR102B',lambda:poly(A('WMR102B')).difference(getgeom('KERTEH CTR')),'Approximate preview: published outer boundary minus candidate Kerteh CTR')
add('WMR415',lambda:A('WMR415'),'Published closed polygon vertices')
add('WMR107',lambda:arc(vkb,'052958N 1022349E','053940N 1024528E',40,'ccw')+[p('053234N 1025426E')]+arc(vkb,'051556N 1024533E','051049N 1023100E',60,'cw'),'Published VKB 40/60 NM arcs and Kuala Terengganu CTR west edge')
vbt='052836N 1002342E';vlb_arp='051747N 1151508E'
add('WMD412A',lambda:[p('054846N 0990000E')]+arc(vbt,'054846N 0994912E','051238N 0994700E',40,'ccw')+[p(s) for s in ['050043N 0994700E','050043N 0991140E','051044N 0990000E']],'Published vertices and Butterworth TMA 40 NM VBT arc')
add('WMD420',lambda:[p(s) for s in ['064824N 0980000E','061800N 0990630E','061620N 0991930E','061800N 0992730E','061320N 0993735E']]+arc(vbt,'054846N 0994912E','050515N 0995100E',40,'ccw')+[p(s) for s in ['044351N 0993115E','060226N 0980000E']],'Published vertices and Butterworth TMA 40 NM VBT arc')
add('WBR519',lambda:[p('063259N 1140449E'),p('073158N 1152218E')]+arc(vlb_arp,'062029N 1145618E','060359N 1142849E',65,'ccw')+[p('061259N 1141949E')],'Published FIR segment, vertices and 65 NM Labuan ARP arc')
add('WBR520',lambda:[p('073158N 1152218E'),p('080258N 1160218E'),p('070258N 1160218E')]+arc(vlb_arp,'062259N 1151718E','062029N 1145618E',65,'ccw'),'Published FIR segment, vertices and 65 NM Labuan ARP arc')
for id in ['LINK ROUTE ECHO 1','LINK ROUTE ECHO 2']:
 if len(A(id))==4:add(id,lambda id=id:[A(id)[i] for i in (0,1,3,2)],'Two paired corridor edges; closing order candidate')
# ENR 2.1: FIR/TMA/CTR and delegated areas (including holding/route records).
names={4:('KUALA LUMPUR FIR','FIR'),9:('KUALA LUMPUR TMA','TMA'),11:('KL TMA 1','TMA'),12:('KL TMA 2','TMA'),13:('KL TMA 3','TMA'),14:('KL TMA 4','TMA'),15:('KL TMA 5','TMA'),16:('KL TMA 6','TMA'),17:('KL TMA 7','TMA'),18:('BUTTERWORTH TMA','TMA'),19:('KUANTAN TMA','TMA'),20:('JOHOR BAHRU TMA','TMA'),21:('KOTA BHARU TMA','TMA'),24:('SOUTH CHINA SEA CORRIDOR','CORRIDOR'),26:('SINGAPORE DELEGATED SECTOR 1','ATS'),27:('SINGAPORE DELEGATED SECTOR 2','ATS'),28:('SINGAPORE DELEGATED AIRWAYS','ATS'),29:('NYLON HOLDING HIGH','ATS'),30:('NYLON HOLDING LOW','ATS'),32:('HOSBA HOLDING HIGH','ATS'),33:('HOSBA HOLDING LOW','ATS'),34:('LAMA HOLDING','ATS'),35:('CHANGI CTR (PART)','CTR'),36:('SELETAR CTR B (PART)','CTR'),37:('PAYA LEBAR CTR (PART)','CTR'),39:('KOTA KINABALU FIR','FIR'),41:('KUCHING FIS','ATS'),42:('KOTA KINABALU TMA','TMA'),44:('KUCHING TMA','TMA'),46:('BRUNEI TMA','TMA'),47:('AMPA TRIANGLE','ATS'),48:('MIRI TMA','TMA'),49:('SIBU TMA','TMA'),51:('DELEGATED RNAV M522/M754','ATS')}
rows=sections['ENR 2.1']['rows']
if len(rows)!=52 or not rows[4][0].startswith('KUALA LUMPUR FLIGHT INFORMATION REGION') or not rows[39][0].startswith('KOTA KINABALU FLIGHT INFORMATION REGION'):raise ValueError('Pinned ENR 2.1 layout changed')
for n,(id,kind) in names.items():
 row=rows[n];lim=None
 if 'Class of airspace:' in row[0]:lim=row[0].split('Class of airspace:')[-1].strip()
 else:
  lim='; '.join(re.findall(r'(?:UNL|FL\s*\d+|[\d ]+\s*FT(?:\s*ALT)?)\s*/\s*(?:GND(?:/\s*SEA)?|SEA|FL\s*\d+|[\d ]+\s*FT(?:\s*ALT)?)',row[0],re.I)).strip() or None
  if not lim and n in [18,19,20,21]:lim=row[-1].split(' Restriction:')[0].split(' Also the')[0]
 record(id,kind,'ENR 2.1',lim,pairs(row[0]),'External boundary, source discrepancy or delegated procedure requires review',sourceRow=n)
add('KUALA LUMPUR TMA',lambda:A('KUALA LUMPUR TMA'),'Published TMA anchors and FIR segment (candidate)')
add('KL TMA 1',lambda:getgeom('KUALA LUMPUR CTR'),'Same published lateral limits as Kuala Lumpur CTR')
add('BUTTERWORTH TMA',lambda:arc('052836N 1002342E','055800N 1005030E','060030N 1000000E',40,'cw')+[p(s) for s in ['061000N 1000000E','061000N 1000400E','055800N 1001700E','055800N 1005030E']])
add('KOTA BHARU TMA',lambda:arc(vkb,'062810N 1022700E','061710N 1023732E',20,'cw')+arc(vkb,'054500N 1025025E','054501N 1014713E',40),'Approximate preview: arcs with FIR anchor segment')
add('BRUNEI TMA',lambda:arc('045229N 1145308E','041510N 1152605E','050600N 1140450E',50,'cw')+arc('045641N 1145532E','051300N 1145040E','045220N 1151200E',17,'cw')+[p('042240N 1153425E')])
add('AMPA TRIANGLE',lambda:arc('045229N 1145308E','050600N 1140450E','043300N 1140655E',50,'ccw')+[p(s) for s in ['044700N 1135235E','050500N 1135830E']])
add('SIBU TMA',lambda:arc('021448N 1120012E','022830N 1123746E','023216N 1112412E',40,'cw')+arc('025334N 1120210E','030430N 1113940E','030208N 1122540E',25))
add('MIRI TMA',lambda:poly([p('040214.24N 1145354.59E'),p('034317.00N 1144031.10E')]+arc('041921N 1135914E','033913.94N 1140143.41E','045918.96N 1140330.10E',40,'cw')+arc('045228.50N 1145307.79E','045918.96N 1140330.10E','040214.24N 1145354.59E',50)).difference(getgeom('AMPA TRIANGLE')),'Published arcs and candidate AMPA exclusion')
# Preserve explicit FIR segments only, no false closure across international boundaries.
for id,paths in [
 ('KUALA LUMPUR FIR',[['064500N 1024000E','0450N 10344E','0340N 10340E','0236N 10445E','0120N 10420E','012000N 1041224E'],['011700N 1033600E','011300N 1033000E','013900N 1021000E','060000N 0973000E','060000N 0942500E','100000N 0942500E','100000N 0963000E','071500N 0980000E','0630N 09930E'],['061500N 1021500E','064500N 1024000E']]),
 ('KOTA KINABALU FIR',[['0825N 11630E','0730N 11730E','0400N 12000E','0400N 11800E'],['0100N 10854E','0100N 10830E','0215N 10830E','0825N 11630E']])]:
 x=records[id];x.update(geometryStatus='partial-source-lines',reviewReason='Explicit FIR anchors; unresolved international boundary segments.')
 partial.append({'type':'Feature','properties':{'id':id,'type':'FIR','color':colors['FIR'],'reviewRequired':True,'geometryStatus':'partial-source-lines'},'geometry':{'type':'MultiLineString','coordinates':[[p(q) for q in path] for path in paths]}})
out.mkdir(parents=True,exist_ok=True)
inventory=list(records.values())
summary={'inventory':dict(Counter(r['type'] for r in inventory)),'candidate':dict(Counter(r['type'] for r in inventory if r['geometryStatus']=='candidate')),'statusCounts':dict(Counter(r['geometryStatus'] for r in inventory)),'confidenceCounts':dict(Counter(r.get('geometryConfidence','none') for r in inventory)),'sources':len(sections),'releaseReady':False}
assert len(seed['records'])==111 and len([r for r in inventory if r['sourceSection']=='ENR 5.1'])==111
assert len(features)==summary['statusCounts']['candidate']
assert all(shape(f['geometry']).is_valid for f in features)
assert len(partial)==2
for n,x in [('airspace.inventory.json',{'name':'ANF-Malaysia','code':'MY','effectiveDate':'2026-11-03','releaseReady':False,'status':'draft-review','sources':{k:{'url':v['url'],'sha256':v['sha256']} for k,v in sections.items()},'inventory':inventory,'summary':summary}),('airspace.candidate.geojson',{'type':'FeatureCollection','features':features}),('airspace.partial-fir.geojson',{'type':'FeatureCollection','features':partial}),('summary.json',summary),('unresolved.json',[r for r in inventory if r['geometryStatus']!='candidate'])]:
 (out/n).write_text(json.dumps(x,separators=(',',':'))+'\n')
print(json.dumps(summary,indent=2))
