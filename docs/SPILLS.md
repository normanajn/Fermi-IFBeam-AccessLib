# Matching DARPA-SpillServer spill timestamps to IFBeam

The NOvA timing units (TDUs) at the Near Detector timestamp accelerator events
with GPS-disciplined clocks (64 MHz "NOvA time"); the DARPA-SpillServer archives
them and exports them with `darpa-spill-dump` (CSV or JSON). IFBeam stores the
same accelerator events with ACNET clocks in milliseconds. `fermi_ifbeam.spills`
pairs each TDU record with its IFBeam event and joins IFBeam data to it.

## Measurements (2026-12-10, test-data/)

Dumps: `nd-all-2026-12-10T01-0600` (07:00–08:00 UTC, 30,812 records),
`nd-numi-…T01` (NuMI only), `nd-booster-…T03` (09:00–10:00 UTC, BNB only),
plus the dts1-shifted copies of `nd-all` and their token.

What the dumps contain (`signal` is empty: the TDU stores a decoded type only,
so `$A9`/`$AD` and `$1D`/`$1F` are indistinguishable):

| `spill_type_name` | Source(s) | Per hour | What it is |
|---|---|---:|---|
| `NUMI` | ppc-01 | 3,357 | NuMI spill, 1.072 s mean spacing |
| `BNB_TCLK` | ppc-01 | ~13,060 | BNB pulses: 4-pulse trains at 15 Hz (66.7 ms), 13-cycle gaps |
| `ACCEL_ONE_HZ_TCLK` | ppc-01 | 3,600 | `$8F` 1 Hz clock event |
| `BNB` | ppc-01/02/03 | 3,600 each | on the whole second: a timing pulse, not beam; not matched |

Offsets, IFBeam clock − TDU time, after pairing:

| TDU type | IFBeam event | Offset | Residual σ | Matched | Notes |
|---|---|---:|---:|---|---|
| `NUMI` | `e,a9` | +0.001 ms | 0.29 ms | 3,357/3,357 | σ = 1/√12 ms: IFBeam's millisecond rounding is the whole residual |
| `BNB_TCLK` | `e,1d` | **−35.41 ms** | 0.32 ms (core) | 13,055/13,055 and 13,066/13,066 | 32 outliers between −36.7 and −50.3 ms; origin of the 35.41 ms not known |
| `ACCEL_ONE_HZ_TCLK` | `e,8f` | −0.022 ms | 0.0001 ms | 3,600/3,600 | the TDU stamps `$8F` 22 µs after the second |

The clocks themselves agree (NuMI and `$8F` within IFBeam's 1 ms resolution);
the BNB offset belongs to how the TDU records that event. It is stored as an
empirical calibration and re-checked on every run.

IFBeam holds 433–445 BNB pulses per hour with no TDU record (the TDU captured
96.7 %); NuMI and `$8F` had none missing.

### Why nearest-time matching fails for BNB

BNB pulses are 66.7 ms apart and the offset is −35.41 ms, more than half the
spacing. The IFBeam event nearest a TDU time is then usually the *next* pulse
(+31.3 ms): 75 % of nearest-neighbour pairings were wrong by one Booster cycle.
Every IFBeam event near a TDU pulse sits at −35.4 ms + k·66.7 ms. Aligning
whole pulse trains removes the ambiguity: in 97 % of trains the IFBeam train
starts 35.4 ms before the TDU train, and the remaining 3 % are TDU trains whose
first pulse was not captured.

## Method

1. **Read** the dump (CSV comment header or JSON `meta`). A dts1-shifted dump is
   restored with its token using the SpillServer's own
   `darpa_spillserver.shift` (`Token`, `OffsetFunction`): the token's fingerprint
   and parameters must equal the file's marker. Restoration reproduced the
   unshifted `nova_time` of all 30,812 records exactly. Without the token the
   dump is refused, or used with `--allow-shifted`, which adds the cut (150 µs
   for the standard token) to every tolerance. On the test data that changed
   no pairing.
2. **Rules** (`config/spillmatch.yaml`): spill type → IFBeam event, offset,
   tolerance, reference device (read on every occurrence, used to list the
   event's clocks), join tolerance, default devices.
3. **Fit**: pulse trains are split at gaps > 0.2 s; each TDU train start is
   paired with the nearest IFBeam train start within 0.5 s; the mode of the
   differences (0.5 ms bins, merged ±1 ms) is refined by the median around it.
   A drift beyond `drift_warn_ms` (1 ms) from the configured offset is a
   warning; `--use-fitted` uses the fitted value.
4. **Match**: for each TDU record, the nearest IFBeam clock to `t + offset`
   within the tolerance; at most one TDU record per IFBeam event and source
   (the closer wins, the other is `conflict`). Statuses: `matched`,
   `unmatched`, `conflict`. IFBeam events inside the span without a TDU record
   are counted as `ifbeam_unpaired` (TDU capture gaps).
5. **Look up**: named devices (`--device`, `--defaults`), a bundle
   (`--bundle`) or full event snapshots (`--snapshot`, at most
   `max_snapshots`). Device and bundle data are fetched once over the window and
   joined on the matched clock within `join_tolerance_ms` (25 ms, below half the
   BNB spacing). Verified: every joined `E:TOR860` came from exactly the matched
   clock, and `E:TOR101` equals an independent single-time query.

## Use

```sh
ifbeam spills info      DUMP [--token-file F | --allow-shifted]
ifbeam spills calibrate DUMP [--token-file F]
ifbeam spills match     DUMP [--token-file F] [--defaults] [--device E:TRTGTD ...]
                             [--bundle NuMI_Muon] [--snapshot] [--types NUMI,BNB_TCLK]
                             [-f csv|json|jsonl|table] [-o out.csv] [--report summary.json]
```

```sh
ifbeam spills match test-data/nd-all-2026-12-10T01-0600.shifted.json \
    --token-file test-data/dts1-2026-12.token --defaults -o matched.csv --report matched.json
```

```python
from fermi_ifbeam.spills import SpillMatcher, read_spill_dump
dump = read_spill_dump("nd-all.shifted.json", token_file="dts1-2026-12.token")
res = SpillMatcher().match(dump, devices=["E:TRTGTD"], default_devices=True)
print(res.summary["BNB_TCLK"]["matched"], res.warnings)
df = res.to_dataframe("America/Chicago")
```

Output columns: `source, event_number, spill_type_name, tdu_time, tdu_nova_time,
tdu_blurred, ifbeam_event, ifbeam_clock_ms, ifbeam_time, offset_ms,
residual_ms, candidates, status`, then one column per joined device (arrays
as JSON lists in CSV).

MCP: `ifbeam_spill_dump_info`, `ifbeam_calibrate_spills`, `ifbeam_match_spills`
(token as a file path only).

## Tokens

Precedence as in `darpa-spill-shift`: `--token-file` >
`$DARPA_SPILL_SHIFT_TOKEN` > `$DARPA_SPILL_SHIFT_TOKEN_FILE`. Never in YAML,
never logged; token files should be mode 600 (a warning is printed otherwise).
One token per calendar month (`dts1-YYYY-MM.token`).

## Install

Restoring shifted dumps needs `darpa_spillserver.shift` and its dependency
`nova-time-decoder`. Only the shift module is used, so the SpillServer is
installed without its web-server dependencies; `bootstrap.sh` does this from
sibling checkouts when present:

```sh
venv/bin/pip install -e ../nova-time-decoder
venv/bin/pip install --no-deps -e ../../novadaq/DARPA-SpillServer
```

Unshifted dumps, and shifted dumps with `--allow-shifted`, need neither.

## Tests

`tests/test_spills.py`: synthetic NuMI/BNB timing (offset matching vs nearest
neighbour, train fit with missing first pulses, capture gaps, conflicts),
dump parsing, a dts1 round trip with a generated token, the matcher with a
fake IFBeam, and, when `test-data/` is present, exact restoration of the real
shifted dumps and 100 % matching of all three real dumps (`IFBEAM_LIVE=1`).
`test-data/` and `*.token` are git-ignored.
