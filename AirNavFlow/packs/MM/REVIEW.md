# Myanmar AIRAC 01/2026 staging — DO NOT USE FOR NAVIGATION

Effective 24 December 2026, not active on 22 December. Source intake is complete for the enumerated downloads, not a complete verified edition. Every review artifact is intentionally excluded from production filenames and sync.

- 34 aerodrome candidates (30 page-1 numeric checklist matches; 4 fallback pages must be verified).
- 31 ENR 5.1 geometry candidates from 52 table identifiers, including approximate sectors. Remaining shapes and vertical layers require manual review; ENR 2 and 5.2 are not consolidated.
- 62 runway rows, 58 communications rows, 46 navaid rows and 32 ATS airspace rows in airport-details review. Merged or incomplete table cells are not guessed.
- 65 route name candidates, no route geometry. 188 chart inventory entries, not unique current charts; no chart alignment or georeferencing.
- OSM and terrain are existing hosted assets. No full importable pack, production manifest update or Garmin delivery is represented.

Reproduce from locally authorized source intake using `python tools/audit_mm_aip_pages.py /path/to/mm-source /tmp/mm-audit`, then `python tools/build_mm_aip_review.py /path/to/mm-source /tmp/mm-audit/page-match-review.json /tmp/mm-review`; supplementary detail extraction: `python tools/extract_mm_ad_details.py /path/to/mm-source /tmp/mm-audit/page-match-review.json /tmp/mm-review/airport-details.review.json` and `python tools/extract_mm_enr_index.py /path/to/mm-source /tmp/mm-audit/page-match-review.json /tmp/mm-review/enroute-index.review.json`. Requires PyMuPDF. Do not put raw AIP sources, release artifacts, or PMTiles in Git. Garmin review file was converted internally and manually annotated as non-operational. Do not rename it to a production sync filename.

Release gates: complete official GEN 0.4 reconciliation (including irregular and chart rows), SUP/NOTAM applicability, aerodrome/frequency/runway and all airspace geometry reviews, geographic data, current chart PDFs and georeferenced ENR, structural preflight, application/watch testing. Never mark releaseReady until gates pass.
