---
name: ifbeam-mcp
description: Use the ifbeam MCP tools (ifbeam_get_variable, ifbeam_get_series, ifbeam_series_stats, ifbeam_get_bundle, ifbeam_get_bundle_series, ifbeam_event_snapshot, ifbeam_list_event_devices, ifbeam_collector_status, ifbeam_data_quality, ifbeam_list_bundles, ...) to answer questions about Fermilab beam data. Use whenever those tools are available and the user asks about NuMI/BNB beam intensity, protons on target, a beam device, a bundle, or IFBeam collection health.
---

# Working with the ifbeam MCP server

The server is configured in `.mcp.json` (stdio, `venv/bin/ifbeam-mcp`). All tools are read only.

## Workflow
1. Unsure of a device name? `ifbeam_list_event_devices(event, pattern="E:TOR*")`.
   Unsure of a bundle? `ifbeam_list_bundles(group="NuMI")` (SSO) then
   `ifbeam_get_bundle_definition(name)`.
2. Unsure how a time is read? `ifbeam_parse_time("2026-12-09 08:00")` - naive = America/Chicago.
3. Size the request: 1 Hz devices give 3600 rows/h; NuMI_Physics_A9 is ~1 MB / 2 min.
   - Numbers only (mean, sum, beam-on fraction, POT): `ifbeam_series_stats` (no rows returned).
   - A trend over hours/days: `ifbeam_get_series(..., bin_seconds=600)`.
   - Full resolution for analysis: pass `output_file="/path/x.csv"` and use the file.
4. Results are capped at 2000 rows (`max_points`/`max_rows`) and thinned evenly; the `note`
   field says when that happened. Never present thinned rows as complete data.
5. Health questions: `ifbeam_collector_status()` then `detail="heartbeats"`/`"replication"`;
   quality: `ifbeam_data_quality()`.

## Answering
State the device, event, interval (with time zone) and units (E12 = 10^12 protons) you used.
`found: false` / `total_rows: 0` means the name, event or interval is wrong or there was no
beam - check with `ifbeam_last_event_time(event)`.
