# FalCon2CP

The JOG 1:250,000 and TPC 1:500,000 maps are published from the FalCon2CP repository's own `falcon2cp-maps` Release:

- https://spidersqdn.github.io/FalCon2CP/maps/map250k.pmtiles
- https://spidersqdn.github.io/FalCon2CP/maps/map500k.pmtiles

The DataBase deployment stops copying these two large files only after verifying the new live config and HTTP 206 endpoints. The original DataBase Release is preserved as a rollback backup; deleting it is a separate decision. Shared data in `CoWork/` and `AirNavFlow/elevation.pmtiles` are unchanged.
