# Fermi-IFBeam-AccessLib

This is a modernized IFBeam client suite.  This is different from
the old (very very old) ifbeam client in that it works with the 
modern authentication services and add a significant amount of 
capbilities and usablity features.

The suite contains the client library (python and c), command-line tools
(an expanded set) and an MCP server and associated skills so that the 
whole suite can be integrated with your favorite AI harness.  The tools
will let you talk to the Fermilab **IFBeam** data server, and retrieve
and cache the results of different types of queries.  The database of
holds a large amount of beam-instrumentation readings
(ACNET devices such as the NuMI toroid `E:TOR101`) which are stored 
in "bundles" according to their associated accelerator
event.  So for example there are bundles that are keyed to NuMI spills,
the Booster Neutrino Beam spills, the Muon Campus, test beams and
ProtoDUNE.  Each of these have different device sets that they record,
and you probably are here because you want to get at that info and do something
with it (like compute an integrated intensity on target).

So we have:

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

NOW NOTE:  All data is **READ ONLY**.

This means you can't change a value in IFBeam.  You can't add to the IFBeam 
database (directly).  This really is a system that is designed to hold
the data and then let you retrieve it.

That being said, there are some things you can edit.  The IFBeam web application
has hooks to edits bundles, restarts collectors and resets alerts; BUT none of 
that is implemented in this package (so if you are an IFBeam admin, go to the 
web)

## Quick start

I tried to make this easy.  Clone the repo, run the bootstrap and you should be good to go

```sh
# Clone the Repo
git clone git@github.com:normanajn/Fermi-IFBeam-AccessLib.git
cd Fermi-IFBeam-AccessLib
./bootstrap.sh            # Sets up the venv, dependencies, Fermi-SSO-AccessLib, etc
./bootstrap.sh --cpp      # also build the C++ library and the _native module

# You are ready to rock
./venv/bin/ifbeam var E:TOR101 -e e,a9                           # latest NuMI toroid reading
./venv/bin/ifbeam var E:TOR101 -e e,a9 --last 1d --stats --threshold 0.5   # POT and uptime
./venv/bin/ifbeam bundle NuMI_Muon --last 10m --device 'E:MM*' -f csv -o mm.csv
./venv/bin/ifbeam event e,a9 --list --device 'E:HP*'             # find device names
./venv/bin/ifbeam status                                         # collector health
./venv/bin/ifbeam catalog bundles --group NuMI                   # needs SSO cookie jar
```

If you want to call this from python:
```python
from fermi_ifbeam import IFBeamClient
from fermi_ifbeam.analysis import summarize, to_wide

c = IFBeamClient()
rows = c.get_variable_series("E:TOR101", "e,a9", "2026-12-09T00:00", "2026-12-10T00:00")
print(summarize(rows, threshold=0.5)["sum_above"] * 1e12, "POT")
```
If you work on windows 11...

Windows: `.\bootstrap.ps1 -Cpp`, then `.\venv\Scripts\ifbeam.exe ...`.

## Authentication

Okay here's where it's both easy and hard.

The data API (`/ifbeam/data`, `/memdb`, `/bmon`) needs no authentication.
You can just call it and get the data.

But...the bundle catalogue, bundle history and event list come from the web
application behind Fermilab SSO authentication; so they use
[Fermi-SSO-AccessLib](https://github.com/normanajn/Fermilab-SSO-AccessLib)
with a saved cookie jar (`~/.fermi_sso.cookies`) by default, or Kerberos, or a 
YubiKey or a password login.

Basically if you need to get to the bundles, you'll need to authenticate.  You'll 
run the fermi-sso-probe command and then it will all work.  If you get stuck run 
```
ifbeam diag --sso
```
And copy and run the command it gives you.

## Configuration

Config is hierarchical.  This means you can override defaults in different ways
ranging from config files to the runtime environment variables.  The way this works 
settings resolve as **command line > environment (`IFBEAM_*`) > `.env` >
`config/ifbeam.yaml` (or `~/.config/fermi_ifbeam/ifbeam.yaml`) > defaults**.
See [config/ifbeam.yaml](config/ifbeam.yaml) and `ifbeam diag`, which shows
every resolved value and where it came from.

## Documentation

There are man pages, quick reference sheets etc...

If you get stuck RTFM, because here the M is actually decent and covers
most everything.  I also tried to do this in a way that gave practical 
examples (like "I want to know the toroid values for a time range or a
specific spill) so hopefully that helps.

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

The other thing is that this should be AI friendly (yeah see all those mardown files) so
you can point your harness at it and it should figure most things out.

## Layout

And finally....where do things live:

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
