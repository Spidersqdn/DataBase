# Local intake: MM / LA / KH / VN

Country packs require OSM, Terrain, a reviewed Database, Enroute, and Charts. Do not upload official source PDFs, credentials, or local pack folders to GitHub. The review artifacts are not complete databases and fail preflight.

When authorized files are available, use a **local directory outside any Git repository**:

```
MM/
  source-approval.json
  MM.pmtiles
  MM-terrain.pmtiles
  database.json
  enroute.pmtiles
  charts/index.json
  charts/example.pdf
```

Replace MM with LA, KH or VN. Map and Terrain come from their respective Pages repositories. Use a reviewed AirNavFlow database with the correct country code, provinces/airports/airspace sections and `releaseReady: true`; never mark a draft ready merely to satisfy this check. Chart index entries use unique local PDF filenames in `f`.

Example approval fields (fill with actual information; do not commit):

```json
{"country":"MM","localUseAuthorized":true,"source":"authorized issuer","edition":"actual edition","permissionReference":"actual permission reference","reviewedBy":"actual reviewer"}
```

Run locally with Python 3.12: `python tools/preflight_country_pack.py MM /path/to/MM`. The output inventories sizes and SHA-256 checksums and returns failure for missing/invalid components. The script never uploads, publishes, or creates an archive. A pass verifies structural completeness only, not licensing, chart alignment, currentness, or flight safety. Use the application's existing import workflow for locally authorized data. Any subsequent public release requires separate explicit redistribution approval and Pages-size verification. 
