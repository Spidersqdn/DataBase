# ANF-Thailand (migration staging)

The airport and airspace JSON snapshots are copied unchanged from the current AirNavFlow app repository. `CoWork/AD.txt` and `CoWork/RWY.txt` remain the authoritative shared files. The app's administrative-province layer is fetched from OpenGISData-Thailand; do not replace it with the military-district overlay. Build the final `database.json` from the approved sources, with AD/RWY included as a generated snapshot.

**No production cutover:** current map, terrain, enroute and chart paths remain unchanged until a capacity-safe storage destination and client compatibility have been validated. The general Pages build excludes staging packs; do not publish both the complete `.airnavpack` archive and all unpacked copies on the same Pages site. No confidential source data belongs in a public country pack.

## Size checkpoint (18 Dec 2026)

- Last successful Pages artifact (all projects, run 50074112026): 1,061,187,664 compressed bytes. This is not an exact uncompressed site size.
- TH OSM 253 MiB; terrain 112 MiB; enroute 11 MiB; compact AIP chart trial 322,304,130 bytes (42 PDF bundles).
- FalCon2CP 229 + 66 MiB maps; MY OSM ~153 MB and terrain 190,977,809 bytes before MY enroute/charts.
- A single GitHub Pages site cannot safely host all these files with an additional country pack (1 GB published-site limit). Separate large release assets or compatible object storage from the Pages registry; test CORS/range and offline install before migration.
