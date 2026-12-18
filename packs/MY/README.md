# ANF-Malaysia (MY) — source review / draft

**Not an installable Pack. Not for navigation or operational flight use.**

First pass from the official Civil Aviation Authority of Malaysia (CAAM)
[eAIP portal](https://aip.caam.gov.my/). Pinned issue: AIP AMDT 04/26, effective
03 Nov 2026 (portal checked 18 Dec 2026). Recheck the portal, SUP and NOTAM
on every review; do not assume this issue is current forever.

- `source.json`: source edition, 23 initial AD candidates from AD 1.5,
  candidate section paths for ENR/AD and source coverage. AD 1.5 is not a full
  airfield inventory or proof of current certificate validity.
- `airports.seed.json`: 9 manually source-checked AD 2.1/2.2 facts (ARP and
  elevation), with a source URL per airport. No IATA, RWY or frequencies are
  inferred. This is a partial review dataset, not the app's Database.
- `tools/malaysia_aip.mjs`: reads official issue HTML, extracts draft airport
  facts, records source hashes and candidate PDF links and reports unavailable
  or ambiguous pages. It does not copy chart PDFs, invent boundaries or
  publish a Pack. Run `node --test tools/test_malaysia_aip.mjs` then
  `node tools/malaysia_aip.mjs malaysia-review` (Node 22+ and internet).
  The manual workflow **Malaysia AIP source review** can produce the same
  review artifact; a failed page leaves an explicit error, not an empty area.

## Release checklist
- Reconcile against the complete AD 1.3 / AD 4 index and AD 2; check ARP,
  elevation, runway/thresholds, communication and navigation aid records.
- Review both FIRs: ENR 2, 3, 4 and 5, including P/R/D geometries, units,
  limits, arcs and schedules. Never approximate missing boundaries.
- Source administrative-state boundaries, OSM vector map and elevation from
  separately licensed datasets using Malaysian coverage.
- Confirm CAAM reuse/distribution terms before publishing chart files.
  Derive ENROUTE from ENR 6 and airport chart catalogue from AD 2.24;
  visually check compression/legibility and georeferencing.
- Build the five AirNavFlow sections (Database, OSM, Terrain, ENROUTE, Chart)
  and verify them independently before producing `ANF-Malaysia.airnavpack`.
  Keep the country key MY. No change to Thai downloads or caches.
