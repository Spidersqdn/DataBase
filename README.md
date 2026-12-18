# DataBase

Big data files for AirNavFlow, FalCon2CP and future projects, served on GitHub Pages.

One folder per project, served at https://spidersqdn.github.io/DataBase/<folder>/

- `AirNavFlow/thailand.pmtiles` offline OSM map (~260 MB) and `AirNavFlow/elevation.pmtiles` elevation (~117 MB), built by the workflow
- `AirNavFlow/ENROUTE.pdf` AIP enroute chart; the workflow turns it into `AirNavFlow/enroute.pmtiles` (georeferenced from the lat/long labels on the frame, white made transparent, zoom 5-10) shown in the app as MAP "ENROUTE (AIP)". New AIRAC: upload the new PDF with the same name.
- `CoWork/places.json` offline place-search index (towns, villages, airfields, hospitals, temples, peaks, dams ...: Thai + English names, lat/lon) built at deploy by `tools/places_index.py` from `thailand.pmtiles`; used by AirNavFlow and FalCon2CP. Format: `{"kinds":[...],"p":[[name_th,name_en,lat,lon,kind_index],...]}`
- `AirNavFlow/charts/` stores encrypted source charts (AES-256-GCM, `tools/charts_crypt.py`). Pages serves confirmed AIP charts without a password. Name scans verified as AIP with an ` AIP` suffix before the file extension. Jeppesen charts display an ` JEPP` suffix and stay encrypted. Charts with an unverified publisher also stay encrypted. The password comes from the Actions secret `CHART_KEY`.
- `FalCon2CP/` legacy project pointer. The two PMTiles maps are now hosted by [FalCon2CP Pages](https://spidersqdn.github.io/FalCon2CP/) from its own `falcon2cp-maps` Release. Shared CoWork and AirNavFlow elevation remain here.
- `CoWork/` shared data used by several apps (airport info `AD.txt`, runways `RWY.txt`, army airfields `สนามบิน ทบ.txt`). Edit these here; AirNavFlow and FalCon2CP read them from https://spidersqdn.github.io/DataBase/CoWork/
- New project: add a folder and add its name to the `for d in ...` line in the workflow

Built by `.github/workflows/build-map-and-deploy.yml` on push, on the 2nd of each month, or Actions → Run workflow.
Settings → Pages → Source must be **GitHub Actions**.
Map size/area: edit `MAP_MAXZOOM`, `ELEV_MAXZOOM`, `MAP_BBOX` in the workflow.
