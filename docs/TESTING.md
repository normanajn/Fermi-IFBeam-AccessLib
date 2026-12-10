# Testing

## Suites

| Suite | Command | Needs | Count | Last result (2026-12-10, macOS 26 arm64) |
|---|---|---|---|---|
| Python offline | `venv/bin/pytest -q` | nothing (fixtures) | 96 | 96 passed (3.12); 87 passed + 10 skipped (3.9) |
| Python live | `IFBEAM_LIVE=1 venv/bin/pytest -q -m live` | FNAL network/VPN | 7 | 7 passed |
| Python SSO | `IFBEAM_LIVE=1 IFBEAM_SSO=1 venv/bin/pytest -q -m live` | + valid cookie jar | 1 | passed |
| C++ offline (CppUnit) | `(cd build && ctest -R offline)` | nothing | 42 | OK (42) |
| C++ live | `(cd build && IFBEAM_LIVE=1 ctest -L live)` | network | 1 (multi-check) | passed |
| MCP stdio end-to-end | SDK `stdio_client` → `ifbeam-mcp` | network | 4 tool calls | passed |
| MCP HTTP | `start-ifbeam-mcp.sh` + `initialize` POST + `stop-ifbeam-mcp.sh` | | 1 | HTTP 200, clean stop |
| Notebooks | `jupyter nbconvert --execute` on `examples/notebooks/*.ipynb` | network (06: SSO) | 7 | see examples/notebooks/README.md |
| Time-parser parity | `_native.parse_time` vs `timeutil.parse_time` | built `_native` | 616,688 inputs | 0 differences |

### Python offline coverage by module

| Test file | Tests | Covers |
|---|---|---|
| test_timeutil.py | 26 | epoch/ms, ISO with/without offset, `Z`, >6 fractional digits, relative, DST edges, today/yesterday, errors |
| test_client.py | 16 | route/format selection, epoch params, vector slicing, chunking + dedupe, binning, snapshot lag, device globs, failover, 502 route memory, status URLs, 503 retries, error mapping, status/quality helpers, cache round trip |
| test_parsers.py | 13 | the four CSV schemas, XML, JSON (binned/unbinned, arrays), cross-format agreement, NaN/hex, errors |
| test_cli.py | 9 | every entry point parses; json/csv/jsonl/table output; tz; stats; exit codes 0/1/2/4; relative time values |
| test_native.py | 8 | `_native` CSV/XML/time parity with Python (skipped if not built) |
| test_mcp.py | 7 | thinning note, output_file csv/jsonl, 6 h guard, per-device stats, SSO fallback, 17 tools registered read only |
| test_config.py | 5 | precedence CLI > env > .env > YAML > default, aliases, list parsing, repo config |
| test_beamfolder.py | 5 | window rounding, `@`/`[n]`, epsilon, vectors, scanner visits each row once |
| test_html_parsers.py | 4 | bundle table, bundle definition (non-collectable and collectable with hosts), history, events, login detection |
| test_analysis.py | 3 | summarize/threshold, downsample, DataFrame/wide pivot |

## Compatibility matrix

Legend: ✅ tested here, 🟡 supported by design / CI-ready but not yet run, ❌ not supported.

| Component | macOS 26 arm64 | Linux EL9 x86_64 | Linux Ubuntu 24.04 | Windows 11 x64 |
|---|---|---|---|---|
| Python 3.9 core + CLI | ✅ 3.9.6 | ✅ 3.9.25 (arm64) | — (ships 3.12) | 🟡 |
| Python 3.12 core + CLI | ✅ | — (ships 3.9) | ✅ 3.12.3 (arm64) | 🟡 |
| MCP server (Python ≥ 3.10, mcp 2.3) | ✅ | — (Python 3.9) | 🟡 installed, not exercised | 🟡 |
| MCP server (mcp 1.x FastMCP) | 🟡 | 🟡 | 🟡 | 🟡 |
| SSO catalogue (cookie jar) | ✅ | 🟡 offline parsers only | 🟡 offline parsers only | 🟡 |
| C++ library + C API (CMake, libcurl) | ✅ AppleClang | ✅ GCC 11.5 | ✅ GCC 13.3 | 🟡 MSVC 2022 + vcpkg |
| `_native` pybind11 module | ✅ | ✅ (pip pybind11) | ✅ (pip pybind11) | 🟡 |
| bootstrap.sh / .ps1 | ✅ / 🟡 | ✅ | ✅ | — / 🟡 |
| start/stop-ifbeam-mcp .sh / .ps1 | ✅ / 🟡 | 🟡 | 🟡 | — / 🟡 |

Python 3.9 compatibility: verified with CPython 3.9.6 (uv-managed venv):
offline suite 87 passed / 10 skipped (the `_native` module built for 3.12
and the MCP SDK, which needs ≥ 3.10), live + SSO suite passed.

## Linux runs (2026-12-10)

Docker containers on the development Mac (arm64), each from a clean `git archive`
of HEAD, running `./bootstrap.sh --cpp` (venv, deps, sibling Fermi-SSO-AccessLib,
CMake build, ctest, pytest), then the live suites and a CLI smoke test. Docker
Desktop routes container traffic through Zscaler, so the Zscaler root CA was added
to the container trust store and `REQUESTS_CA_BUNDLE`/`PIP_CERT` pointed at it.

| Distribution | Python | Compiler | pytest offline | pytest live | CppUnit | ctest live |
|---|---|---|---|---|---|---|
| AlmaLinux 9.9 aarch64 | 3.9.25 | GCC 11.5.0, CMake 3.31.8 | 100 passed, 9 skipped | 7 passed, 1 skipped (SSO) | OK (42) | passed |
| Ubuntu 24.04.5 aarch64 | 3.12.3 | GCC 13.3.0, CMake 3.28.3 | 101 passed, 8 skipped | 7 passed, 1 skipped (SSO) | OK (42) | passed |

x86_64 Linux has not been run.

## Server-behaviour matrix (live, 2026-12-10)

| Query | ifb-data:8104 | dbdata3vm:9443 | dbweb-a:8443 |
|---|---|---|---|
| `/data/data` all forms | ✅ | ✅ | ✅ |
| `/data/last_event_time`, `out_of_time_data`, `counts_db_data_logger`, `data_loss` | ✅ | ✅ | ✅ |
| `/memdb/get/Collector/...` | ❌ 502 after 30 s | ✅ | ✅ |
| `/bmon/...` | ❌ 502 after 30 s | ✅ | ✅ |
| `/app/...` (SSO) | — | — | ✅ |

See API.md §3.1 for the format × query matrix.
