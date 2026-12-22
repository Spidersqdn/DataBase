"""Private static AIP review bundle. NOT an importable or publishable country pack."""
import argparse, hashlib, json, pathlib, subprocess, sys, tempfile, zipfile
import fitz

def main():
    p=argparse.ArgumentParser()
    p.add_argument('source',type=pathlib.Path);p.add_argument('review',type=pathlib.Path)
    p.add_argument('reference',type=pathlib.Path);p.add_argument('output',type=pathlib.Path)
    a=p.parse_args()
    d=json.loads((a.review/'database.review.json').read_text())
    ref=json.loads(a.reference.read_text())
    assert d['releaseReady'] is False and d['notForNavigation'] is True
    assert ref['code']=='MM' and len(ref['provinces']['features'])==15
    assert hashlib.sha256(a.reference.read_bytes()).hexdigest()==d['geographicArtifact']['referenceSha256']
    d['provinces']=ref['provinces']
    georef=json.loads((a.review/'enroute-georef.review.json').read_text())
    src=a.source/georef['source']
    assert hashlib.sha256(src.read_bytes()).hexdigest()==georef['sourceSha256']
    with tempfile.TemporaryDirectory() as td:
        ad=pathlib.Path(td)/'ad.zip'
        subprocess.run([sys.executable,str(pathlib.Path(__file__).with_name('assemble_mm_chart_review.py')),str(a.source),str(a.review/'chart-pages.review.json'),str(ad)],check=True)
        with zipfile.ZipFile(a.output,'w',zipfile.ZIP_DEFLATED,compresslevel=3) as z:
            z.writestr('README.txt','ANF-Myanmar static AIRAC 01/2026 AIP review (24 December 2026). NOT FOR NAVIGATION. Not an importable country pack. Do not sync to AirNavFlow/Garmin. Official current AIP, SUP and NOTAM prevail. No live NOTAM ingestion, no enroute PMTiles. No operational release. See review/REVIEW.md.')
            for f in sorted(a.review.iterdir()):
                if f.name=='database.review.json':z.writestr('review/'+f.name,json.dumps(d,ensure_ascii=False,separators=(',',':')))
                elif f.name!='chart-files.review.json' and f.is_file():z.write(f,'review/'+f.name)
            with zipfile.ZipFile(ad) as zz:
                for name in zz.namelist():z.writestr('AD/'+name,zz.read(name))
                z.writestr('review/chart-files.review.json',zz.read('index.review.json'))
            entries=[]
            with fitz.open(src) as doc:
                for ch in georef['charts']:
                    page=ch['page']-1
                    with fitz.open() as new:
                        new.insert_pdf(doc,from_page=page,to_page=page)
                        b=new.tobytes(garbage=4,deflate=True)
                    name='ENR/'+ch['label'].replace(' ','-')+'.pdf'
                    z.writestr(name,b)
                    entries.append({'name':name,'sourcePage':ch['page'],'printedDate':ch['printedDate'],'sha256':hashlib.sha256(b).hexdigest(),'georeferenced':False})
            z.writestr('ENR/index.review.json',json.dumps({'releaseReady':False,'notForNavigation':True,'sourceSha256':georef['sourceSha256'],'entries':entries},indent=2))
            z.write(a.reference,'geographic/reference.json')
    with zipfile.ZipFile(a.output) as z:
        assert z.testzip() is None
        for n in z.namelist():
            if n.endswith('.pdf'):
                with fitz.open(stream=z.read(n),filetype='pdf') as doc:assert len(doc)==1,n
    print(a.output,a.output.stat().st_size)
if __name__=='__main__':main()
