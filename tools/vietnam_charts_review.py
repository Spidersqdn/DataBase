"""Download pinned Vietnam chart links, validate PDF pages and assemble lossless view-only bundles."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
import time
from urllib.parse import urlparse
from urllib.request import Request, HTTPRedirectHandler, build_opener
import pymupdf
from vietnam_aip_review import BASE, AIRPORT_IDS, EFFECTIVE

MAX_SOURCE_BYTES=80_000_000
MAX_BUNDLE_BYTES=200_000_000
HOST=urlparse(BASE).hostname
PREFIX=urlparse(BASE).path

def allowed(url):
    u=urlparse(url)
    if (u.scheme != "https" or u.hostname != HOST or u.username or u.password
            or not u.path.startswith(PREFIX) or u.query or u.fragment
            or not re.fullmatch(r"(?:graphics|pdf)/[A-Za-z0-9_.%+-]+",u.path[len(PREFIX):])):
        raise ValueError("Unexpected chart source URL")
    return url

class PinnedRedirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        allowed(newurl)
        return super().redirect_request(req,fp,code,msg,headers,newurl)

def fetch(url):
    allowed(url)
    for attempt in range(3):
        try:
            with build_opener(PinnedRedirect()).open(Request(url, headers={"User-Agent":"AirNavFlow authorized AIP chart review"}), timeout=70) as r:
                allowed(r.geturl())
                raw=r.read(MAX_SOURCE_BYTES+1)
                if len(raw)>MAX_SOURCE_BYTES:
                    raise ValueError("Source PDF too large")
                if not raw.startswith(b"%PDF-"):
                    raise ValueError("Not a PDF: "+str(r.headers.get("Content-Type")))
                return raw
        except (OSError, TimeoutError):
            if attempt==2:
                raise
            time.sleep(2**attempt)

def digest(raw):
    return hashlib.sha256(raw).hexdigest()

def sort_key(row):
    return [int(n) for n in re.findall(r"\d+",row["page"])] or [0]

def inventory(data, group, allow_conflicts=False):
    by_url={}
    ref_urls={}
    for c in data["charts"]:
        if c["group"]!=group:
            continue
        url=allowed(c["url"])
        ref=" ".join(c["page"].split())
        if not ref:
            raise ValueError("Missing chart reference")
        ref_urls.setdefault(ref,set()).add(url)
        item=by_url.setdefault(url,dict(url=url,page=ref,title=c.get("title",""),refs=[]))
        if ref not in item["refs"]:
            item["refs"].append(ref)
    issues=[ref for ref,urls in ref_urls.items() if len(urls)>1]
    if issues and not allow_conflicts:
        raise ValueError("Conflicting chart reference(s): "+", ".join(issues))
    for item in by_url.values():
        item['conflicts']=[ref for ref in item['refs'] if ref in issues]
    if not by_url:
        raise ValueError("No charts for "+group)
    return sorted(by_url.values(),key=sort_key)

def page_fingerprint(page):
    # Compare original and merged content with bounded RGB rendering + extracted words.
    dpi=min(96, int(72*(8_000_000/max(1,page.rect.get_area()))**0.5))
    if dpi<24:
        raise ValueError("Page too large to render reliably")
    pix=page.get_pixmap(dpi=dpi,colorspace=pymupdf.csRGB,alpha=False)
    return (tuple(page.rect),sorted(tuple(w[:5]) for w in page.get_text("words")),pix.width,pix.height,digest(pix.samples))

def bundle(cat, group, out):
    out.mkdir(parents=True, exist_ok=False)
    report=dict(group=group,effectiveDate=EFFECTIVE,reviewRequired=True,releaseReady=False,errors=[],sources=[])
    tmp=out/"raw"
    tmp.mkdir()
    try:
        items=inventory(cat,group,allow_conflicts=True)
        report['conflictingRefs']=sorted({ref for item in items for ref in item['conflicts']})
        report["sourceCount"]=len(items)
        def one(row):
            content=fetch(row["url"])
            sha=digest(content)
            path=tmp/(digest(row["url"].encode())+".pdf")
            with pymupdf.open(stream=content,filetype="pdf") as p:
                if p.is_encrypted or p.page_count<1 or p.page_count>100:
                    raise ValueError("Unexpected PDF page count or encryption")
                page_count=p.page_count
            path.write_bytes(content)
            return path, dict(url=row["url"],refs=row["refs"],bytes=len(content),sha256=sha,pages=page_count)
        paths={}
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs=[pool.submit(one,row) for row in items]
            for row,job in zip(items,jobs):
                try:
                    src,entry=job.result()
                    paths[row["url"]]=src
                    report["sources"].append(entry)
                except Exception as e:
                    report["errors"].append(dict(url=row["url"],error=str(e)))
        if report["errors"]:
            raise ValueError("One or more chart sources could not be validated")
        if report['conflictingRefs']:
            # Never choose a chart revision by URL order or numeric ID. Retain both
            # source files and flag the unresolved reference; no merged index.
            entries=[]
            for number,item in enumerate(items,1):
                source=next(s for s in report['sources'] if s['url']==item['url'])
                name=f"{group}-{number:03d}.pdf"
                destination=out/name
                paths[item['url']].replace(destination)
                if digest(destination.read_bytes())!=source['sha256']:
                    raise ValueError("Original PDF hash mismatch")
                entries.append(dict(file=name,refs=item['refs'],title=item['title'],source=item['url'],sha256=source['sha256'],pages=source['pages'],conflictingRefs=item['conflicts']))
            (out/'originals.review.json').write_text(json.dumps(entries,ensure_ascii=False,indent=2),encoding='utf-8')
            report.update(status='conflicting-revisions-review-only',originalFiles=len(entries))
            return
        labels=[]
        toc=[]
        expected=[]
        target=out/(group+".pdf")
        with pymupdf.open() as merged:
            for item in items:
                label=(item["title"]+" ("+", ".join(item["refs"])+")").strip()
                with pymupdf.open(paths[item["url"]]) as p:
                    toc.append([1,label,len(merged)+1])
                    for page in p:
                        expected.append(page_fingerprint(page))
                        labels.append(label)
                    merged.insert_pdf(p)
            merged.set_toc(toc)
            merged.set_metadata({"title":group,"subject":"Viet Nam AIP AIRAC AMDT 05/26 – review only"})
            merged.save(target,garbage=4,deflate=True,deflate_images=True,deflate_fonts=True,use_objstms=1)
        if target.stat().st_size>MAX_BUNDLE_BYTES:
            raise ValueError("Bundle exceeds per-file size budget")
        with pymupdf.open(target) as check:
            if len(check)!=len(expected):
                raise ValueError("Merged page count mismatch")
            mismatches=[]
            for i,page in enumerate(check):
                actual=page_fingerprint(page)
                if actual!=expected[i]:
                    mismatches.append(dict(page=i+1,rect=actual[0]!=expected[i][0],words=actual[1]!=expected[i][1],pixelDimensions=actual[2:4]!=expected[i][2:4],pixels=actual[4]!=expected[i][4]))
            report["mergeMismatches"]=mismatches
            if group=="ENR":
                report["enroutePages"]=[dict(page=i+1,rect=list(p.rect),words=len(p.get_text("words")),drawings=len(p.get_drawings()),gridLabels=[str(w[4]) for w in p.get_text("words") if re.search(r"\d{1,3}[°º]",str(w[4]))][:60]) for i,p in enumerate(check)]
        if mismatches:
            # PDF page copying can alter document-level resources (including layers).
            # Never offer a modified chart which differs. Keep exact VATM source files.
            target.unlink()
            entries=[]
            for number,item in enumerate(items,1):
                path=paths[item["url"]]
                name=f"{group}-{number:03d}.pdf"
                destination=out/name
                path.replace(destination)
                source=next(s for s in report["sources"] if s["url"]==item["url"])
                if digest(destination.read_bytes())!=source["sha256"]:
                    raise ValueError("Original PDF hash mismatch")
                entries.append(dict(f=name,k="VN/"+name,title=item["title"] or item["page"],aip=True,bytes=source["bytes"],pages=source["pages"],labels=[item["page"]]*source["pages"],geo=[None]*source["pages"],nts=[None]*source["pages"],reviewRequired=True))
            report.update(status="original-files-only-candidate",originalFiles=len(entries))
            (out/"index.json").write_text(json.dumps({"charts":entries},ensure_ascii=False),encoding="utf-8")
            return
        if group=="ENR":
            with pymupdf.open(target) as enroute:
                # Text positions identify candidate grid labels, not ground control points.
                # Require independent identification of actual grid intersections/projection.
                grid=[]
                for i,p in enumerate(enroute):
                    words=p.get_text("words")
                    grid.append(dict(page=i+1,rect=list(p.rect),
                        gridLabels=[dict(label=w[4],bbox=list(w[:4])) for w in words if re.fullmatch(r"\d{1,3}[°º](?:00['’](?:[EWNS])?)?",str(w[4]))],
                        projectionLines=[line for line in p.get_text().splitlines() if re.search(r"projection|mercator|lambert|conformal|WGS.?84|scale",line,re.I)]))
                (out/"enroute.grid-review.json").write_text(json.dumps(dict(sourceSHA256=digest(target.read_bytes()),coordinateSpace="PDF points; origin top left",releaseReady=False,georeferenced=False,pages=grid),ensure_ascii=False,indent=2),encoding="utf-8")
        report.update(index=dict(f=target.name,k="VN/"+target.name,title=group,aip=True,bytes=target.stat().st_size,pages=len(labels),labels=labels,geo=[None]*len(labels),nts=[None]*len(labels),reviewRequired=True),
                      sha256=digest(target.read_bytes()),status="view-only-candidate")
        (out/"index.json").write_text(json.dumps({"charts":[report["index"]]},ensure_ascii=False),encoding="utf-8")
    except Exception as ex:
        if (out/(group+".pdf")).exists():
            (out/(group+".pdf")).unlink()
        report["errors"].append(str(ex))
        report["status"]="blocked"
        raise
    finally:
        (out/"bundle.review.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
        print(json.dumps({k:v for k,v in report.items() if k not in ("sources","index")},ensure_ascii=False))
        for p in tmp.glob("*.pdf"):
            p.unlink()
        tmp.rmdir()

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("catalogue",type=Path)
    p.add_argument("group",choices=sorted(AIRPORT_IDS|{"ENR"}))
    p.add_argument("out",type=Path)
    args=p.parse_args()
    bundle(json.loads(args.catalogue.read_text(encoding="utf-8")),args.group,args.out)
