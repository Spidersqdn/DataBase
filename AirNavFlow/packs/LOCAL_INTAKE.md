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

## Local archive build

Once the reviewed inputs pass preflight, run `python tools/build_local_country_pack.py MM /path/to/MM /path/to/ANF-Myanmar.airnavpack` (LA likewise). The builder streams files to a local archive using the app's v1 manifest and verified byte sizes/checksums; requires a local filesystem supporting hard links for the final no-overwrite operation. It never publishes or downloads data. Do not share the archive unless the relevant rights authorize that distribution; it includes local unencrypted PDFs. Tests use synthetic files, not real charts. Import on iOS still requires a device test and sufficient storage.
