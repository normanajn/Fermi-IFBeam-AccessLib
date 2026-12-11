# Fermi-IFBeam-AccessLib

Client library, command-line tools and an MCP server for the Fermilab
**IFBeam** data server, the database of beam-instrumentation readings
(ACNET devices such as the NuMI toroid `E:TOR101`) stored per accelerator
event for NuMI, the Booster Neutrino Beam, the Muon Campus, test beams and
ProtoDUNE.

* **Python package** `fermi_ifbeam`: device, bundle and event queries,
  collector health and data quality, the SSO-protected bundle catalogue, a
  port of the legacy `BeamFolder` API, pandas helpers, an optional
  SQLite/Postgres response cache.
* **C++17 library** `ifbeam_access` (libcurl) with a C API and a pybind11
  module (`fermi_ifbeam._native`) that speeds up parsing of large responses.
* **Command-line tools**: `ifbeam`, `ifbeam-var`, `ifbeam-bundle`,
  `ifbeam-event`, `ifbeam-status`, `ifbeam-catalog`, `ifbeam-diag`,
  `ifbeam-cpp`.
* **Spill matching** (`ifbeam spills`): pairs NOvA DARPA-SpillServer (TDU/GPS)
  spill timestamps, including dts1-shifted dumps, with IFBeam events and joins
  beam data to every spill ([docs/SPILLS.md](docs/SPILLS.md)).
* **MCP server** `ifbeam-mcp` with 20 read-only tools, and Claude Code
  skills in `.claude/skills/`.
* **Documentation**: the server's [REST API reference](docs/API.md) (verified
  against the live service), man pages for every tool and API, and
  executed example notebooks.

Everything is **read only**. The IFBeam web application also edits bundles,
restarts collectors and resets alerts; none of that is implemented.

## Quick start

```sh
git clone git@github.com:normanajn/Fermi-IFBeam-AccessLib.git
cd Fermi-IFBeam-AccessLib
./bootstrap.sh            # venv, dependencies, Fermi-SSO-AccessLib, tests
./bootstrap.sh --cpp      # also build the C++ library and the _native module

./venv/bin/ifbeam var E:TOR101 -e e,a9                           # latest NuMI toroid reading
./venv/bin/ifbeam var E:TOR101 -e e,a9 --last 1d --stats --threshold 0.5   # POT and uptime
./venv/bin/ifbeam bundle NuMI_Muon --last 10m --device 'E:MM*' -f csv -o mm.csv
./venv/bin/ifbeam event e,a9 --list --device 'E:HP*'             # find device names
./venv/bin/ifbeam status                                         # collector health
./venv/bin/ifbeam catalog bundles --group NuMI                   # needs SSO cookie jar
```

```python
from fermi_ifbeam import IFBeamClient
from fermi_ifbeam.analysis import summarize, to_wide

c = IFBeamClient()
rows = c.get_variable_series("E:TOR101", "e,a9", "2026-12-09T00:00", "2026-12-10T00:00")
print(summarize(rows, threshold=0.5)["sum_above"] * 1e12, "POT")
```

Windows: `.\bootstrap.ps1 -Cpp`, then `.\venv\Scripts\ifbeam.exe ...`.

## Authentication

The data API (`/ifbeam/data`, `/memdb`, `/bmon`) needs no authentication.
The bundle catalogue, bundle history and event list come from the web
application behind Fermilab SSO; they use
[Fermi-SSO-AccessLib](https://github.com/normanajn/Fermilab-SSO-AccessLib)
with a saved cookie jar (`~/.fermi_sso.cookies`) by default, or Kerberos,
YubiKey or password login.

## Configuration

Settings resolve as **command line > environment (`IFBEAM_*`) > `.env` >
`config/ifbeam.yaml` (or `~/.config/fermi_ifbeam/ifbeam.yaml`) > defaults**.
See [config/ifbeam.yaml](config/ifbeam.yaml) and `ifbeam diag`, which shows
every resolved value and where it came from.

## Documentation

| Document | Content |
|---|---|
| [docs/quickref/](docs/quickref/) | one-page PDF quick references: [command line](docs/quickref/ifbeam-cli-quickref.pdf), [Claude MCP &amp; skills](docs/quickref/ifbeam-claude-quickref.pdf) |
| [docs/INSTALL.md](docs/INSTALL.md) | install, bootstrap, build and run on Linux, macOS and Windows 11 |
| [docs/API.md](docs/API.md) | IFBeam server REST API reference and quirks |
| [docs/CLI.md](docs/CLI.md) | command-line tools |
| [docs/PYTHON_API.md](docs/PYTHON_API.md) | Python library |
| [docs/CPP.md](docs/CPP.md) | C++ and C library, `_native` module |
| [docs/SPILLS.md](docs/SPILLS.md) | matching DARPA-SpillServer spill timestamps to IFBeam |
| [docs/MCP.md](docs/MCP.md) | MCP server, Claude Code setup, skills |
| [docs/DESIGN.md](docs/DESIGN.md) | architecture and design decisions |
| [docs/TESTING.md](docs/TESTING.md) | test suites, compatibility and test matrices |
| [examples/notebooks](examples/notebooks) | executed Jupyter workbooks |
| `man/` | man pages: `man -M man ifbeam`, `man -M man 3 IFBeamClient` |

## Layout

```
CMakeLists.txt          C/C++ build (library, C API, pybind11 module, tools, CppUnit tests)
src/fermi_ifbeam/       Python package
src/cpp/, src/include/  C++ sources and headers
config/ifbeam.yaml      default configuration
docs/  man/  examples/  documentation, man pages, notebooks and example programs
tests/                  pytest (offline fixtures + live), tests/cpp CppUnit
.claude/skills/ .mcp.json   Claude Code skills and project MCP registration
bootstrap.sh/.ps1, start-/stop-ifbeam-mcp.sh/.ps1
```

## License

Apache License 2.0, see [LICENSE.txt](LICENSE.txt).
