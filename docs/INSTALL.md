# Installing, building and running

## Requirements

| Component | Linux (AlmaLinux 9 / EL9) | macOS (13+) | Windows 11 |
|---|---|---|---|
| Python core library and CLI | Python 3.9+ | Python 3.9+ | Python 3.9+ (`tzdata` installed automatically) |
| MCP server | Python 3.10+ (`mcp` SDK) | same | same |
| SSO catalogue | Fermi-SSO-AccessLib | same | same |
| C++ library | CMake ≥ 3.16, C++17 compiler, libcurl | Xcode CLT, Homebrew `curl` | Visual Studio 2022, vcpkg `curl` |
| C++ tests | CppUnit | Homebrew `cppunit` | vcpkg `cppunit` |
| `_native` module | pybind11 | Homebrew `pybind11` | vcpkg or `pip install pybind11` |

Network: the servers are reachable on the Fermilab network or VPN.

## Bootstrap (recommended)

```sh
./bootstrap.sh                 # create ./venv, install everything, run offline tests
./bootstrap.sh --cpp           # plus the C++ library, _native module and CppUnit tests
./bootstrap.sh --no-test       # skip pytest
./bootstrap.sh --python python3.11
```

```powershell
.\bootstrap.ps1 -Cpp
```

The script installs `requirements-dev.txt`, the package in editable mode and
Fermi-SSO-AccessLib, from `../Fermi-SSO-AccessLib` when that checkout
exists and otherwise from GitHub over ssh.

## Manual install

```sh
python3 -m venv venv
./venv/bin/pip install -e '.[pandas,cache,mcp,test]'
./venv/bin/pip install -e ../Fermi-SSO-AccessLib          # or '.[sso]'
```

Extras: `pandas` (DataFrames), `cache` (SQLAlchemy cache), `postgres`
(cache on Postgres), `mcp` (MCP server), `sso` (catalogue), `notebooks`,
`test`.

## Building the C/C++ library

```sh
scripts/build-cpp.sh                    # configure + build + offline ctest in build/
scripts/build-cpp.sh --live             # also the live server test
scripts/build-cpp.sh --install --prefix "$HOME/.local"
```

Equivalent CMake invocation:

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DPython_EXECUTABLE=$PWD/venv/bin/python
cmake --build build -j
(cd build && ctest --output-on-failure)
```

Linux packages: `dnf install cmake gcc-c++ libcurl-devel cppunit-devel pybind11-devel`
(EL9) or `apt install cmake g++ libcurl4-openssl-dev libcppunit-dev pybind11-dev`.
macOS: `brew install cmake curl cppunit pybind11`.
Windows: `vcpkg install curl cppunit pybind11` and
`scripts\build-cpp.ps1 -VcpkgRoot C:\vcpkg`.
See [CPP.md](CPP.md) for options (`IFBEAM_BUILD_PYTHON`, `IFBEAM_BUILD_TESTS`, ...).

The build copies `_native.*.so` into `src/fermi_ifbeam/`; the Python client
uses it automatically for responses over 64 kB (disable with `--no-native`
or `IFBEAM_USE_NATIVE=0`).

## Configuration

Copy and edit `config/ifbeam.yaml` (or `~/.config/fermi_ifbeam/ifbeam.yaml`),
or `env.example` to `.env`. Check the result:

```sh
./venv/bin/ifbeam diag                 # resolved settings with their sources, host reachability
./venv/bin/ifbeam diag --sso           # also test the SSO login
```

## SSO cookie jar

```sh
# YubiKey (or -a kerberos with a FERMI.WIN.FNAL.GOV ticket, or a password account)
./venv/bin/fermi-sso-probe -a yubikey -c ~/.fermi_sso.cookies \
    https://dbweb-a.fnal.gov:8443/ifbeam/app/GUI/
./venv/bin/ifbeam catalog whoami
```

A browser `cookies.txt` export saved as `~/.fermi_sso.cookies` also works.

## Running

```sh
./venv/bin/ifbeam --help
man -M man ifbeam                       # or: man ./man/man1/ifbeam.1
./venv/bin/ifbeam-mcp                   # MCP server on stdio (Claude Code starts it from .mcp.json)
./start-ifbeam-mcp.sh --port 8765       # MCP over streamable HTTP in the background
./stop-ifbeam-mcp.sh
./venv/bin/jupyter lab examples/notebooks
```

## Tests

```sh
./venv/bin/pytest -q                              # offline (recorded fixtures)
IFBEAM_LIVE=1 ./venv/bin/pytest -q -m live        # against the server
IFBEAM_LIVE=1 IFBEAM_SSO=1 ./venv/bin/pytest -q -m live   # including the SSO catalogue
(cd build && ctest) ; (cd build && IFBEAM_LIVE=1 ctest -L live)
```
