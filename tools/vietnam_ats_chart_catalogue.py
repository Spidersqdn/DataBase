"""ENR 2.1, 3.6 and 5.1 source figure catalogue omitted from ENR6-only chart group."""
import argparse,json,re
from pathlib import Path
from urllib.parse import urljoin

EXPECTED={'ENR-2.1':9,'ENR-3.6':2,'ENR-5.1':3}
def build(refs):
    x=json.loads(refs.read_text());charts=[]
    for sec,count in EXPECTED.items():
        s=x[sec]; page_prefix=sec.replace('-',' ')+'-'
        rows=[r for r in s['rows'] if len(r)>=2 and r[1].startswith(page_prefix)]
        figures=re.findall(r'Figure\s+(\d+)\.\s*(.*?)\s+\.\./graphics/([0-9]+)',s['text'])
        if len(rows)!=count or len(figures)!=count:raise ValueError(f'figure catalogue mismatch {sec}')
        for row,(num,title,graphic) in zip(rows,figures):
            # English title verified against source table; known alias in ENR 2.1-23.
            name=row[-1] if len(row)==3 else row[0]
            if sec=='ENR-2.1' and row[1]=='ENR 2.1-23':
                assert 'Profile view' in title and 'Profile view' in name
            elif sec=='ENR-3.6':
                assert row[0].split()[-1]==title.split()[-1]
            else:assert name.casefold()==title.casefold(),(name,title)
            charts.append(dict(group='ENR-ATS',page=row[1],title=title,url=s['sourceUrl'].split('/html/',1)[0]+'/graphics/'+graphic,sourceUrl=s['sourceUrl'],figureNumber=int(num),reviewRequired=True))
    return dict(code='VN',effectiveDate='2026-12-24',releaseReady=False,notForNavigation=True,charts=charts)
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('refs',type=Path);p.add_argument('out',type=Path);a=p.parse_args();result=build(a.refs);a.out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n');print(len(result['charts']))
