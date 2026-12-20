"""Probe public civil AIP publication metadata; no source files are saved or published."""
import argparse
import datetime as dt
import hashlib
import json
import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlparse
from urllib.request import Request, HTTPRedirectHandler, build_opener

HOSTS = {"ais.gov.mm", "www.ais.gov.mm", "aim.vatm.vn", "www.dcal.gov.la", "dcal.gov.la"}
MM_INDEX = "https://ais.gov.mm/aip-amdts/"
MM_BASE = "https://www.ais.gov.mm/eAIP/2022-05-30/html/index-en-GB.html"
LA_PORTAL = "https://www.dcal.gov.la/en/ans"
LA_OLDER = "https://aim.vatm.vn/images/stories/vnaic.vn/SanPhamDichVu/AIP-SUP/latest%20airac%20aip%20lao%20pdr_amdt%201-20_22.pdf"
RECORD = "https://ais.gov.mm/wp-content/uploads/2025/07/GEN-0.2.pdf"
COVERS = {"2024": ("2024-10-03", "https://ais.gov.mm/wp-content/uploads/2024/09/Cover-Page.pdf"),
          "2025": ("2025-07-10", "https://ais.gov.mm/wp-content/uploads/2025/07/Cover-Page.pdf"),
          "2026": ("2026-12-24", "https://ais.gov.mm/wp-content/uploads/2026/11/Cover-Page.pdf")}

def check_url(url):
    p = urlparse(url)
    if p.scheme != "https" or p.hostname not in HOSTS or p.username or p.password or p.port not in (None, 443):
        raise ValueError("Unapproved publication host")
    return url

class Redirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req, fp, code, msg, headers, check_url(newurl))

def probe(url, pdf=False):
    try:
        opener = build_opener(Redirect())
        headers = {"User-Agent": "AirNavFlow source availability review"}
        if pdf:
            headers["Range"] = "bytes=0-4"
        with opener.open(Request(check_url(url), headers=headers), timeout=30) as res:
            check_url(res.geturl())
            # Only the PDF signature or a bounded HTML publication index is read.
            limit = 5 if pdf else 2 * 1024 * 1024
            data = res.read(limit if pdf else limit + 1)
            ok = data == b"%PDF-" if pdf else len(data) <= limit and "html" in (res.headers.get("Content-Type") or "").lower()
            info = {"url": url, "finalUrl": res.geturl(), "httpStatus": res.status,
                    "contentType": res.headers.get("Content-Type"), "contentRange": res.headers.get("Content-Range"),
                    "reachable": bool(ok)}
            if not pdf and ok:
                info["indexSha256"] = hashlib.sha256(data).hexdigest()
            if not pdf and not ok:
                data = b""
            return info, data
    except Exception as exc:
        return {"url": url, "reachable": False, "errorType": type(exc).__name__}, b""

class Index(HTMLParser):
    def __init__(self):
        super().__init__()
        self.heading = False
        self.text = ""
        self.year = None
        self.links = {}

    def handle_starttag(self, tag, attrs):
        if tag in ("h2", "h3", "h4"):
            self.heading = True
            self.text = ""
        if tag == "a" and self.year:
            href = dict(attrs).get("href", "")
            url = urljoin(MM_INDEX, href)
            if urlparse(url).path.lower().endswith(".pdf"):
                try:
                    check_url(url)
                except ValueError:
                    return
                self.links.setdefault(self.year, set()).add(url)

    def handle_data(self, data):
        if self.heading:
            self.text += data

    def handle_endtag(self, tag):
        if tag in ("h2", "h3", "h4") and self.heading:
            self.heading = False
            match = re.search(r"AIP\s+AMDT[^0-9]*(20[0-9]{2})", self.text, re.I)
            self.year = match.group(1) if match else None

def describe(as_of):
    index, raw = probe(MM_INDEX)
    parser = Index()
    if raw:
        parser.feed(raw.decode("utf-8", errors="replace"))
    base, _ = probe(MM_BASE)
    record, _ = probe(RECORD, pdf=True)
    editions = []
    for year, (date, url) in COVERS.items():
        cover, _ = probe(url, pdf=True)
        editions.append({"amendment": "01/" + year, "effectiveDate": date,
                         "notYetEffective": date > as_of, "listedPdfCount": len(parser.links.get(year, ())),
                         "cover": cover})
    lao, _ = probe(LA_PORTAL)
    old, _ = probe(LA_OLDER, pdf=True)
    return {"checkedOn": as_of, "referenceOnly": True, "releaseReady": False,
            "MM": {"index": index, "legacyPackage": base, "amendmentRecord": record, "amendments": editions,
                   "blockedReason": "Complete consolidated page coverage and current supplements not validated"},
            "LA": {"portal": lao, "historicalPdf": old, "blockedReason": "Complete current authorized AIP edition not located"}}

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    result = describe(dt.datetime.now(dt.timezone.utc).date().isoformat())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))
