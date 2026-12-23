"""Build compact static-reference airport chart ZIPs; source release never edited."""
import argparse
import datetime as dt
import hashlib
import io
import json
import re
import zipfile
from collections import defaultdict
from pathlib import Path

import fitz

TARGET = "2026-12-24"
TAG = "vn-static-2026-12-24"
DATE = re.compile(r"\b(\d{1,2})\s+(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)\s+(20\d{2})\b", re.I)
ICAO = re.compile(r"\bVV[A-Z]{2}\b")

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def read_json(z, name):
    return json.loads(read(z, name))

def read(z, name):
    matches = [n for n in z.namelist() if not n.endswith("/") and n.rsplit("/",1)[-1] == name]
    if len(matches) != 1:
        raise ValueError(f"{name}: {len(matches)} archive entries")
    return z.read(matches[0])

def norm(s):
    return re.sub(r"\s*-\s*", "-", " ".join(s.upper().split()))

def page_dates(page):
    # Conservative: when the sheet has no readable date or a date later than
    # the withdrawal's effective date, retain it for manual reconciliation.
    dates=[]
    for d,m,y in DATE.findall(page.get_text()):
        try:
            dates.append(dt.datetime.strptime(f"{d} {m} {y}", "%d %b %Y").date().isoformat())
        except ValueError:
            pass
    return dates

def older_than(doc, pages, effective):
    dates=[page_dates(doc[i]) for i in pages]
    return bool(dates) and all(v and max(v)<effective for v in dates)

def fingerprint(page):
    pix=page.get_pixmap(dpi=72, colorspace=fitz.csRGB, alpha=False)
    return (tuple(page.rect), sorted(tuple(w[:5]) for w in page.get_text("words")),
            pix.width,pix.height,sha(pix.samples))

def retain_pages(raw, selected):
    """Return original or verified subset; if copying changes content, fail closed."""
    with fitz.open(stream=raw,filetype="pdf") as doc:
        if selected==list(range(len(doc))):
            return raw
        expected=[fingerprint(doc[i]) for i in selected]
        with fitz.open() as out:
            for i in selected:
                out.insert_pdf(doc,from_page=i,to_page=i)
            data=out.tobytes(garbage=4,deflate=True,deflate_images=True,deflate_fonts=True)
        with fitz.open(stream=data,filetype="pdf") as check:
            if len(check)!=len(expected) or any(fingerprint(p)!=e for p,e in zip(check,expected)):
                return None
        return data

class Pack:
    def __init__(self, group):
        self.group=group
        self.files={}
        self.by_hash={}
        self.rows=[]
        self.omissions=[]
        self.original_refs=[]
        self.duplicates=0
        self.duplicate_bytes=0
    def add(self,name,raw,record):
        digest=sha(raw)
        if digest in self.by_hash:
            filename=self.by_hash[digest]
            self.duplicates+=1
            self.duplicate_bytes+=len(raw)
        else:
            filename=name
            if filename in self.files:
                raise ValueError("name collision "+filename)
            self.files[filename]=raw
            self.by_hash[digest]=filename
        self.rows.append(dict(record,file=filename,sha256=digest))
    def write(self,out):
        index=dict(code="VN",airport=self.group,effectiveDate=TARGET,notForNavigation=True,
            releaseReady=False,sourceRelease=TAG,entries=self.rows,omissions=self.omissions,
            sourceOnlyReferences=self.original_refs,
            note="Static reference only; unresolved applicability retained/labelled. Full source archive and official AIP/SUP must be consulted. Not a consolidated operational chart library.")
        target=out/f"VN-charts-compact-{self.group}.zip"
        with zipfile.ZipFile(target,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=9) as z:
            for name,raw in sorted(self.files.items()):
                z.writestr(name,raw)
            z.writestr("index.json",json.dumps(index,ensure_ascii=False,indent=2)+"\n")
        with zipfile.ZipFile(target) as z:
            assert z.testzip() is None
            for row in self.rows:
                assert sha(z.read(row["file"]))==row["sha256"]
        return dict(group=self.group,file=target.name,bytes=target.stat().st_size,
                    sha256=sha(target.read_bytes()),pdfs=len(self.files),entries=len(self.rows),
                    omitted=len(self.omissions),sourceOnlyReferences=len(self.original_refs),
                    duplicateFiles=self.duplicates,duplicateBytes=self.duplicate_bytes)

def build(src,out,review_dir):
    manifest=json.loads((review_dir/"static-release-artifacts.json").read_text())
    sup_review=json.loads((review_dir/"supplement-chart.review.json").read_text())
    date_lookup={x["id"]:x["coverEffectiveDate"] for x in sup_review["documents"]}
    out.mkdir(parents=True,exist_ok=False)
    packs={}
    def pack(g):
        if g not in packs:packs[g]=Pack(g)
        return packs[g]
    source_assets={a["asset"]:a for a in manifest["artifacts"]}
    for name,a in source_assets.items():
        raw=(src/name).read_bytes()
        assert len(raw)==a["bytes"] and "sha256:"+sha(raw)==a["digest"], name
    # The released SUP bundle, not the older checked-in local candidate, supplies
    # exact verified file/page identities and digest pins.
    supname="VN-SUP-chart-page-candidates.zip"
    with zipfile.ZipFile(src/supname) as sup:
        b=read_json(sup,"bundle.review.json")
        assert b["notForNavigation"] and not b["releaseReady"]
        entries={(d["id"],p["pdfPage"]):(d,p) for d in b["documents"] for p in d["pages"]}
        for d,p in entries.values():
            assert sha(read(sup,p["file"]))==p["sha256"]
        replacement={}
        for item in b["supplementSupersession"]:
            r=item["replacement"]; old=(r["supersededSupplement"],r["supersededPdfPage"]); new=(item["id"],r["pdfPage"])
            if old in entries and new in entries:
                replacement[old]=new
        # Only explicitly declared withdrawal bundles; require all replacement
        # pages and a chart sheet date earlier than the SUP. Mere "refer to"
        # cross references and similarity scores are not deletion evidence.
        withdrawal={}
        for sid,g in b["groups"].items():
            if not g.get("withdrawals") or not date_lookup.get(sid):continue
            if all((sid,n) in entries for n in g["newPages"]):
                for ref in g["withdrawals"]:
                    withdrawal[norm(ref)]=(sid,date_lookup[sid])
        for asset in sorted(source_assets):
            if not asset.startswith("VN-base-source-"):continue
            g=asset.removeprefix("VN-base-source-").removesuffix(".zip")
            p=pack(g)
            with zipfile.ZipFile(src/asset) as z:
                report=read_json(z,"bundle.review.json")
                sources=report["sources"]
                if report["status"]=="view-only-candidate":
                    name=report["index"]["f"];raw=read(z,name)
                    assert sha(raw)==report["sha256"]
                    selected=[]; omitted=[]; seen=set(); rows=[]; cursor=0
                    with fitz.open(stream=raw,filetype="pdf") as doc:
                        for s in sources:
                            pages=list(range(cursor,cursor+s["pages"]));cursor+=s["pages"]
                            refs=[norm(r) for r in s["refs"]]
                            cuts=[withdrawal.get(r) for r in refs]
                            reason=None
                            if cuts and all(cuts) and len(set(cuts))==1 and older_than(doc,pages,cuts[0][1]):
                                reason={"reason":"explicit-withdrawal-older-sheet","supplement":cuts[0][0]}
                            elif s["sha256"] in seen:
                                reason={"reason":"identical-source-PDF-SHA256"}
                            seen.add(s["sha256"])
                            if reason:
                                omitted.append(dict(refs=s["refs"],source=s["url"],originalPages=[i+1 for i in pages],**reason))
                            else:
                                offset=len(selected); selected+=pages
                                rows.append(dict(refs=s["refs"],source=s["url"],pages=list(range(offset+1,offset+1+len(pages))),sourceSHA256=s["sha256"]))
                        assert cursor==len(doc)
                    if not selected:
                        p.omissions+=omitted
                    else:
                        data=retain_pages(raw,selected)
                        if data is None:
                            p.add(name,raw,dict(kind="base",unfiltered=True,reason="subset render comparison failed; original retained",unresolvedRemovals=omitted))
                            # No claim of physical removal from the fallback original.
                        else:
                            p.omissions+=omitted
                            p.add(name,data,dict(kind="base",records=rows))
                else:
                    byhash=defaultdict(list)
                    for s in sources:byhash[s["sha256"]].append(s)
                    for n in sorted(z.namelist()):
                        if not n.lower().endswith(".pdf"):continue
                        raw=z.read(n); records=byhash[sha(raw)]
                        assert records, n
                        refs=[r for s in records for r in s["refs"]]
                        cuts=[withdrawal.get(norm(r)) for r in refs]
                        with fitz.open(stream=raw,filetype="pdf") as d:
                            removed=bool(cuts) and all(cuts) and len(set(cuts))==1 and older_than(d,list(range(len(d))),cuts[0][1])
                        if removed:
                            p.omissions.append(dict(refs=refs,file=n,reason="explicit-withdrawal-older-sheet",supplement=cuts[0][0]))
                        else:
                            p.add("base-"+n.rsplit("/",1)[-1],raw,dict(kind="base",refs=refs,sources=[s["url"] for s in records],
                                revisionConflict=report["status"]=="conflicting-revisions-review-only"))
        # Split supplements by airport using exact page references first, then
        # unambiguous SUP scope. Multi-airport pages stay separate, not guessed.
        for (sid,n),(d,row) in sorted(entries.items()):
            refs=row.get("baseReferences",[])
            airports=set(ICAO.findall(" ".join(refs)))
            if not airports:airports=set(ICAO.findall(d["scope"]))
            group=next(iter(airports)) if len(airports)==1 and next(iter(airports)) in packs else "ENR" if sid in ("46/26","63/26") else "SHARED"
            p=pack(group)
            if (sid,n) in replacement:
                new=replacement[(sid,n)]
                p.omissions.append(dict(supplement=sid,pdfPage=n,reason="explicit-SUP-page-replacement",replacementSupplement=new[0],replacementPdfPage=new[1]))
                continue
            raw=read(sup,row["file"])
            rec=dict(kind="supplement",supplement=sid,pdfPage=n,scope=d["scope"],baseReferences=refs,source=d["source"])
            if row.get("sourceOnly"):
                # Avoid distributing a whole original SUP containing obsolete or
                # unrelated pages as though it were one selected chart.
                subset=retain_pages(raw,[n-1])
                if subset is None:
                    if any(old[0]==sid for old in replacement):
                        p.original_refs.append(dict(rec,asset=supname,file=row["file"],reason="original includes superseded pages; consult original archive"))
                    else:
                        shared=pack("SHARED")
                        shared.add(row["file"],raw,dict(rec,sourceOnly=True,selectedPage=n))
                        p.original_refs.append(dict(rec,compactGroup="SHARED",file=row["file"],reason="source-only PDF; retained once in shared download"))
                    continue
                raw=subset
            p.add(f"SUP-{sid.replace('/','-')}-p{n:03d}.pdf",raw,rec)
    results=[packs[g].write(out) for g in sorted(packs)]
    before=sum(a["bytes"] for name,a in source_assets.items() if name.startswith("VN-base-source-") or name==supname)
    after=sum(r["bytes"] for r in results)
    result=dict(code="VN",effectiveDate=TARGET,notForNavigation=True,releaseReady=False,sourceRelease=TAG,
        originalChartArchiveBytes=before,compactChartBytes=after,groups=results,
        note="Source archives are preserved. Source-only references and unresolved replacements remain explicitly identified; no operational chart selection or app sync.")
    (out/"compact-manifest.json").write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(result,indent=2))

if __name__=="__main__":
    cli=argparse.ArgumentParser();cli.add_argument("src",type=Path);cli.add_argument("out",type=Path);cli.add_argument("review_dir",type=Path)
    a=cli.parse_args();build(a.src,a.out,a.review_dir)
