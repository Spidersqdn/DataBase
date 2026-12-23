"""Machine review of official AD tables; never a live navigation payload."""
import argparse,json,re
from pathlib import Path
import fitz
p=argparse.ArgumentParser()
p.add_argument("source",type=Path);p.add_argument("audit",type=Path);p.add_argument("output",type=Path)
a=p.parse_args()
audit=json.loads(a.audit.read_text())
items={}; seen=set(); errors=[]
for label,record in sorted(audit["matches"].items()):
    m=re.fullmatch(r"AD2\.(VY[A-Z]{2})-\d+",label)
    if not m:continue
    icao=m[1]
    source=sorted(record["sources"],key=lambda x:(x["file"].startswith("amdt/"),x["file"]))[-1]
    with fitz.open(a.source/source["file"]) as d:
        pg=d[source["page"]-1]; txt=pg.get_text()
        if not re.search(r"RUNWAY PHYSICAL CHARACTERISTICS|ATS COMMUNICATION FACILITIES|RADIO NAVIGATION AND LANDING AIDS|ATS AIRSPACE",txt):continue
        try:tables=pg.find_tables().tables
        except Exception as e:errors.append({**source,"error":str(e)});continue
        for table in tables:
            data=table.extract()
            if not data:continue
            h=[" ".join((x or "").split()).lower() for x in data[0]]
            kind=None
            if len(h)==6 and "rwy" in h[0] and "dimensions" in h[2] and "coordinates" in h[4]:kind="runway"
            elif len(h)==5 and "service designation" in h[0] and "channel" in h[2]:kind="communication"
            elif len(h)==7 and "type of aid" in h[0] and "frequency" in h[2] and "coordinates" in h[4]:kind="navigationAid"
            elif len(h)==5 and "lateral limits" in h[0] and "vertical limits" in h[0]:kind="atsAirspace"
            if not kind:continue
            rows=[]
            for row in data[2:]:
                if not row or not row[0] or row[0].strip().lower() in ("nil","not applicable"):continue
                # preserve extracted factual cells, don't fill merged/missing cells.
                clean=[" ".join(x.split()) if x is not None else None for x in row]
                key=(icao,kind,tuple(clean))
                if key in seen:continue
                seen.add(key);rows.append(clean)
            if rows:items.setdefault(icao,[]).append({"kind":kind,"source":source,"columns":h,"rows":rows})
out={"code":"MM","effectiveDate":"2026-12-24","releaseReady":False,"notForNavigation":True,"airports":items,"errors":errors,"limitations":["Only detected tables from date-matched AD pages; source pages split across tables may be missing.","Cells including runway dimensions may be merged or omitted. No guessed missing values; verify with official AIP and current NOTAM."]}
a.output.write_text(json.dumps(out,indent=2,ensure_ascii=False)+"\n")
from collections import Counter
c=Counter()
for items1 in items.values():
 for r in items1:c[r["kind"]]+=len(r["rows"])
print(len(items),dict(c),len(errors))
