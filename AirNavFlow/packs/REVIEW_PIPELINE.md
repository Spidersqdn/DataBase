# Review candidates — MM / LA / KH / VN

This is a separate, read-only source review step. It does not create releases, Pages assets, a Garmin pack, or a complete AirNavFlow database.

- [OurAirports open data](https://ourairports.com/data/) is public domain and community-maintained. Include only scheduled large/medium airport seeds using explicit ICAO codes; treat all coordinates and names as unverified. The list is intentionally incomplete.
- [geoBoundaries gbOpen](https://www.geoboundaries.org/api) provides ADM1 source metadata and candidate polygons. Retain the license, reference year, source URLs and SHA-256 for review. Validate GeoJSON structure and country; do not imply topology, political-boundary or aviation certification.
- [Vietnam government 2025 reorganization](https://en.baochinhphu.vn/infographics-resolution-on-the-administrative-reorganization-scheme-for-2025-111250512163339276.htm): require review against 34 ADM1 units; the outdated geoBoundaries dataset is not promotable. The VN matrix job uses the licensed HDX COD-AB source, validates the current 34 provincial identities, and records two separately identified non-province features. It fails closed if HDX validation fails; it never returns the old boundary data.
- [Cambodia eAIP terms](https://aim.cats.com.kh/eaip/terms-of-usage.html) require CATS authorization before extraction, storage or redistribution. Do not acquire or republish restricted official data without authorization.

Run `Country pack source review (no deployment)` from Actions or open a PR changing the generator. Each matrix job writes only to the runner temp directory, then uploads a review artifact containing source hashes, airport candidates, candidate provinces, and reviewer warnings. The workflow has read-only repository permissions and no Pages or Release step.

The output is never a publishable pack. Current AIRAC/AIP, civil facility identification, coordinates, boundary validity, charts and licensing need separate source checks; all operational fields are omitted. The existing TH/MY files remain unchanged.
