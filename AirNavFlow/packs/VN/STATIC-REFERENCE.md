# ANF-Vietnam — Static Reference Pack

AIRAC AIP AMDT 05/26; effective **24 December 2026**. Owner approved redistribution and the limited static-reference scope on 23 December 2026. This is independent of operational app and Garmin sync. **NOT FOR NAVIGATION.** Publication before the effective date does not make the edition current.

## Files and use

- `VN-supplement-corrected-candidates.zip`: corrected static database (22 airports, 54 runway ends, 206 AD rows), Garmin-format reference candidate (22 airports, 73 P/R/D areas), and replacement enroute PMTiles (z5–11). All retain review-only flags; do not install as an active operational dataset.
- `VN-base-source-*.zip` and `VN-chart-catalogue.zip`: original base AIP chart groups and catalogue (1,243 PDF references across 23 groups). **Source archive, not a consolidated current chart library.** Base pages can be superseded, suspended or withdrawn by applicable supplements.
- `VN-SUP-chart-page-candidates.zip`: separate SUP page/reference archive and supersession/withdrawal metadata; consult official sources before interpreting chart applicability. Some pages are retained in their unmodified source PDF rather than split.
- `VN-ATS-PRD-charts-review.zip`: 12 target-edition graphic references and two explicitly historical fallback holding-chart pages (original current URLs returned 404). Historical pages are not verified current.
- `static-release-artifacts.json`: pinned workflow runs, SHA256 hashes and archive sizes. `source.json`: source provenance, OSM and terrain PMTiles links.

## Explicit exclusions and limitations

- NOTAM ingestion/reconciliation is excluded at owner direction. This pack cannot determine current operational status.
- VVR19, full FIR/TMA geometry, incomplete compound CTR and ACC allocations are not supplied as active airspace. External approximations and chart-traced polygons are excluded from the release assets. Missing airspace does not indicate unrestricted airspace.
- Long Thanh (VVLT) is excluded: SUP 61/26 and 62/26 were listed recently invalid by the official register at review time.
- No operational publication, chart-selection integration, mobile or watch sync testing, or automatic activation. The existing maps-only configuration is unchanged. Use the official live AIP/SUP/NOTAM and approved aeronautical sources for any flight.
- Owner confirmed redistribution rights; no independent permission record was supplied to the project.

Official target: https://aim.vatm.vn/images/stories/vnaic.vn/SanPhamDichVu/AIPVietNam/AIP/2026-12-24-AIRAC/html/index-en-GB.html

Official SUP register: https://aim.vatm.vn/index.php?option=com_content&view=category&id=71%3Aaip-sup&layout=blog&Itemid=156&lang=en
