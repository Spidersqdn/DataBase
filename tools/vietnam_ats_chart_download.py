"""Preserve all official ATS chart source files, including a labelled source fallback.
Fallback is not proof of current chart applicability. Never activate this review index."""
import argparse, hashlib, json, re
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import fitz
from vietnam_charts_review import fetch
from vietnam_supplement_inventory import get
from bs4 import BeautifulSoup

HIST_REF="https://aim.vatm.vn/images/stories/vnaic.vn/SanPhamDichVu/AIPVietNam/AIP/2023-12-28-AIRAC/html/eSUP/VV-eSUP-23-47-en-GB.html"
HIST_PDF="https://aim.vatm.vn/images/stories/vnaic.vn/SanPhamDichVu/AIP-SUP/airac-aip-sup-a47_23_approvedbycaav.pdf"
CURRENT_KEYS={"56131":7,"56132":8}
def sha(raw):return hashlib.sha256(raw).hexdigest()
def main():
 p=argparse.ArgumentParser();p.add_argument('catalogue',type=Path);p.add_argument('out',type=Path);a=p.parse_args()
 a.out.mkdir(parents=True,exist_ok=False)
 cat=json.loads(a.catalogue.read_text())
 report=dict(code="VN",effectiveDate=cat["effectiveDate"],releaseReady=False,notForNavigation=True,charts=[],errors=[])
 historic=None
 for c in cat["charts"]:
    key=c["url"].rsplit("/",1)[-1]
    try:
      try:
        raw=fetch(c["url"])
        filename="ENR-ATS-"+key+".pdf"
        with fitz.open(stream=raw,filetype="pdf") as d:
          assert len(d)>0 and not d.is_encrypted
          for pg in d: assert pg.get_pixmap(matrix=fitz.Matrix(.3,.3)).width>0
          pages=list(range(1,len(d)+1))
        (a.out/filename).write_bytes(raw)
        report["charts"].append(dict(**c,file=filename,pdfPages=pages,sha256=sha(raw),status="current-edition-graphic"))
      except HTTPError as e:
        if e.code!=404 or key not in CURRENT_KEYS:raise
        if historic is None:
          html=get(HIST_REF,4*1024*1024)
          text=" ".join(BeautifulSoup(html,"html.parser").get_text(" ",strip=True).split())
          # The official historical SUP identifies both exact graphic IDs.
          for k,title in [("56131","EN-ROUTE HOLDING CHART 1"),("56132","EN-ROUTE HOLDING CHART 2")]:
            if not re.search(re.escape(title)+r".{0,100}?graphics/"+k,text,re.I):raise ValueError("Historical chart ID mismatch "+k)
          historic=get(HIST_PDF,100*1024*1024)
          if not historic.startswith(b"%PDF"):raise ValueError("historical source is not PDF")
          with fitz.open(stream=historic,filetype="pdf") as d:
            assert len(d)==8 and not d.is_encrypted
            for n in (7,8):assert d[n-1].get_pixmap(matrix=fitz.Matrix(.3,.3)).width>0
          (a.out/"SUP-47-23-original.pdf").write_bytes(historic)
          report["fallbackReference"]=dict(html=HIST_REF,htmlSHA256=sha(html),pdf=HIST_PDF,pdfSHA256=sha(historic),reason="Target edition references the same source graphic IDs but target files return HTTP 404. Original historical SUP retained; operational currency not established.")
        report["charts"].append(dict(**c,file="SUP-47-23-original.pdf",pdfPages=[CURRENT_KEYS[key]],sha256=sha(historic),status="historical-source-fallback-review-only",currentEditionHTTPStatus=404,sourceGraphicID=key))
    except Exception as err:report["errors"].append(dict(page=c["page"],error=str(err)))
 (a.out/"index.review.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n")
 print(json.dumps(dict(current=sum(x["status"]=="current-edition-graphic" for x in report["charts"]),fallback=sum(x["status"].startswith("historical") for x in report["charts"]),errors=report["errors"],releaseReady=False)))
 if report["errors"] or len(report["charts"])!=14:raise ValueError("incomplete source chart review")
if __name__=="__main__":main()
