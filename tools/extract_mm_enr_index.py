"""ENR source-review index; does not construct navigational route geometry."""
import argparse,json,re
from pathlib import Path
import fitz
p=argparse.ArgumentParser()
p.add_argument('source',type=Path);p.add_argument('audit',type=Path);p.add_argument('output',type=Path);a=p.parse_args()
audit=json.loads(a.audit.read_text())
entries=[]
for label,record in sorted(audit['matches'].items()):
    if not re.fullmatch(r'ENR3\.[13]-\d+',label):continue
    src=sorted(record['sources'],key=lambda x:(x['file'].startswith('amdt/'),x['file']))[-1]
    with fitz.open(a.source/src['file']) as d:
        t=d[src['page']-1].get_text()
    # Identify explicit route designators near the route availability label.
    ids=re.findall(r'(?i)Route availability:\s*([A-GI-Z]{1,2}\d{1,4})\b',t)
    if ids: entries.append({"pageLabel":label,"source":src,"routeDesignators":ids})
a.output.write_text(json.dumps({"code":"MM","effectiveDate":"2026-12-24","releaseReady":False,"notForNavigation":True,"entries":entries,"limitations":["Index of machine-recognized route names on date-matched ENR 3.1/3.3 pages only. No routes or waypoint geometry, no altitude or direction guidance. Review continuation pages and chart identity manually."]},indent=2)+"\n")
print(len(entries),sum(len(x['routeDesignators']) for x in entries))
