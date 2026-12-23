"""Inventory VATM's live supplement listing and archive official sources for review.
Listing status is not a substitute for a date-specific NOTAM/SUP applicability review.
"""
import argparse
import hashlib
import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urljoin
from urllib.request import Request,urlopen

from bs4 import BeautifulSoup
import pymupdf

PORTAL="https://aim.vatm.vn/index.php?option=com_content&view=category&id=71%3Aaip-sup&layout=blog&Itemid=156&lang=en"
PDF_ROOT="https://aim.vatm.vn/images/stories/vnaic.vn/SanPhamDichVu/AIP-SUP/"
EFFECTIVE="2026-12-24"
MAX_BYTES=100*1024*1024

def get(url,max_bytes):
    with urlopen(Request(url,headers={"User-Agent":"AirNavFlow SUP review"}),timeout=120) as response:
        final=response.geturl()
        if not final.startswith("https://aim.vatm.vn/"):raise ValueError("Unexpected redirect")
        if url.startswith(PDF_ROOT) and not final.startswith(PDF_ROOT):raise ValueError("PDF redirect outside source")
        raw=response.read(max_bytes+1)
    if len(raw)>max_bytes:raise ValueError("Source exceeds size budget")
    return raw

def listing():
    raw=get(PORTAL,4*1024*1024)
    soup=BeautifulSoup(raw,"html.parser")
    result=[]
    for mark,status in (("Currently valid","listed-valid"),("Recently invalid","listed-invalid")):
        node=soup.find(string=lambda s:s and mark in " ".join(s.split()))
        if node is None:raise ValueError("Missing official list marker "+mark)
        table=node.parent.find_next("table")
        if table is None:raise ValueError("Missing official list table")
        for row in table.find_all("tr"):
            a=row.find("a",href=True)
            if not a:continue
            identifier=" ".join(a.get_text(" ",strip=True).split())
            m=re.search(r"(\d{2}/\d{2})",identifier)
            if not m:continue
            url=urljoin(PORTAL,a["href"])
            if not url.startswith(PDF_ROOT):raise ValueError("Unexpected document link")
            cells=row.find_all("td",recursive=False)
            result.append(dict(id=m[1],label=identifier,status=status,url=url,
                               title=" ".join(cells[1].get_text(" ",strip=True).split()) if len(cells)>1 else ""))
    if not result or len({e["id"] for e in result})!=len(result):raise ValueError("Empty/conflicting official list")
    return result,hashlib.sha256(raw).hexdigest()

def archive(out, entry):
    data=get(entry["url"],MAX_BYTES)
    if not data.startswith(b"%PDF"):raise ValueError("Expected PDF")
    file=entry["id"].replace("/","-")+".pdf"
    path=out/file
    path.write_bytes(data)
    with pymupdf.open(path) as doc:
        if not len(doc) or doc.is_encrypted:raise ValueError("Empty/encrypted PDF")
        first=" ".join(doc[0].get_text().split())
        dates=re.findall(r"\b\d{1,2}\s+(?:JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)\s+20\d{2}\b",first,re.I)
        # Extract date mentions, not a guessed valid-from/valid-to interpretation.
        page_notes=[]
        for i,page in enumerate(doc):
            text=" ".join(page.get_text().split())
            if re.search(r"(effective date|shall become effective|shall remain in force|shall supersede|cancellation|expires|until)",text,re.I):
                page_notes.append(i+1)
        return dict(**entry,file=file,sha256=hashlib.sha256(data).hexdigest(),bytes=len(data),
                    pages=len(doc),coverDateMentions=dates,applicabilityTextPageCandidates=page_notes,
                    reviewRequired=True)

def build(out):
    out.mkdir(parents=True,exist_ok=False)
    entries,sha=listing()
    valid=[e for e in entries if e["status"]=="listed-valid"]
    selected=valid+[e for e in entries if e["status"]=="listed-invalid" and e["id"] in ("61/26","62/26")]
    report=dict(code="VN",effectiveDate=EFFECTIVE,releaseReady=False,notForNavigation=True,
               portal=PORTAL,portalSHA256=sha,listedValid=len(valid),listedInvalid=len(entries)-len(valid),
               entries=entries,archived=[],errors=[],dateSpecificApplicabilityVerified=False)
    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs=[pool.submit(archive,out,e) for e in selected]
        for e,j in zip(selected,jobs):
            try:report["archived"].append(j.result())
            except Exception as exc:report["errors"].append(dict(id=e["id"],error=str(exc)))
    (out/"sup-inventory.review.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps({k:v for k,v in report.items() if k not in ("entries","archived")},ensure_ascii=False))
    if report["errors"]:raise ValueError("One or more supplement sources not archived")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path)
    build(p.parse_args().output)
