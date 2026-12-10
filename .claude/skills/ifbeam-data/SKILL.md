---
name: ifbeam-data
description: Read Fermilab IFBeam beam-instrumentation data (ACNET devices such as E:TOR101, bundles such as NuMI_Muon, event snapshots on e,a9/e,1d) with the ifbeam command-line tools from this repo. Use when the user asks for a beam device value, a time series, a bundle or event snapshot, device names on an event, or data exported to CSV/JSON from IFBeam, and the ifbeam MCP tools are not loaded.
---

# Reading IFBeam data with the `ifbeam` CLI

The data API needs **no authentication**. Binaries are in `./venv/bin/`
(run `./bootstrap.sh --no-test` first if `venv/` is missing).

## Vocabulary
- **device**: ACNET name `E:TOR101`. Arrays end in `[]` (`E:HIBTGT[]`) and MUST be
  requested with the brackets; one element is `E:HIBTGT[2]` (sliced client side).
- **event**: when it was read. `e,a9` NuMI spill, `e,1d` BNB spill, `p,5000` every 5 s,
  `z,pdune` ProtoDUNE. A device is always read on a specific event (`-e` is required).
- **bundle**: named device set on one event (`NuMI_Muon`, `NuMI_Physics_A9`, `BNBShortTerm`).

## Times
Epoch seconds, ISO-8601, relative (`-30s -5m -2h -1d -1h30m now-10m`), `now`, `today`,
`yesterday`. **ISO without an offset is America/Chicago** (as the IFBeam web UI);
add `Z` or `+00:00` for UTC. Output is UTC unless `--tz America/Chicago` or `--tz local`.
Check an interpretation: `ifbeam diag --offline --parse-time "2026-12-10 08:00"`.

## Commands
```
ifbeam var E:TOR101 -e e,a9                          # latest value
ifbeam var E:TOR101 -e e,a9 -t "2026-12-09T12:00"    # nearest sample to a time
ifbeam var E:TOR101 E:TORTGT -e e,a9 --last 1h -f csv -o tor.csv
ifbeam var E:TOR101 -e e,a9 --t0 yesterday --t1 today --bin 600   # server-side 10-min means
ifbeam var E:TOR101 -e e,a9 --last 1d --stats --threshold 0.5     # count/mean/sum, beam-on fraction
ifbeam bundle NuMI_Muon                              # snapshot (2 min ago by default)
ifbeam bundle NuMI_Muon --last 10m --device 'E:MM*' -f jsonl
ifbeam event e,a9 --list --device 'E:HP*'            # find device names, units, array lengths
ifbeam event e,a9 --device 'E:TOR*' -t -1h           # event snapshot
ifbeam event e,1d --last-time                        # newest stored event and its age
```
Formats: `-f table|csv|json|jsonl`; `--max-rows N` thins evenly; `--elements N` for arrays in tables.
Exit status: 0 ok, 1 no data, 2 usage, 3 SSO, 4 server/connection.

## Size before you fetch
- A 1 Hz device is ~3600 rows/h (~120 kB csv); 24 h takes ~7 s. Use `--bin` for long spans.
- `NuMI_Physics_A9` is ~1 MB per 2 minutes; always filter bundles with `--device`
  and keep bundle intervals short, or write to a file with `-o`.

## Gotchas (see docs/API.md)
- Unknown device/event returns **no rows**, not an error: check the name with `event --list`.
- Snapshots within ~2 min of now are incomplete on the server; the CLI defaults to 2 min ago.
- `--cache` stores intervals older than 10 min in `~/.cache/fermi_ifbeam/cache.sqlite`.
