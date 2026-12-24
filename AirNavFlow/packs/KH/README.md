# ANF-Cambodia (`KH`) Pack

Planning/reference pack for AirNavFlow (web PWA + Garmin watch), built from owner-provided CATS eAIP Kingdom of Cambodia (`VD-aip-en-GB.pdf`, `VD-amdt-en-GB.pdf` — **AIP AMDT 01/26**, effective **2026-10-29**) and Cambodia ICAO Enroute Chart (`Enroute.pdf` — **AIRAC AMDT 09/25**, effective **2025-09-04**).

> **Planning only — Not for navigation.** Official AIP and current NOTAM prevail.

## Contents

- **Airports (`8` official CATS AD 2 aerodromes):**
  - `VDTI` (`KTI`) — Techo International Airport (RWY 05/23, 4000×60 m, DVOR/DME `TIA`, ILS 05/23)
  - `VDPP` (`PNH`) — Phnom Penh International Airport (RWY 05/23, 3000×45 m, DVOR/DME `PNH`, ILS 23)
  - `VDSA` (`SAI`) — Siem Reap Angkor International Airport (RWY 05/23, 3600×45 m, DVOR/DME `REP`, ILS 05/23)
  - `VDSV` (`KOS`) — Sihanouk International Airport (RWY 03/21, 3300×45 m, DVOR/DME `KOS`, ILS 21)
  - `VDDS` (`DSY`) — Dara Sakor Airport (RWY 03/21, 3200×45 m, DVOR/DME `DSK`, ILS 21)
  - `VDBG` (`BBM`) — Battambang Airport (RWY 07/25, 1600×34 m, VFR)
  - `VDKK` (`KKZ`) — Koh Kong Airport (RWY 12/30, 1300×30 m, Laterite, VFR)
  - `VDST` (`TNX`) — Stung Treng Airport (RWY 02/20, 1300×29 m, VFR)
- **Airspace (`3/3` ENR 5.1 areas; ENR 5.2 NIL):**
  - `VDP1` Phnom Penh (Prohibited, 2.5 NM circle, UNL / GND, Royal Palace)
  - `VDP2` Siem Reap (Prohibited, 2.5 NM circle, UNL / GND, Angkor Wat)
  - `VDR3` Kandal (Restricted, 2.5 NM circle, 10000 FT / GND, Head of State Residence)
- **Provinces:** 25 ADM1 units from geoBoundaries `gbOpen` KHM ADM1 (ODbL 1.0, OpenStreetMap).
- **Maps & Charts (hosted outside Git):**
  - OSM & Terrain: `MapData/KH.pmtiles` & `TerrainData/KH-terrain.pmtiles`
  - Enroute: `enroute.pmtiles` (z5–10, LCC vector-georeferenced) via release `anf-cambodia-maps`
  - Aerodrome Charts: `VDTI`, `VDSA`, `VDSV`, `VDDS`, `VDKK` (121 pages) via release `anf-cambodia-charts`
  - Garmin watch: `garmin.json` (built via `tools/build_garmin_pack.py`)
