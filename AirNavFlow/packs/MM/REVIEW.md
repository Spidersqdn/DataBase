# Myanmar AIRAC 01/2026 — source review, NOT FOR NAVIGATION

Effective 24 December 2026; not active on 23 December. This PR remains draft. No production manifest, watch sync or Pages deployment changes.

## Results

- 448 of 449 captured numeric checklist rows matched by PDF label/date, OCR plus manual checks. GEN 0.6-2 printed date conflicts with its checklist; irregular rows still require review.
- 34 aerodrome candidate locations, all with source page matches. 68 runway, 62 communications, 48 navaid and 35 ATS airspace table rows detected, not approved or independently checked.
- 74 candidate geometry records covering 33 of 53 ENR 5.1 table identifiers. 7 explicit coordinate sequences self-intersect, so excluded without silent point reordering. Complex, duplicated and other ENR airspace remain unresolved. Multi-sector arcs are mathematical approximations and each layer is flagged.
- 67 route index candidates; 60 ordered page-local waypoint sequences (166 waypoint rows). Seven unmatched; no validated connectivity graph.
- 100 captured AD chart rows matched by exact label/date or manual visual verification. 100-page private review archive built and ZIP/PDF checked. This is not a full verified chart catalogue; charts have not been georeferenced. File index and hashes only are committed, no source PDFs.
- Seven SUP file statuses reviewed. 01/2023 superseded by 05/2023. 01/2026 superseded only at 24 December effective time. Others pending AIP incorporation/NOTAM verification.
- Geographic-only pack already built by successful workflow [50622722654](https://github.com/Spidersqdn/DataBase/actions/runs/50622722654), artifact 17364847104. It is not a full aviation pack.
- Five structural review tests passed locally (review flags, polygon topology including converted Garmin, airport count, chart index, release blockers). No app/watch certification.

## Static offline display review (23 December)

- All 34 ARPs assigned to the 15 administrative areas using the existing geographic reference artifact. Boundary source and exact reference hash recorded. Full province geometry remains in that reference artifact, not duplicated in Git.
- AD/RWY display fields now supplied in the shared pipe format: 60 communication, 48 navaid and 64 runway-end candidates. Missing thresholds and a threshold-distance discrepancy exclude two runway pairs from map rendering. Two frequency/call-sign discrepancies are excluded, with the original source rows retained. Runway true headings are derived from the published threshold pairs, not certified bearings.
- Mandalay name extraction corrected from the original AD 2.2 heading. Garmin preview rebuilt from the display data; 33 airports have detail rows.
- All 35 captured AD 2.17 ATS rows have a separate review inventory. No ATS layer is enabled before ENR 2 reconciliation.
- Static offline review does not ingest live NOTAM. Current official AIP/SUP/NOTAM must be checked separately before flight. Future-effective content must not be enabled before 24 December.

## Reproduce local review

Use authorized local source intake; do not commit source PDFs, PMTiles or generated charts. The expanded numeric review is recorded in page-reconciliation.review.json, including individual source references. Run the existing audit and supplement the manual and OCR findings with this recorded audit. Then run:

```
python tools/build_mm_aip_review.py /path/to/mm-source AirNavFlow/packs/MM/page-reconciliation.review.json /tmp/mm-review
python tools/extend_mm_sectors_review.py /path/to/mm-source /tmp/mm-review/database.review.json
python tools/extract_mm_ad_details.py /path/to/mm-source AirNavFlow/packs/MM/page-reconciliation.review.json /tmp/mm-review/airport-details.review.json
python tools/extract_mm_enr_index.py /path/to/mm-source AirNavFlow/packs/MM/page-reconciliation.review.json /tmp/mm-review/enroute-index.review.json
python tools/extract_mm_routes_review.py /path/to/mm-source /tmp/mm-review/enroute-index.review.json /tmp/mm-review/routes.review.json
python tools/assemble_mm_chart_review.py /path/to/mm-source AirNavFlow/packs/MM/chart-pages.review.json /tmp/MM-charts-review.zip
python tools/enrich_mm_aip_review.py /tmp/mm-review /path/to/MM/reference.json
python tools/test_mm_aip_review.py AirNavFlow/packs/MM
```

Requires PyMuPDF. Chart review archive is private only. Do not rename review files as production files. Tests exercise structure and explicitly require release blockers to remain visible; they do not certify the data.

## Release blockers

- Confirm date conflict and self-intersecting source descriptions with AIS; resolve remaining airspace geometries, ENR2 and ENR5.2.
- Obtain current SUP/NOTAM and PIB from the official Pilot Portal, reconcile with current edition when in effect.
- Independent chart/route/airport/airspace check, validated geographic fields, chart georeferencing and ENR tiles, complete preflight and actual app and Garmin tests. Do not set releaseReady or publish until gates pass.


## ENR PDF calibration and private static bundle

Visual and pixel measurements of ENR 3.1-INTL and ENR 3.1-DOM show converging meridians. The bottom and top longitude tick spacing differs; do not stretch these charts as simple axis-aligned WGS84 rasters. The dated source pages and measurements are recorded in enroute-georef.review.json. Projection identification and independent control-point validation remain necessary.

The private bundle assembler combines reviewed JSON, all 15 original geographic boundary geometries, 100 captured AD chart pages and 2 ENR chart pages. It checks source hashes, ZIP integrity and single-page PDF readability. It deliberately creates a ZIP, not an AirNavFlow country pack; no app/Watch sync, no operational activation.

```
python tools/assemble_mm_static_review.py /path/to/mm-source AirNavFlow/packs/MM /path/to/MM/reference.json /tmp/ANF-Myanmar-static-AIP-review.zip
```
