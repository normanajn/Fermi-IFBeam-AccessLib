# Example workbooks

Jupyter notebooks for `fermi_ifbeam`, saved with their outputs (executed 2026-12-10).
Fixed historical windows on **2026-12-09 (America/Chicago)** are used wherever
reproducibility matters; notebook 04 and parts of 01 show live state on purpose.

| Notebook | Content |
|---|---|
| `01_quickstart.ipynb` | Latest `E:TOR101`, one hour of spills, a server-binned day, time-string handling, array element `E:HIBTGT[2]` |
| `02_bundles_and_events.ipynb` | Device lists of `e,a9`, event snapshot, `NuMI_Muon` bundle snapshot and 10-min series, `to_wide`, spill alignment and correlations, target-toroid dropouts |
| `03_numi_pot_accounting.ipynb` | Protons on target for a day from `E:TOR101`, live-time from spill gaps, hourly POT, why bin means × nominal cycles over-count, cross-check with `E:TORTGT` |
| `04_collector_health.ipynb` | `health()`, heartbeats, processes, output files, DB replication, data loss, data-logger cross-check, out-of-time data |
| `05_legacy_beamfolder_migration.ipynb` | Legacy C++ `BeamFolder` next to the Python port (`GetNamedData` with `@` and `[n]`, `GetNamedVector`, `BeamFolderScanner`) and the C++ `_native` client |
| `06_catalog_sso.ipynb` | `IFBeamCatalog` over Fermilab SSO: bundles by group, a bundle definition and history, events, then data for a catalogued bundle |
| `07_cache_and_performance.ipynb` | SQLite response cache cold/warm, chunk-size effect, Python vs C++ CSV parser speed |

## Prerequisites

```sh
./bootstrap.sh            # venv with pandas, matplotlib, SQLAlchemy, jupyter tools
./bootstrap.sh --cpp      # optional: C++ module used in 05 and 07
```

The data API needs the Fermilab network or VPN but no login. Notebook 06 needs a
Fermilab SSO cookie jar (`~/.fermi_sso.cookies`); without one its SSO cells
report that SSO is unavailable and fall back to the static event table.

## Re-executing

```sh
cd examples/notebooks
../../venv/bin/jupyter nbconvert --to notebook --execute --inplace \
    --ExecutePreprocessor.timeout=600 0*.ipynb
```

Or open them interactively with `../../venv/bin/jupyter lab` (install `jupyterlab` first).
Account names are not printed in the saved outputs.

## Scripts

`../python/pot_summary.py` and `../python/watch_beam.py` are plain command-line
equivalents of parts of notebooks 03 and 04; run them with `--help`.
