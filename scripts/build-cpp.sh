#!/usr/bin/env bash
# Configure, build and test the C/C++ part of Fermi-IFBeam-AccessLib.
#   scripts/build-cpp.sh [--live] [--release|--debug] [--no-python] [--prefix DIR] [--install]
# --live runs the server tests too (IFBEAM_LIVE=1; needs network access to Fermilab).
set -euo pipefail
cd "$(dirname "$0")/.."
BUILD_TYPE=Release; LIVE=0; PY=ON; PREFIX=""; INSTALL=0
while [ $# -gt 0 ]; do
  case "$1" in
    --live) LIVE=1 ;;
    --debug) BUILD_TYPE=Debug ;;
    --release) BUILD_TYPE=Release ;;
    --no-python) PY=OFF ;;
    --prefix) PREFIX="$2"; shift ;;
    --install) INSTALL=1 ;;
    -h|--help) sed -n '2,5p' "$0"; exit 0 ;;
    *) echo "unknown option $1" >&2; exit 2 ;;
  esac
  shift
done
ARGS=(-S . -B build -DCMAKE_BUILD_TYPE="$BUILD_TYPE" -DIFBEAM_BUILD_PYTHON="$PY")
[ -x venv/bin/python ] && ARGS+=(-DPython_EXECUTABLE="$PWD/venv/bin/python")
[ -n "$PREFIX" ] && ARGS+=(-DCMAKE_INSTALL_PREFIX="$PREFIX")
if [ "$(uname)" = Darwin ] && command -v brew >/dev/null; then
  ARGS+=(-DCMAKE_PREFIX_PATH="$(brew --prefix)")
fi
cmake "${ARGS[@]}"
JOBS=$(getconf _NPROCESSORS_ONLN 2>/dev/null || echo 4)
cmake --build build --config "$BUILD_TYPE" -j "$JOBS"
if [ "$LIVE" = 1 ]; then
  (cd build && IFBEAM_LIVE=1 ctest -C "$BUILD_TYPE" --output-on-failure)
else
  (cd build && ctest -C "$BUILD_TYPE" --output-on-failure)
fi
[ "$INSTALL" = 1 ] && cmake --install build --config "$BUILD_TYPE"
echo "build OK: build/ifbeam-cpp, build/libifbeam_access.*, src/fermi_ifbeam/_native.*"
