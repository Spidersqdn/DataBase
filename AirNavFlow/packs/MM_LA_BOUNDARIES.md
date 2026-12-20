# MM / LA boundary source review

Use HDX COD-AB with live licence metadata. Myanmar: [MIMU/OCHA source](https://data.humdata.org/dataset/3ac9b527-dff2-4b9f-a16e-476aa821896a), source boundaries 2024; the 18-source-unit schema separates Bago east/west and Shan north/east/south. Combine only recognized subdivision identities to form the 15 first-level units; retain source identifiers and reject unexpected groupings. Repair invalid source polygon topology using GEOS make_valid only when polygonal output is valid and relative area change stays within 0.01%; record reason and relative area change for human review. Reference: [Myanmar 2024 census report](https://www.dop.gov.mm/sites/dop.gov.mm/files/publication_docs/2024mphc_unionreport_en_26nov.pdf).

Laos: [OCHA COD-AB](https://data.humdata.org/dataset/9eb6aff1-9e3f-43d3-99a6-f415fe4b4dff), source boundaries 2019, reviewed in 2025; require 18 distinct provinces/prefecture. No fallback to older source if validation fails.

All outputs remain draft review-only. No AIP, charts, enroute, or operational aviation fields are produced. No repository binary assets or Pages changes.

The review artifacts also include `geographic-review-checklist.json`: each scheduled public airport candidate is matched to the provincial polygon(s) covering its point. Ambiguous and outside results are explicitly reported rather than assigned by proximity. This is a human-review checklist, not an importable AirNavFlow database; all official aviation fields and source approval remain pending.
