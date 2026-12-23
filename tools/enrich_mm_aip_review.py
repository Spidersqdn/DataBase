"""Build non-operational AD/RWY, ATS and administrative candidates from reviewed sources."""
import argparse,json,re,math,hashlib
from pathlib import Path
from build_garmin_pack import convert_database

def read(p):return json.loads(p.read_text())
def write(p,d):p.write_text(json.dumps(d,ensure_ascii=False,separators=(',',':'))+'\n')
def ring(x,y,r):
    hit=False
    for a,b in zip(r,r[1:]+r[:1]):
        if (a[1]>y)!=(b[1]>y) and x<(b[0]-a[0])*(y-a[1])/(b[1]-a[1])+a[0]:hit=not hit
    return hit
def contains(x,y,g):
    polys=g['coordinates'] if g['type']=='MultiPolygon' else [g['coordinates']]
    return any(ring(x,y,p[0]) and not any(ring(x,y,h) for h in p[1:]) for p in polys)
def dec(s):
    n=2 if s[-1] in 'NS' else 3
    deg=int(s[:n]);m=int(s[n:n+2]);sec=float(s[n+2:-1])
    if m>=60 or sec>=60 or deg>(90 if n==2 else 180):raise ValueError(s)
    return (deg+m/60+sec/3600)*(-1 if s[-1] in 'SW' else 1)
def coords(t):
    m=re.search(r'(\d{6}(?:\.\d+)?[NS])\s*(\d{7}(?:\.\d+)?[EW])',t or '')
    if not m:return None
    a,b=m.groups()
    try:return a,b,dec(a),dec(b)
    except ValueError:return None
def bearing(a,b):
    p,q=map(math.radians,(a[2],b[2]));d=math.radians(b[3]-a[3])
    return math.degrees(math.atan2(math.sin(d)*math.cos(q),math.cos(p)*math.sin(q)-math.sin(p)*math.cos(q)*math.cos(d)))%360
def dist(a,b):
    p,q=map(math.radians,(a[2],b[2]));d=math.radians(b[3]-a[3]);v=math.sin((q-p)/2)**2+math.cos(p)*math.cos(q)*math.sin(d/2)**2
    return 6371008.8*2*math.asin(min(1,math.sqrt(v)))
def main():
    p=argparse.ArgumentParser();p.add_argument('review_dir',type=Path);p.add_argument('reference',type=Path);a=p.parse_args()
    out=a.review_dir;d=read(out/'database.review.json');detail=read(out/'airport-details.review.json');ref=read(a.reference)
    assert ref['code']=='MM' and ref['notForNavigation'] and not ref['releaseReady']
    # Preserve the original geographic reference separately. Avoid duplicating large generated geometry in Git.
    d['geographicSource']=ref['source'];d['geographicArtifact']={'workflowRun':50622722654,'referenceArtifact':17364384201,'referenceSha256':hashlib.sha256(a.reference.read_bytes()).hexdigest(),'provinceCount':len(ref['provinces']['features'])}
    issues=[];ad=[];rwy=[];ats=[];counts={'communication':0,'navigationAid':0,'runway':0}
    for ap in d['airports']['airports']:
        icao=ap[0]
        if icao=='VYMD':ap[2]='MANDALAY INTERNATIONAL' # source AD 2.VYMD page 1
        region=[f['properties']['name'] for f in ref['provinces']['features'] if contains(ap[5],ap[4],f['geometry'])]
        ap[3]=region[0] if len(region)==1 else ''
        if len(region)!=1:issues.append({'icao':icao,'kind':'province','matches':region})
        for t in detail['airports'].get(icao,[]):
            kind=t['kind'];source=t['source']
            def issue(reason,row):issues.append({'icao':icao,'kind':kind,'reason':reason,'source':source,'row':row})
            if kind=='runway':
                rows=t['rows']
                if len(rows)%2:issue('unpaired runway ends',rows);continue
                for j in range(0,len(rows),2):
                    ends=rows[j:j+2];dim=re.search(r'(\d+)\s*M\s*x\s*(\d+)\s*M',ends[0][2] or '',re.I)
                    dim='x'.join(dim.groups()) if dim else ''
                    cs=[coords(r[4]) for r in ends]
                    if not all(cs):issue('missing threshold coordinates; no synthetic geometry',ends);continue
                    length=dist(*cs)
                    if not dim or abs(length-int(dim.split('x')[0]))>max(100,int(dim.split('x')[0])*0.1):
                        issue('threshold separation differs from published runway length; omitted from renderer',ends);continue
                    # Use measured true heading, only in non-operational review. Flag printed-bearing disagreement.
                    for i,r in enumerate(ends):
                        h=bearing(cs[i],cs[1-i]);printed=re.search(r'(\d+(?:\.\d+)?)°',r[1] or '')
                        if printed and abs((h-float(printed[1])+180)%360-180)>5:issue('computed true heading differs from printed bearing',r)
                        rwy.append(' | '.join([icao,r[0],f'{h:.2f}',dim,cs[i][0],cs[i][1]]));counts[kind]+=1
            elif kind=='communication':
                for r in t['rows']:
                    label=' '.join(str(x or '') for x in r[:2]).upper()
                    if (icao=='VYMK' and 'PAMTI' in label) or not re.search(r'\bMHZ\b',r[2] or '',re.I):
                        issue('call sign or unit conflict; omitted from rendered candidate',r);continue
                    key=next((v for pattern,v in [(r'ATIS','ATIS'),(r'GROUND','GND'),(r'APP','APP'),(r'TOWER|TWR','TWR')] if re.search(pattern,label)),None)
                    if not key:issue('unrecognised service',r);continue
                    ad.append(f'{icao} | {key} | {r[2]}');counts[kind]+=1
            elif kind=='navigationAid':
                for r in t['rows']:
                    if not all(r[:3]) or any('|' in str(c) for c in r[:3]):issue('missing/invalid aid fields',r);continue
                    ad.append(f'{icao} | {r[0]} | {r[2]} [{r[1]}]');counts[kind]+=1
            elif kind=='atsAirspace':
                for r in t['rows']:
                    v={'icao':icao,'source':source,'row':r,'reviewRequired':True}
                    c=coords(r[0]);radius=re.search(r'radius\s+(\d+(?:\.\d+)?)\s*NM',r[0],re.I)
                    if c and radius and 'circle' in r[0].lower():
                        v['candidateCircle']={'lat':c[2],'lng':c[3],'radiusNM':float(radius[1])}
                    ats.append(v)
    d['airports']['ad']='\n'.join(ad)+'\n';d['airports']['rwy']='\n'.join(rwy)+'\n'
    d['displayReview']={'counts':counts,'provinceAssignments':sum(bool(ap[3]) for ap in d['airports']['airports']),'runwayBearingMethod':'initial true bearing derived from published threshold pair; unverified','issues':issues,'atsPolicy':'Separate raw source candidates, not activated as map layers.'}
    write(out/'database.review.json',d)
    g=convert_database(d,d['effectiveDate']);g.update(releaseReady=False,notForNavigation=True);write(out/'garmin.review.json',g)
    write(out/'ats-airspace.review.json',{'code':'MM','effectiveDate':d['effectiveDate'],'releaseReady':False,'notForNavigation':True,'entries':ats,'limitations':['AD 2.17 extracted candidates only; ENR 2 reconciliation and independent verification incomplete.','No ATS geometry enabled in map/Watch.']})
    print(d['displayReview']['counts'], 'province assignments',d['displayReview']['provinceAssignments'],'issues',len(issues),'ATS rows',len(ats))
if __name__=='__main__':main()
