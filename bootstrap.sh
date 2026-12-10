#!/bin/sh
#
# bootstrap.sh -- create ./venv, install or update dependencies, optionally
# build the C++ library, and run the tests.
#
# Usage: ./bootstrap.sh [--cpp] [--no-test] [--python PATH]
#   --cpp          also configure, build and test the C/C++ library and the
#                  pybind11 module (scripts/build-cpp.sh)
#   --no-test      skip the pytest run
#   --python PATH  interpreter for a new venv (default: $PYTHON, python3)
#
# Safe to re-run; it updates an existing venv in place.

set -eu

here=$(cd "$(dirname "$0")" && pwd)
cd "$here"
venv="$here/venv"
run_tests=yes
build_cpp=no
python=${PYTHON:-python3}

while [ $# -gt 0 ]; do
    case "$1" in
        --cpp) build_cpp=yes ;;
        --no-test) run_tests=no ;;
        --python) python="$2"; shift ;;
        -h|--help) sed -n '2,13p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echo "unknown option: $1" >&2; exit 2 ;;
    esac
    shift
done

if [ ! -d "$venv" ]; then
    echo "creating venv in $venv with $python"
    "$python" -m venv "$venv"
fi
if [ -x "$venv/bin/python" ]; then vpy="$venv/bin/python"; else vpy="$venv/Scripts/python.exe"; fi

pyver=$("$vpy" -c 'import sys; print("%d.%d" % sys.version_info[:2])')
echo "venv Python $pyver"
"$vpy" -m pip install --quiet --upgrade pip
echo "installing requirements"
"$vpy" -m pip install --quiet --upgrade -r requirements-dev.txt
echo "installing fermi-ifbeam-accesslib (editable)"
"$vpy" -m pip install --quiet --upgrade -e .

# Fermi-SSO-AccessLib for the SSO bundle catalogue: sibling checkout first,
# else the private GitHub repository over ssh.
if [ -f "$here/../Fermi-SSO-AccessLib/setup.py" ]; then
    echo "installing Fermi-SSO-AccessLib from ../Fermi-SSO-AccessLib"
    "$vpy" -m pip install --quiet -e "$here/../Fermi-SSO-AccessLib"
else
    echo "installing Fermi-SSO-AccessLib from GitHub"
    "$vpy" -m pip install --quiet "requests-fermi_sso @ git+ssh://git@github.com/normanajn/Fermilab-SSO-AccessLib.git" \
        || echo "WARNING: SSO library not installed; catalogue commands will be unavailable" >&2
fi

# Spill matching: restoring dts1-shifted DARPA dumps uses darpa_spillserver.shift
# (needs nova-time-decoder). Only that module is used, so the SpillServer is
# installed without its web-server dependencies.
if [ -f "$here/../nova-time-decoder/pyproject.toml" ] || [ -f "$here/../nova-time-decoder/setup.py" ]; then
    echo "installing nova-time-decoder from ../nova-time-decoder"
    "$vpy" -m pip install --quiet -e "$here/../nova-time-decoder"
else
    "$vpy" -m pip install --quiet "git+ssh://git@github.com/normanajn/nova-time-decoder.git" \
        || echo "NOTE: nova-time-decoder not installed; shifted spill dumps need a token decoder" >&2
fi
darpa="$here/../../novadaq/DARPA-SpillServer"
if [ -f "$darpa/pyproject.toml" ]; then
    echo "installing DARPA-SpillServer shift module from $darpa (--no-deps)"
    "$vpy" -m pip install --quiet --no-deps -e "$darpa"
else
    "$vpy" -m pip install --quiet --no-deps "git+ssh://git@github.com/NovaDAQ/DARPA-SpillServer.git" \
        || echo "NOTE: DARPA-SpillServer not installed; shifted spill dumps cannot be restored" >&2
fi

case "$pyver" in
    3.9) echo "NOTE: the MCP server needs Python >= 3.10; ifbeam-mcp is unavailable in this venv" ;;
esac

if [ "$build_cpp" = yes ]; then
    echo "building the C++ library"
    "$here/scripts/build-cpp.sh"
fi

if [ "$run_tests" = yes ]; then
    echo "running tests (offline; IFBEAM_LIVE=1 adds server tests)"
    "$vpy" -m pytest -q
fi
echo "done. Try: $venv/bin/ifbeam var E:TOR101 -e e,a9"
