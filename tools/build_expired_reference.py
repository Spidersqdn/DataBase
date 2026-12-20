"""Create marked historical civil reference documents, separate from navigation layers."""
import argparse
import hashlib
import json
import re
import subprocess
import tempfile
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urlparse
import fitz

LA_URL = "https://aim.vatm.vn/images/stories/vnaic.vn/SanPhamDichVu/AIP-SUP/latest%20airac%20aip%20lao%20pdr_amdt%201-20_22.pdf"
MM_URLS = (
    "https://www.ais.gov.mm/eAIP/2022-05-30/pdf/ENR-2.1.pdf",
    "https://www.ais.gov.mm/eAIP/2022-01-21-AIRAC/pdf/ENR-2.1.pdf",
    "https://www.ais.gov.mm/eAIP/2020-06-04-AIRAC/pdf/ENR-2.1.pdf",
    "https://www.ais.gov.mm/eAIP/2019-10-24-AIRAC/pdf/ENR-2.1.pdf",
    "https://www.ais.gov.mm/eAIP/2017-12-07-AIRAC/pdf/ENR-2.1.pdf",
)
ALLOWED = {"aim.vatm.vn", "www.ais.gov.mm", "ais.gov.mm"}
MAX = 200 * 1024 * 1024

def get_pdf(url, dst):
    with urlopen(Request(url, headers={"User-Agent":"AirNavFlow historical reference","Accept-Encoding":"identity"}), timeout=90) as res:
        if urlparse(res.geturl()).hostname not in ALLOWED or res.status != 200:
            raise ValueError("Unexpected source")
        size = 0
        with dst.open("wb") as f:
            while chunk := res.read(1024*1024):
                size += len(chunk)
                if size > MAX:
                    raise ValueError("Source exceeds limit")
                f.write(chunk)
    with dst.open("rb") as f:
        if f.read(5) != b"%PDF-":
            raise ValueError("Not a PDF")
    with dst.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()

def norm(text):
    return re.sub(r"\s+", " ", re.sub(r"[^A-Z0-9.-]+", " ", text.upper())).strip()

def page_text(page):
    return norm(page.get_text())

def ocr_title(page):
    # Inspect title recognition only; never emit OCR text or operational detail.
    with tempfile.TemporaryDirectory() as tmp:
        img = Path(tmp)/"page.png"
        page.get_pixmap(dpi=105, alpha=False).save(img)
        result = subprocess.run(["tesseract",str(img),"stdout","--psm","11"],capture_output=True,
                                text=True,timeout=45,check=True)
        return norm(result.stdout)

def chart_kind(text):
    lower = bool(re.search(r"LOWER(?: ATS)? EN.? ?ROUTE CHART", text))
    upper = bool(re.search(r"UPPER(?: ATS)? EN.? ?ROUTE CHART", text))
    if lower == upper:
        return None
    return "lower" if lower else "upper"

def airspace_page(page):
    # Header identifier, not table of contents. ENR2.1 only, not military or restricted-area sections.
    r = page.rect
    top = fitz.Rect(r.x0,r.y0,r.x1,r.y0+min(100,r.height*.15))
    text = norm(page.get_text(clip=top))
    return bool(re.search(r"ENR\s*2\.1\s*-\s*\d+",text))

def stamped(doc, pages, output, label):
    out = fitz.open()
    for index in pages:
        original = doc[index]
        width,height = original.rect.width,original.rect.height
        banner = max(60, width*.055)
        page = out.new_page(width=width,height=height+banner)
        page.show_pdf_page(fitz.Rect(0,banner,width,height+banner),doc,index)
        page.draw_rect(fitz.Rect(0,0,width,banner),color=(.7,0,0),fill=(1,.94,.94),width=1)
        for text, font_size, baseline in (("EXPIRED ISSUE", min(18,width/20), 23),
                ("NOT FOR NAVIGATION | HISTORICAL REFERENCE", min(10,width/48), 42)):
            text_width = fitz.get_text_length(text, fontname="hebo", fontsize=font_size)
            page.insert_text((max(4,width-10-text_width),baseline),text,fontsize=font_size,
                             fontname="hebo",color=(.75,0,0),overlay=True)
    out.set_metadata({"title":"EXPIRED ISSUE - "+label,"subject":"Historical reference only; not for navigation"})
    output.parent.mkdir(parents=True,exist_ok=True)
    out.save(output,garbage=4,deflate=True)
    out.close()
    with fitz.open(output) as check:
        if len(check)!=len(pages) or any("EXPIRED ISSUE" not in p.get_text() or "NOT FOR NAVIGATION" not in p.get_text() for p in check):
            raise ValueError("Missing warning or page")

def item(doc, pages, folder, filename, title, kind, source, sha):
    if not pages:
        return None
    dst = folder/filename
    stamped(doc,pages,dst,title)
    return {"file":filename,"title":title,"kind":kind,"source":source,"sourceSha256":sha,
            "sourcePages":[i+1 for i in pages],"pages":len(pages),"expired":True,"notForNavigation":True,
            "bytes":dst.stat().st_size}

def build(folder):
    folder.mkdir(parents=True,exist_ok=True)
    results = {"LA":{"documents":[],"notes":[]},"MM":{"documents":[],"notes":[]}}
    with tempfile.TemporaryDirectory() as tmp:
        temp=Path(tmp)
        la=temp/"la.pdf"
        try:
            sha=get_pdf(LA_URL,la)
            with fitz.open(la) as doc:
                air=[i for i,p in enumerate(doc) if airspace_page(p)]
                # Known ENR6 index at PDF page 199. Check only following chart candidates, never other ENR5/AD sections.
                found={}
                candidates=[]
                for i in range(199,min(204,len(doc))):
                    page=doc[i]
                    text=page_text(page)
                    images=len(page.get_images())
                    drawings=len(page.get_drawings())
                    if images or drawings>25:
                        kind=chart_kind(text) or chart_kind(ocr_title(page))
                    else:
                        kind=None
                    candidates.append({"page":i+1,"images":images,"drawings":drawings,"identifiedChart":kind})
                    if kind and kind not in found:
                        found[kind]=i
                print(json.dumps({"country":"LA","pdfPages":len(doc),"airspacePageCount":len(air),"chartCandidates":candidates}),flush=True)
                af=item(doc,air,folder/"LA","LA-ENR2.1-EXPIRED.pdf","Laos ENR 2.1 (historical)","airspace-source",LA_URL,sha)
                if af: results["LA"]["documents"].append(af)
                for kind,i in found.items():
                    entry=item(doc,[i],folder/"LA",f"LA-ENROUTE-{kind.upper()}-EXPIRED.pdf",f"Laos {kind} ENROUTE (historical)","enroute-chart",LA_URL,sha)
                    results["LA"]["documents"].append(entry)
                if len(found)<2:
                    results["LA"]["notes"].append("Not all actual lower/upper chart images could be identified; no substitute chart manufactured.")
        except Exception as exc:
            results["LA"]["notes"].append("Source review failed: "+type(exc).__name__+": "+str(exc)[:120])
        for url in MM_URLS:
            try:
                mm=temp/"mm.pdf"
                sha=get_pdf(url,mm)
                with fitz.open(mm) as doc:
                    pages=[i for i,p in enumerate(doc) if airspace_page(p)]
                    if not pages:
                        continue
                    entry=item(doc,pages,folder/"MM","MM-ENR2.1-EXPIRED.pdf","Myanmar ENR 2.1 (historical)","airspace-source",url,sha)
                    results["MM"]["documents"].append(entry)
                    break
            except Exception as exc:
                print(json.dumps({"country":"MM","source":url,"status":type(exc).__name__}),flush=True)
        results["MM"]["notes"].append("Official legacy ENR6 states NIL; no actual chart included.")
    for code, result in results.items():
        (folder/code).mkdir(exist_ok=True)
        (folder/code/"historical-index.json").write_text(json.dumps({"code":code,"expired":True,"notForNavigation":True,**result},indent=2)+"\n")
    print(json.dumps({c:{"documents":[{"file":d["file"],"kind":d["kind"],"pages":d["pages"],"bytes":d["bytes"]} for d in v["documents"]],"notes":v["notes"]} for c,v in results.items()}),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path)
    build(p.parse_args().output)
