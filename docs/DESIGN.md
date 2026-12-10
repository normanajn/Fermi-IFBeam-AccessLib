# Design and decisions

## Method

1. **Exploration.** The legacy clients (`fnal-fife/ifbeam` C++ `BeamFolder`,
   `fnal-fife/libwda` C) were read for the URL forms and the semantics their
   users rely on. The web application was crawled through Fermilab SSO. The
   crawler used only GET requests, skipped logout/admin/vmon links, and
   fetched no state-changing route; the five admin/vmon form targets it hit
   answered 405. Every data route was then probed directly with each format
   and time form.
2. **Specification.** The observed behaviour was written down in
   [API.md](API.md) and the responses were stored in `tests/fixtures/`. The
   Python and C++ implementations were both written against that document.
3. **Implementation and verification.** Offline tests run against the
   fixtures, and live tests run against the server. The C++ and Python time
   parsers were cross-checked on 616,688 inputs.

## Architecture

```
                 +------------------- Python package fermi_ifbeam -------------------+
 ifbeam CLI ---->| cli.py --+                                                         |
 ifbeam-mcp ---->| mcp_server.py (IFBeamTools) --+                                   |
 notebooks ----->|                                v                                  |
                 | IFBeamClient (client.py) --- parsers.py <--(fast path)-- _native  |
                 |   host failover, chunking,   timeutil.py                  (C++)   |
                 |   cache.py (SQLAlchemy)      models.py, analysis.py               |
                 | IFBeamCatalog (catalog.py) -- html_parsers.py                     |
                 |   requests_fermi_sso.FermiSSOSession (Fermi-SSO-AccessLib)        |
                 | BeamFolder / BeamFolderScanner (beamfolder.py)                    |
                 +-------------------------------------------------------------------+
 C/C++ users --> libifbeam_access: Client (libcurl, injectable transport), parse,
                 timeutil, BeamFolder, C API (ifbeam_c.h); ifbeam-cpp tool
```

The client is synchronous and holds no threads. A long-running caller (the
MCP server, a monitor) owns its own loop; `iter_*` methods stream chunk by
chunk so large bundle intervals do not have to fit in memory.

## Decisions

| # | Decision | Reason |
|---|---|---|
| D1 | **Read only** in library, CLI and MCP | User decision. The app's write routes (bundle edits, collector restart, alert reset) are production controls; some act on GET, so automation must not even follow their links. |
| D2 | Python is the primary implementation; C++17 covers the public data API with a C API and a pybind11 module | User decision. SSO, CLI and MCP are Python. C/C++ users (DAQ, art modules) need the data path, not the catalogue. `_native` is an optional fast parser: 4 MB / 80k rows in 59 ms. |
| D3 | Every time is resolved client side and sent as epoch seconds with millisecond precision | The server reads naive ISO as US/Central and answers HTTP 500 to `Z`. Resolving locally also makes requests cacheable and the same in both languages. |
| D4 | Naive input times default to America/Chicago (`naive_tz`) in Python and C++ | This matches the server and the web UI, where users copy times from. C++ implements the US DST rules (1967+) because it has no tz database; checked against Python `zoneinfo`. |
| D5 | Single-time variable queries use `f=xml`; intervals use `f=csv`; binned use `f=json` | Single-time CSV is HTTP 500. CSV is the most compact form for intervals and carries arrays. `bin` only works with JSON. |
| D6 | Binned JSON times are taken from the `time` field | Binned `clock` is whole seconds, and its `Date()` field is UTC while the un-binned one is local. |
| D7 | Arrays are requested with `[]` and elements are sliced client side | The server returns no rows for `E:X` or `E:X[2]` when the device is `E:X[]`. |
| D8 | Intervals are chunked (1 h for devices, 5 min for bundles) and rows are de-duplicated on `(name, clock)` | 24 h of a 1 Hz device takes ~7 s and NuMI_Physics_A9 is ~1 MB per 2 min. Chunk edges can repeat a row. |
| D9 | Snapshots default to now − 120 s | Bundle snapshots within ~1 min of now are empty, and event snapshots are partial, while the event is still being written. |
| D10 | Separate `urls` (data) and `status_urls` (memdb, bmon). A 502 fails over at once and is remembered per (host, route) | The `ifb-data` alias proxies only `/ifbeam/data`; `/memdb` gives 502 after a 30 s gateway timeout. |
| D11 | Retries only on connection errors, 503 and 504; a 500 is raised at once | The server's 500s are deterministic answers to unsupported parameter combinations. |
| D12 | Unknown device, event or empty interval returns an empty result, not an error | This matches the server (header-only 200). The CLI exits 1 and MCP returns `found: false` with a hint. |
| D13 | The cache stores raw response bodies keyed on resolved parameters, only for intervals that ended ≥ 10 min ago; SQLAlchemy with SQLite by default and Postgres by URL | Format independent and simple. It never hides data that is still arriving. Matches the SQLite-with-Postgres-hook convention. |
| D14 | The catalogue parses HTML with stdlib `html.parser` around structural markers (`edit_bundle?b=`, `del_var:`, `<select name=e>`) | No BeautifulSoup dependency, and it tolerates layout changes. |
| D15 | SSO goes through `FermiSSOSession`, with a cookie jar by default | It is the only method that works with MFA accounts. Kerberos, YubiKey and password are passed through. Credential files are never read by this code. |
| D16 | BeamFolder matches each variable to its own nearest sample within `epsilon` | The legacy code chose one global time slot. Devices of one spill carry clocks ~1 ms apart, so per-variable matching is more robust. Window rounding (60/900/3600 s) and the legacy method names are kept. |
| D17 | MCP results are capped (2000 rows, even thinning with a `note`), `output_file` holds the full data, and bundle spans over 6 h require `output_file` | This keeps model context bounded and makes truncation explicit. |
| D18 | MCP and skills are registered at project scope (`.mcp.json`, `.claude/skills`) | User decision. The user configuration is not touched. |
| D19 | The MCP server supports mcp 2.x `MCPServer` and 1.x `FastMCP` | The installed SDK is 2.3 (FastMCP renamed). Python 3.9 hosts can still use the library and CLI. |
| D20 | No Boost and no OpenMP in the C++ library | The library is I/O-bound with one request in flight; there is nothing to parallelise. The CLI's few options don't justify a Boost dependency on Windows (see CPP.md). |
| D21 | Default host `ifb-data.fnal.gov:8104`, then `dbdata3vm:9443`, then `dbweb-a:8443` | This is the alias the legacy clients use; the other two are the hosts the app itself references. |

## Spill matching decisions

| # | Decision | Reason |
|---|---|---|
| D22 | Per-type offset then a tolerance window, never nearest-neighbour | BNB offset (-35.41 ms) exceeds half the 66.7 ms pulse spacing; nearest-neighbour picked the wrong pulse 75 % of the time. |
| D23 | Offsets in config/spillmatch.yaml, re-fitted every run by train-start alignment, warn beyond 1 ms | User decision; the 35.41 ms origin is unknown, so it is an empirical calibration to be watched. |
| D24 | Restore shifted dumps with darpa_spillserver.shift itself (installed --no-deps) | Same algorithm as the producer (HMAC-SHA256 + AS241 with exact-decimal fallback); no second implementation to drift. Exact on 30,812 rows. |
| D25 | Token only from file/env, fingerprint must match, never in YAML or MCP arguments | Follows darpa-spill-shift; a wrong token would otherwise silently shift times. |
| D26 | One-to-one pairing per source; unmatched, conflict and IFBeam-unpaired reported | Makes capture gaps (TDU 96.7 % of BNB pulses) visible instead of silently mis-pairing. |
| D27 | Lookups fetch each device/bundle once over the span and join on the matched clock within 25 ms | One request per device instead of per spill; 25 ms is below half the BNB spacing. |
| D28 | test-data/ and *.token git-ignored; unit tests use synthetic timing and a generated token | Unshifted spill times and tokens are sensitive. |

## Configuration hierarchy

Command line > environment (`IFBEAM_*`, plus the `FERMI_SSO_*`/`FERMI_USER`
aliases) > `.env` > YAML (`--config`/`$IFBEAM_CONFIG`, else
`./config/ifbeam.yaml` over `~/.config/fermi_ifbeam/ifbeam.yaml`) >
defaults. `Settings.sources` records each value's origin; `ifbeam diag`
prints it.

## Not implemented

* Write/admin routes (D1).
* The `bmon` plot feeds (`getBeamProfileJSON`, ...). Only `get_spill_time`
  is exposed, because the feeds are rendering payloads for the web charts.
* `Browser/show_variable_action` and `f=html` output, which duplicate the
  data routes in HTML.
