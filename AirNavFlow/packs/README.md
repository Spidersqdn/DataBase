# AirNavFlow country packs

Country-owned data and build/review sources belong here, under ISO 3166-1 alpha-2 directories (`TH`, `MY`, etc.). This folder is not shared with FalCon2CP or other project folders. `CoWork/` remains the source of shared data.

Release layout (only after review): `manifest.json`, `database.json`, `osm.pmtiles`, `terrain.pmtiles`, `enroute.pmtiles`, and `charts/`. A pack registry will list approved versions and download destinations. Never publish a draft/review directory or confidential files as a public pack.

Large generated assets should not be committed to Git or duplicated as both unpacked files and complete archives on GitHub Pages. Pages has a 1 GB site limit shared by every project published from this repository. Preserve existing production URLs until a storage migration and client compatibility test are complete. Malaysia remains review-only.

## MM, LA, KH, VN preparation (2026-12-19)

The four country directories contain source inventories only. The global OSM and terrain packs are already hosted in MapData and TerrainData respectively. Their links and checked sizes are recorded in each `source.json`. Do not duplicate these PMTiles in DataBase.

| Code | Aviation source | Review status |
| --- | --- | --- |
| MM | [Myanmar DCA AIS](https://ais.gov.mm/) | Subscription/edition/reuse unresolved |
| LA | [Lao DCA ANS](https://www.dcal.gov.la/en/ans) | Current AIP edition/access unresolved |
| KH | [Cambodia CATS eAIP](https://aim.cats.com.kh/eaip.html) | Registration and terms; reuse unresolved |
| VN | [CAAV AIP link](https://english.caa.gov.vn/doc/others/aip-viet-nam.htm) | Current VNAIC edition/reuse unresolved |

Before a full pack release:
1. Pin the authorised current AIP AIRAC/effective date, amendment and provenance; do not treat old or unverified material as current.
2. Prepare administrative polygons and validated database in the country schema. Keep missing values explicit; never fill from another country.
3. Verify redistribution rights before creating chart/enroute derivatives. Review georeferencing and coverage against source.
4. Review data independently, including amendments and SUP/NOTAM; track omissions and review flags. Planning only; official aeronautical sources prevail.
5. Stage permitted generated assets from a release, not Git. Use the country-specific DataBase paths for database, enroute and charts; enforce the 1 GB site cap.
6. Validate app and Garmin pack schema, and check offline imports/exports and actual deployed range requests before enabling full pack.

Currently no country aviation data, charts, Garmin data, or enroute files are released by this preparation.
