# AirNavFlow country packs

Country-owned data and build/review sources belong here, under ISO 3166-1 alpha-2 directories (`TH`, `MY`, etc.). This folder is not shared with FalCon2CP or other project folders. `CoWork/` remains the source of shared data.

Release layout (only after review): `manifest.json`, `database.json`, `osm.pmtiles`, `terrain.pmtiles`, `enroute.pmtiles`, and `charts/`. A pack registry will list approved versions and download destinations. Never publish a draft/review directory or confidential files as a public pack.

Large generated assets should not be committed to Git or duplicated as both unpacked files and complete archives on GitHub Pages. Pages has a 1 GB site limit shared by every project published from this repository. Preserve existing production URLs until a storage migration and client compatibility test are complete. Malaysia remains review-only.
