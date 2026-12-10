---
name: ifbeam-spills
description: Match NOvA DARPA-SpillServer (TDU, GPS-disciplined) spill timestamps to IFBeam events and look up beam data for each spill - read darpa-spill-dump CSV/JSON files (including dts1-shifted ones with their token), calibrate the NuMI/BNB/1 Hz time offsets, and join toroids, devices, bundles or snapshots to every spill. Use when the user has a darpa-spill-dump file, asks to correlate TDU/GPS spill times with IFBeam, wants beam intensity per recorded spill, or asks about the BNB 35 ms offset.
---

# Matching TDU spill timestamps to IFBeam

Tool: `ifbeam spills {info|calibrate|match} DUMP` (also `ifbeam-spills`), MCP
`ifbeam_spill_dump_info`, `ifbeam_calibrate_spills`, `ifbeam_match_spills`,
Python `fermi_ifbeam.spills`. Details and measurements: docs/SPILLS.md.

## Facts that decide the method
- `NUMI` -> `e,a9`: 0 ms offset, residual sigma 0.29 ms (IFBeam ms rounding).
- `BNB_TCLK` -> `e,1d`: **-35.41 ms** (TDU later). BNB pulses are 66.7 ms apart in
  trains of 4, so the *nearest* IFBeam event is usually the wrong pulse. Never
  match BNB by nearest time; the tool applies the offset, then a +-20 ms window.
- `ACCEL_ONE_HZ_TCLK` -> `e,8f`: 0 ms. `BNB` (1 Hz on ppc-01/02/03) is a timing
  pulse, not beam, and has no rule.
- `signal` is empty in dumps ($A9/$AD and $1D/$1F are indistinguishable).
- IFBeam has ~3 % more BNB pulses than the TDU captured: `ifbeam_unpaired`.

## Workflow
1. `ifbeam spills info DUMP` - span, counts per type/source, shift state.
2. Shifted dump (`shift_state: shifted`): needs its month token,
   `--token-file dts1-YYYY-MM.token` (or `$DARPA_SPILL_SHIFT_TOKEN_FILE`). Never
   print, read aloud or paste the token; pass only the path. Without it,
   `--allow-shifted` works for matching (blur <= 150 us << tolerances) but times
   stay blurred.
3. `ifbeam spills calibrate DUMP` - fitted vs configured offsets; exit 1 on drift
   > 1 ms. If it drifts, report it; use `--use-fitted` only if the user agrees.
4. `ifbeam spills match DUMP --defaults [--device ...|--bundle B|--snapshot]
   -o out.csv --report summary.json`. Report matched/unmatched/conflict counts,
   offset and residual stats from the summary.

## Gotchas
- Restoring shifted dumps needs `darpa_spillserver.shift` + `nova-time-decoder`
  (bootstrap installs them with `--no-deps`).
- Dumps with unshifted times may be sensitive; do not commit test-data/ or tokens.
- `--snapshot` is capped at 200 spills (`max_snapshots`).
