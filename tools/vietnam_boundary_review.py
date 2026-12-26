"""Check the post-2025 Vietnam ADM1 candidate from HDX; never deploy."""
import argparse
import hashlib
import io
import json
import re
import time
import zipfile
import unicodedata
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, HTTPRedirectHandler, build_opener

from country_review import valid_ring, write_json

DATASET = "3cb544a9-9d04-4f54-94e2-93230efd8ceb"
API = "https://data.humdata.org/api/3/action/package_show?id=" + DATASET
HOSTS = {"data.humdata.org"}
OPEN_LICENSES = {"cc-by", "cc-by-igo", "cc-by-4.0", "hdx-odc-by", "odc-by", "cc-zero", "cc0"}
LIMIT = 100 * 1024 * 1024
UNZIP_LIMIT = 400 * 1024 * 1024
# Official 34 localities, checked against the HDX source code/name pairs.
EXPECTED = dict(enumerate(["Cao Bằng","Điện Biên","Hà Nội","Hà Tĩnh","Lai Châu","Lạng Sơn","Nghệ An","Quảng Ninh","Sơn La","Thanh Hóa","Huế","An Giang","Bắc Ninh","Cà Mau","Cần Thơ","Đà Nẵng","Đắk Lắk","Đồng Nai","Đồng Tháp","Gia Lai","Hải Phòng","Hưng Yên","Khánh Hòa","Lâm Đồng","Lào Cai","Ninh Bình","Phú Thọ","Quảng Ngãi","Quảng Trị","Tây Ninh","Thái Nguyên","TP. Hồ Chí Minh","Tuyên Quang","Vĩnh Long"], 1))
EXTRA = {"XPI": "Paracel Islands", "XSI": "Spratly Islands"}

def fetch(url, attempts=4):
    def check(u, redirect=False):
        p = urlparse(u)
        host = p.hostname or ""
        trusted = host in HOSTS or host.endswith(".humdata.org") or (redirect and host == "s3.us-east-1.amazonaws.com")
        if p.scheme != "https" or not trusted or p.username or p.password:
            raise ValueError(f"Unexpected HDX download host: {host}")
    class CheckedRedirect(HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            check(newurl, redirect=True)
            return super().redirect_request(req, fp, code, msg, headers, newurl)
    check(url)
    opener = build_opener(CheckedRedirect())
    last_err = None
    for attempt in range(attempts):
        try:
            with opener.open(Request(url, headers={"User-Agent": "AirNavFlow boundary review"}), timeout=90) as res:
                check(res.geturl(), redirect=True)
                data = res.read(LIMIT + 1)
                if len(data) > LIMIT:
                    raise ValueError("HDX response exceeds 100 MiB")
                return data, {"url": urlparse(res.geturl())._replace(query="", fragment="").geturl(), "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
        except HTTPError as err:
            last_err = err
            if err.code not in (429, 500, 502, 503, 504) or attempt + 1 == attempts:
                raise
        except (URLError, TimeoutError, OSError) as err:
            last_err = err
            if attempt + 1 == attempts:
                raise
        time.sleep(2 ** attempt)
    raise last_err

def resource_from(metadata):
    if metadata.get("id") != DATASET or metadata.get("private") is not False:
        raise ValueError("Unexpected or non-public HDX dataset")
    if metadata.get("license_id", "").lower() not in OPEN_LICENSES:
        raise ValueError("Explicit supported attribution/open licence required")
    if not metadata.get("license_title"):
        raise ValueError("Missing licence title")
    choices = [r for r in metadata.get("resources", [])
               if r.get("name", "").lower().endswith(".geojson.zip")]
    if len(choices) != 1 or not choices[0].get("url"):
        raise ValueError("Expected one GeoJSON ZIP resource")
    return choices[0]

def normalize_geojson(data):
    if data.get("type") != "FeatureCollection" or not isinstance(data.get("features"), list):
        raise ValueError("Expected ADM1 FeatureCollection")
    result, ids, excluded = [], set(), {}
    for f in data["features"]:
        p = {k.lower(): v for k, v in (f.get("properties") or {}).items()}
        key = p.get("adm1_pcode") or p.get("adm1_pcod")
        name = p.get("adm1_name") or p.get("adm1_en") or p.get("adm1_vi")
        if not isinstance(key, str) or not isinstance(name, str) or f.get("type") != "Feature":
            raise ValueError("Missing ADM1 identity")
        name = unicodedata.normalize("NFC", name.strip())
        if key in ids:
            raise ValueError("Duplicate ADM1 identity")
        ids.add(key)
        # HDX supplies separate geographic features for these island groups.
        # They are not additional provinces in the official count of 34.
        # Record, never silently drop them, without expressing a sovereignty view.
        if key in EXTRA and name == EXTRA[key]:
            excluded[key] = name
            continue
        if not re.fullmatch(r"VNM\.\d{3}", key) or EXPECTED.get(int(key[4:])) != name:
            raise ValueError(f"Unexpected ADM1 identity: {key} {name}")
        g = f.get("geometry") or {}
        poly = [g.get("coordinates")] if g.get("type") == "Polygon" else g.get("coordinates") if g.get("type") == "MultiPolygon" else None
        if not poly or not all(isinstance(rings, list) and rings and all(valid_ring(r) for r in rings) for rings in poly):
            raise ValueError(f"Invalid ADM1 polygon: {key}")
        result.append({"type": "Feature", "geometry": g, "properties": {"name": name, "pcode": key}})
    if len(result) != 34:
        raise ValueError(f"Expected 34 recognised provincial units; got {len(result)}")
    return {"type": "FeatureCollection", "features": result, "excludedNonProvinceFeatures": excluded}

def read_zip(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        files = [i for i in z.infolist() if not i.is_dir()]
        if len(files) > 30 or sum(i.file_size for i in files) > UNZIP_LIMIT:
            raise ValueError("ZIP exceeds safety limit")
        members = [i for i in files if re.search(r"adm(?:in)?[_ -]?1(?![0-9])", i.filename.lower())
                   and i.filename.lower().endswith((".geojson", ".json"))]
        if len(members) != 1:
            raise ValueError("Expected one ADM1 GeoJSON ZIP member; found: " + ", ".join(i.filename for i in files)[:1000])
        with z.open(members[0]) as f:
            return normalize_geojson(json.load(f))

def build(output):
    output.mkdir(parents=True, exist_ok=False)
    raw, provenance = fetch(API)
    response = json.loads(raw)
    if response.get("success") is not True:
        raise ValueError("HDX API did not succeed")
    metadata = response["result"]
    report = {"code": "VN", "releaseReady": False, "status": "licence-check",
              "expectedADM1": 34, "metadataSource": provenance,
              "licenseId": metadata.get("license_id"), "licenseTitle": metadata.get("license_title"),
              "licenseUrl": metadata.get("license_url"), "datasetTitle": metadata.get("title"),
              "datasetUrl": "https://data.humdata.org/dataset/" + DATASET,
              "attribution": "General Statistics Office of Vietnam (GSO); UN OCHA / HDX"}
    write_json(output / "review-report.json", report)
    try:
        resource = resource_from(metadata)
        raw, source = fetch(resource["url"])
        report.update(source=source, resourceId=resource.get("id"))
        candidate = read_zip(raw)
    except Exception as exc:
        report.update(status="blocked", reason=str(exc))
        write_json(output / "review-report.json", report)
        raise
    report.update(status="draft", provinceCandidates=len(candidate["features"]), source=source,
                  resourceId=resource.get("id"), excludedNonProvinceFeatures=candidate["excludedNonProvinceFeatures"], warning="Independent names, topology, licence and attribution review required")
    write_json(output / "provinces.candidate.geojson", candidate)
    write_json(output / "review-report.json", report)
    print(json.dumps(report, ensure_ascii=False))

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    build(p.parse_args().output)
