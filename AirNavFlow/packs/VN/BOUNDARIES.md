# Vietnam ADM1 boundary review

The original geoBoundaries candidate contains 64 units from 2008 and must not be promoted. Vietnam's post-July 2025 structure has 34 provincial-level units. Candidate source: [HDX COD-AB, GSO / OCHA](https://data.humdata.org/dataset/3cb544a9-9d04-4f54-94e2-93230efd8ceb).

The separate Vietnam 2025 review workflow checks the live dataset licence, fetches the GeoJSON ZIP only for an explicitly supported open licence, validates the 34 unique units and polygon rings, and saves provenance and draft geometry as a short-lived Actions artifact. Artifacts on this public repository are not confidential. A failed licence, schema or count check blocks the candidate; do not use the stale geoBoundaries file as a replacement.

HDX actually includes 36 features: 34 provincial units and two separately identified island groups (XPI and XSI). The latter are recorded in the review report but omitted from the *provincial* count; this classification is not a statement of sovereignty. The names and codes of all 34 units are checked explicitly against the source and the [Vietnam Government Portal's 2025 list](https://en.baochinhphu.vn/infographics-resolution-on-the-administrative-reorganization-scheme-for-2025-111250512163339276.htm).

No changes to Pages, Release, operational aviation data or the production pack. Independently review topology, names, attribution/licence terms and currentness before promotion.
