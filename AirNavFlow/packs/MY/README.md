# ANF-Malaysia (MY) — staging, not an installable Pack

**Planning only. Do not use this partial dataset as operational aviation information.**

CAAM [eAIP portal](https://aip.caam.gov.my/): AIP AMDT 04/26 effective
03 Nov 2026 (checked 18 Dec 2026). Recheck the effective issue, SUP, NOTAM and
source page dates before completing the database.

## Actual source staging
- `airports.seed.json`: 11 manually source-checked AD 2.1/2.2 records (ARP,
  elevation), source URL per record. AD 1.5 identifies an initial 23 candidates
  but is not the complete airfield/heliport inventory.
- `airspace.seed.json`: 111 ENR 5.1 named areas/transit corridor records
  (including related WS/Brunei areas appearing in Malaysia's publication);
  47 simple circle/polygon **candidates**, 64 requiring manual geometry review.
  All limits, activation times and boundaries still require independent review.
  No approximate arcs, coastal lines or omitted exclusions are treated as valid.
- `boundaries-source.json`: pinned 16-state/federal-territory ADM1 dataset
  (2017 represented year; geoBoundaries build Nov 2026, OSM/Wambacher, ODbL).
  This is geographic reference, not AIP jurisdiction/airspace.
- `tools/malaysia_aip.mjs` fetches pinned AD 1.3 and AD 2/ENR.
  Records source hashes, candidate PDF URLs and explicit errors. AD 4,
  runway/frequency/navigation details and completeness still need review.
- `AirNavFlow/packs/MY/review/` holds review-only outputs (`airspace.inventory.json`,
  `airspace.candidate.geojson`, `airspace.partial-fir.geojson`, `chart.catalogue.json`,
  `enroute-georef.review.json`). `tools/build_database_my.mjs` assembles a
  review-only `database.review.json` in AirNavFlow Pack schema (still retaining
  `reviewRequired: true` so `malaysia_pack.mjs` blocks release until human QA).
- The Malaysia AIP source review workflow runs source extraction and creates a
  review artifact, plus separate optional OSM and Terrarium assets (public
  geographic data only; **no CAAM chart PDFs**). It uses the same Protomaps
  and AWS Terrain Tiles sources as Thailand, z13 and z10 respectively.
  Coverage bbox 98,0,120,8.5 includes both regions and nearby sea/land,
  not the complete FIRs. Do not rely on it as terrain/obstacle clearance.

## Building the final offline archive locally
Do not import the seed files into the app as a finished database. Review the
full AD/ENR source, resolve every relevant area and cross-check the charts
against current SUP/NOTAM, and confirm rights before distributing CAAM PDFs or
derived raster tiles. Finish and review ENR 6 chart georeferencing first.

Arrange reviewed local inputs:
```
reviewed-my/
  database.json      # provinces + airports + airspace in ANF app schema
  MY.pmtiles         # vector OSM
  MY-terrain.pmtiles # Terrarium PNG
  enroute.pmtiles    # authorized, independently checked ENR 6 raster
  charts/WMKK.pdf    # authorized, readable AD 2.24 airport PDF(s)
  charts/index.json  # optional per-page labels, geo, nts from tools/malaysia_charts.py --georef
  review.json        # review-template.json filled by human reviewer + input SHA256 hashes
```
Run `node tools/malaysia_pack.mjs reviewed-my ANF-Malaysia.airnavpack`.
The builder checks explicit review approval, hashes, file headers and basic
database structure, attaches `pages`/`labels`/`geo`/`nts` from `charts/index.json`
when present, then streams the same v1 archive manifest + bytes as
AirNavFlow Export Pack. It never writes chart files into the public repository.
A file >200 MB for charts is warned about, not forcibly degraded.
The structural checks do not prove aviation data correctness. Final human QA
must check completeness, license, readability and georeference.
