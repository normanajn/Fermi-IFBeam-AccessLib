# Fermi-IFBeam-AccessLib

## Project Overview
Read-only access layer for the Fermilab IFBeam data server (beam-instrumentation
readings per accelerator event): a Python package `fermi_ifbeam` (client, SSO bundle
catalogue via Fermi-SSO-AccessLib, legacy BeamFolder port, pandas helpers, SQLAlchemy
cache), command-line tools (`ifbeam*`), a read-only MCP server (`ifbeam-mcp`), and a
C++17/C library `ifbeam_access` with a pybind11 fast parser. The server's API is
documented from live observation in docs/API.md; that document is the spec for both
implementations.

## Setup and Running
```
./bootstrap.sh [--cpp]                 # venv/, deps, ../Fermi-SSO-AccessLib, tests
./venv/bin/ifbeam var E:TOR101 -e e,a9 --last 1h --stats
./venv/bin/ifbeam-mcp                  # stdio MCP (registered in .mcp.json)
./start-ifbeam-mcp.sh / ./stop-ifbeam-mcp.sh   # MCP over HTTP, run/ holds pid + log
scripts/build-cpp.sh [--live]          # C++ build + ctest in build/
```

## Architecture
- `src/fermi_ifbeam/client.py` IFBeamClient: host failover (`urls` for /data,
  `status_urls` for /memdb,/bmon — the ifb-data alias 502s on those), chunked intervals,
  de-dup, snapshot lag, optional cache (`cache.py`). Synchronous; no threads.
- `parsers.py` (CSV x4 schemas, XML, JSON), `html_parsers.py` (SSO pages), `timeutil.py`
  (all times resolved locally to epoch; naive ISO = America/Chicago).
- `catalog.py` IFBeamCatalog over `requests_fermi_sso.FermiSSOSession` (cookie jar default).
- `beamfolder.py` legacy BeamFolder/BeamFolderScanner semantics + CamelCase aliases.
- `spills.py` DARPA-SpillServer dump reader (dts1 restore via darpa_spillserver.shift),
  offset fit (train-start alignment), one-to-one matcher, data joins; rules in
  config/spillmatch.yaml (NUMI 0 ms, BNB_TCLK -35.41 ms, $8F 0 ms). docs/SPILLS.md.
- `cli.py` all CLI entry points; `mcp_server.py` IFBeamTools (SDK-independent) + server.
- `src/cpp`, `src/include/ifbeam`: C++ Client (libcurl, injectable transport), parsers,
  timeutil (US Central DST rules), BeamFolder, C API, `python/native_module.cpp` → `_native`.
- Strictly read only: never add calls to update_bundle, restart_collector, reset_alert,
  vmon/*, AdminGUI/* — several act on GET; crawlers must not follow those links.

## Configuration Schema
See config/ifbeam.yaml (commented). Priority: CLI > env (IFBEAM_*, FERMI_SSO_* aliases)
> .env (./.env, ~/.fermi_ifbeam.env) > YAML (--config/$IFBEAM_CONFIG, ./config,
~/.config/fermi_ifbeam) > defaults. `ifbeam diag` shows values and sources.
```yaml
server: {urls: [...], status_urls: [...], timeout: 120, retries: 2}
query: {variable_chunk_seconds: 3600, bundle_chunk_seconds: 300, snapshot_lag_seconds: 120}
time: {output_tz: UTC, naive_tz: America/Chicago}
cache: {enabled: false, url: "sqlite:///~/.cache/fermi_ifbeam/cache.sqlite", min_age_seconds: 600}
sso: {app_url: ..., auth: cookie, cookie_file: ~/.fermi_sso.cookies}
mcp: {max_rows: 2000}
```

## Testing
- `venv/bin/pytest -q` offline (fixtures in tests/fixtures recorded 2026-12-10).
- `IFBEAM_LIVE=1 [IFBEAM_SSO=1] venv/bin/pytest -m live` against the server.
- `(cd build && ctest)`; `IFBEAM_LIVE=1 ctest -L live`.
- New server behaviour: record a fixture, add it to docs/API.md, test both languages.
- Never read or print ~/.fermi_sso.cookies, ~/.fermi_sso.env or dts1 *.token files.
- test-data/ (DARPA dumps, unshifted times) and *.token are git-ignored; keep it so.
