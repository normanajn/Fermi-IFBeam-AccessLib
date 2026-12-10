# C and C++ library

`ifbeam_access` is a C++17 library (with a C API and a pybind11 module) for the
**public** IFBeam data API described in [API.md](API.md): device, bundle and
event queries on `/ifbeam/data/data` and `last_event_time`. It needs no
authentication. The SSO-protected bundle catalogue is Python-only
(`fermi_ifbeam.catalog`), because the SSO login is implemented by the Python
`Fermi-SSO-AccessLib`.

| Component | Path | Built as |
|---|---|---|
| headers | `src/include/ifbeam/*.hpp`, `ifbeam_c.h` | installed to `include/ifbeam/` |
| library | `src/cpp/*.cpp` | `libifbeam_access` (shared by default) |
| C API | `src/cpp/c_api.cpp`, `ifbeam_c.h` | part of the library |
| Python module | `src/cpp/python/native_module.cpp` | `fermi_ifbeam._native` |
| CLI | `src/cpp/tools/ifbeam_cpp.cpp` | `ifbeam-cpp` (see `man 1 ifbeam-cpp`) |
| examples | `examples/c/`, `examples/cpp/` | `ifbeam_c_example`, `ifbeam_cpp_example` |
| tests | `tests/cpp/` (CppUnit) | `ifbeam_tests` (offline), `ifbeam_live_tests` |

## Dependencies

| | Required | Linux (EL9 / Debian) | macOS (Homebrew) | Windows 11 (vcpkg) |
|---|---|---|---|---|
| CMake ≥ 3.16, C++17 compiler | yes | `dnf install cmake gcc-c++` / `apt install cmake g++` | Xcode CLT, `brew install cmake` | VS 2022 Build Tools |
| libcurl | yes | `libcurl-devel` / `libcurl4-openssl-dev` | system (SDK) | `vcpkg install curl` |
| CppUnit | tests | `cppunit-devel` / `libcppunit-dev` | `brew install cppunit` | `vcpkg install cppunit` |
| pybind11 + Python dev | Python module | `pip install pybind11` or `python3-pybind11` | `brew install pybind11` | `vcpkg install pybind11` |

Boost is not used. The only place it would help is option parsing in
`ifbeam-cpp`, which has seven options; a hand-written parser avoids adding a
Boost dependency to every platform build. OpenMP is not used either: the
work is network-bound (one HTTP request per chunk), parsing a day of a
1 Hz device (3.4 MB) takes ~60 ms (measured: 4 MB / 80k rows in 59 ms), and the server is a shared service that
should not be hit with parallel bursts.

## Build

All platforms: the build directory is `build/`.

```bash
# Linux / macOS
scripts/build-cpp.sh                 # configure + build + offline tests
scripts/build-cpp.sh --live          # also run the live server test
scripts/build-cpp.sh --prefix $HOME/.local --install

# or by hand
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DPython_EXECUTABLE=$PWD/venv/bin/python
cmake --build build -j
(cd build && ctest --output-on-failure)
(cd build && IFBEAM_LIVE=1 ctest -L live -V)
```

```powershell
# Windows 11, Developer PowerShell for VS 2022
vcpkg install curl cppunit pybind11 --triplet x64-windows
.\scripts\build-cpp.ps1 -VcpkgRoot C:\vcpkg
.\scripts\build-cpp.ps1 -VcpkgRoot C:\vcpkg -Live
```

CMake options:

| Option | Default | Effect |
|---|---|---|
| `BUILD_SHARED_LIBS` | ON | shared or static `ifbeam_access` |
| `IFBEAM_BUILD_TESTS` | ON | CppUnit tests (skipped with a warning if CppUnit is missing) |
| `IFBEAM_BUILD_PYTHON` | ON | `fermi_ifbeam._native` (skipped if pybind11 is missing) |
| `IFBEAM_PYTHON_INPLACE` | ON | copy `_native` into `src/fermi_ifbeam/` after the build |
| `IFBEAM_PYTHON_INSTALL_DIR` | interpreter's `platlib` | where `cmake --install` puts `fermi_ifbeam/_native` |
| `IFBEAM_BUILD_TOOLS` | ON | `ifbeam-cpp` |
| `IFBEAM_BUILD_EXAMPLES` | ON | example programs |

The Python module is linked against the library's object files, not the
shared library, so the in-place `_native*.so`/`.pyd` has no runtime
dependency other than libcurl.

### Using the installed library

```cmake
find_package(ifbeam_access 0.1 REQUIRED)
target_link_libraries(myapp PRIVATE ifbeam::ifbeam_access)
```

```bash
c++ -std=c++17 app.cpp $(pkg-config --cflags --libs ifbeam_access)
```

## API overview

```cpp
#include <ifbeam/ifbeam.hpp>
using namespace fermi::ifbeam;

Client c;                                         // or Client(options_from_env())
Measurement m = c.get_variable("E:TOR101", "e,a9");                  // latest
Measurement h = c.get_variable("E:TOR101", "e,a9", "2026-12-10T20:31:26Z");
Dataset s = c.get_variable_series("E:TOR101", "e,a9", "-1h", "now");  // 1 h chunks
Dataset e = c.get_variable_series("E:HIBTGT[3]", "e,a9", "-5m", "now"); // element 3
Dataset b = c.get_bundle_series("NuMI_Muon", "-10m", "-5m");          // 5 min chunks
Dataset snap = c.get_event_snapshot("p,5000");
long long last_ms = c.last_event_time("e,a9");
```

Design points:

* **Times are resolved client-side** (`parse_time`) and sent as epoch
  seconds with millisecond precision. The server rejects `Z` with HTTP 500;
  the client accepts it and never forwards ISO strings. See
  [Time specifications](#time-specifications).
* **Format choice per query**: single time → `f=xml` (single-time CSV is a
  server 500); intervals → `f=csv` (compact, full precision, arrays as
  extra columns). `parse_json` exists for binned JSON produced elsewhere,
  and normalises its seconds clock to ms.
* **Chunking and de-duplication**: intervals are split into
  `chunk_seconds` requests; rows with an identical `(name, clock_ms)` seen
  in an earlier chunk are dropped.
* **Failover**: base URLs are tried in order; transport errors and HTTP
  502/503/504 are retried `retries` times per host, then the next host is
  used. Other HTTP errors are raised immediately (a 500 caused by a
  malformed query would fail on every host).
* **Injectable transport**: `Client(opts, std::make_shared<MyTransport>())`
  replaces libcurl; the unit tests use a fake transport serving
  `tests/fixtures/`.

### Time specifications

`parse_time(spec, reference, zone)` accepts the same forms as the Python
package's `fermi_ifbeam.timeutil.parse_time` (cross-checked on 616,688
inputs, including every quarter hour of every DST transition day
1987-2035, with zero differences):

| Form | Example | Meaning |
|---|---|---|
| epoch | `1796934686.5`, `1796934686151` | seconds; \|value\| > 1e11 is milliseconds |
| ISO-8601 with offset | `2026-12-10T14:31:26-06:00`, `...Z`, `-0600` | as given |
| ISO-8601 without offset | `2026-12-10T14:31:26`, `2026-12-10 14:31`, `2026-12-10` | wall time in the **naive zone** |
| keywords | `now`, `today`, `yesterday` | now; midnight in the naive zone |
| relative | `-30s`, `+5m`, `-1h30m`, `now-10m`, `now - 2 days`, `-2hrs` | from `reference` (default now) |

Units: `s sec m min h hr d day w week`, with an optional plural `s`.
A sign without a unit (`now-5`) is an error, as in Python.

The **naive zone** defaults to `America/Chicago`, because that is how the
server and the IFBeam web UI read offset-less times. It is selected by
`ClientOptions::naive_zone`, the `IFBEAM_NAIVE_TZ` environment variable, or
`ifbeam-cpp --naive-tz`. Accepted values: `UTC`, `America/Chicago`,
`US/Central` (case-insensitive); anything else raises `ParseError`. (The
Python package also accepts `local` and other IANA names; the C++ library
has no time-zone database and deliberately does not.)

`America/Chicago` is implemented from the US rules, not a tz database:
CST = UTC−6, CDT = UTC−5; daylight time from the second Sunday of March
02:00 to the first Sunday of November 02:00 (2007+), the first Sunday of
April to the last Sunday of October (1987-2006), the last Sunday of April
to the last Sunday of October (1967-1986), none before 1967 (the 1974-75
emergency rules are not modelled). Wall times that do not exist (02:00-02:59
on the spring-forward day) take the standard offset, and wall times that
occur twice (01:00-01:59 on the fall-back day) take the first, daylight
occurrence. This is Python `zoneinfo` with `fold=0`:

| Naive input | Result |
|---|---|
| `2026-03-08T01:59:59` | 07:59:59Z (−06:00) |
| `2026-03-08T02:30:00` | 08:30:00Z (gap, −06:00) |
| `2026-03-08T03:00:00` | 08:00:00Z (−05:00) |
| `2026-11-01T01:30:00` | 06:30:00Z (first occurrence, −05:00) |
| `2026-11-01T02:00:00` | 08:00:00Z (−06:00) |

Helpers: `naive_zone_from_string`, `naive_zone_name`, `default_naive_zone`,
`utc_offset(utc, zone)`, `local_to_utc(wall, zone)`, `parse_duration("1h30m")`.

Errors: `IFBeamError` ⊃ `TransportError`, `HTTPError` (⊃ `NotFound`),
`ParseError`. See `man 3 ifbeam_access`.

## C API

```c
#include <ifbeam/ifbeam_c.h>
ifb_client *c = ifb_client_new(NULL, 30.0);   /* or ifb_client_new_ex(NULL, 30.0, "UTC") */
ifb_dataset *d = ifb_get_variable_series(c, "E:TOR101", "e,a9", "-30s", "now");
for (size_t i = 0; i < ifb_dataset_count(d); ++i)
    printf("%lld %g\n", ifb_dataset_clock(d, i), ifb_dataset_value(d, i, 0));
ifb_dataset_free(d);
ifb_client_free(c);
```

NULL return = error; `ifb_last_error()` / `ifb_last_http_status()` are
thread-local. See `man 3 ifbeam_c`.

## Python module `fermi_ifbeam._native`

Rows are tuples `(event: str, name: str, clock_ms: int, units: str, values: list[float])`.

```
version() -> str
default_base_urls() -> list[str]
parse_csv(text: str) -> list[Row]
parse_xml(text: str) -> list[Row]
parse_json(text: str) -> list[Row]
parse_time(spec, reference: float = -1.0, naive_tz: str | None = None) -> float
parse_duration(text: str) -> float
utc_offset(utc_seconds: float, naive_tz: str | None = None) -> int
class Client(base_urls: list[str] | None = None, timeout: float = 0.0,
             retries: int = -1, ca_bundle: str = "", verify_tls: bool = True,
             naive_tz: str | None = None)
    base_urls -> list[str]                      (read-only property)
    naive_tz -> str                             (read-only property)
    get_variable(var, event, t=None) -> Row
    get_variable_series(var, event, t0, t1, chunk_seconds=0.0) -> list[Row]
    get_bundle(bundle, t=None) -> list[Row]
    get_bundle_series(bundle, t0, t1, chunk_seconds=0.0) -> list[Row]
    get_event_snapshot(event, t=None) -> list[Row]
    last_event_time(event) -> int               (epoch ms)
exceptions: IFBeamError(RuntimeError) > TransportError, HTTPError > NotFound, ParseError
```

Time arguments accept `str`, `int`/`float` epoch seconds, `datetime` or
`date`. Aware datetimes use `.timestamp()`; naive datetimes and dates are
read in the naive zone, as in the Python package. `naive_tz=None` means
`$IFBEAM_NAIVE_TZ`, else `America/Chicago`. `timeout <= 0` and `retries < 0`
keep the defaults or the `IFBEAM_*` environment values. The GIL is released
during network I/O.

## Migrating from the legacy `ifbeam` / `libwda` packages

| Legacy | Replacement |
|---|---|
| `#include "ifbeam.h"`, `using namespace ifbeam_ns;` | `#include <ifbeam/beamfolder.hpp>`; `ifbeam_ns` still works |
| `BeamFolder bf("NuMI_Physics_A9", url, 1200)` | same; `url` is a base URL (`https://host:port/ifbeam`), empty = defaults |
| `bf.GetNamedData(t, "E:TRTGTD@,E:M121DS[5]", &v1, &t1, &v2)` | same (varargs), or `get_named_values(t, list, &times)` |
| `bf.GetNamedVector(t, "E:M121DS[]", &tact)` | same |
| `bf.GetTimeList()`, `bf.GetDeviceList()` | same; `GetDeviceList` no longer returns a leading empty name |
| `bf.set_epsilon(e)`, `setValidWindow(w)` | same (defaults 0.125 s, 120 s) |
| `BeamFolderScanner s(b, t0); s.NextDataRow(t, name, vals)` | same; starts at `t0 − epsilon`, stops at "now" |
| `catch (WebAPIException& e)` | `ifbeam_ns::WebAPIException` = `fermi::ifbeam::IFBeamError` |
| `getBundleForInterval(url, b, t0, t1, &err)` | `ifb_get_bundle_series(c, b, t0, t1)` |
| `getEventVarForInterval(url, e, v, t0, t1, &err)` | `ifb_get_variable_series(c, v, e, t0, t1)` |
| `getMeasurement(ds, i)` | `ifb_dataset_clock/name/units/value(d, i, j)` |
| `setUserAgent(...)` | `ClientOptions::user_agent` |

Behavioural differences from the legacy `BeamFolder`:

* A variable is matched against **its own** nearest sample. The legacy code
  first chose the globally nearest time slot and failed if the variable was
  not at that slot; with bundles whose devices are stamped 1 ms apart (as
  `NuMI_Muon` is), the new rule is the robust one. The epsilon test is
  unchanged.
* The cache window is the rounded request window `[t0, t1]` (legacy
  recorded `[when, when + width]` while fetching the rounded window).
* Data for a cache fill is fetched in 300 s chunks.
* Array elements beyond the stored length raise
  `"... -- not that many values in vector"` instead of reading past the row.
