#!/bin/sh
#
# make-quickref.sh -- validate the CLI quick-reference examples against the real
# argument parser, then render both quick-reference sheets to PDF with headless
# Chrome/Chromium.
#
# Usage: scripts/make-quickref.sh [--no-check]
# Output: docs/quickref/ifbeam-cli-quickref.pdf, docs/quickref/ifbeam-claude-quickref.pdf
set -eu
here=$(cd "$(dirname "$0")/.." && pwd)
cd "$here/docs/quickref"
py="$here/venv/bin/python"
if [ "${1:-}" != "--no-check" ]; then
    "$py" "$here/scripts/check-quickref.py" ifbeam-cli-quickref.html
fi
chrome=""
for c in "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" \
         "/Applications/Chromium.app/Contents/MacOS/Chromium" \
         google-chrome google-chrome-stable chromium chromium-browser; do
    if command -v "$c" >/dev/null 2>&1 || [ -x "$c" ]; then chrome="$c"; break; fi
done
[ -n "$chrome" ] || { echo "no Chrome/Chromium found for PDF rendering" >&2; exit 1; }
for f in ifbeam-cli-quickref ifbeam-claude-quickref; do
    "$chrome" --headless=new --disable-gpu --no-pdf-header-footer \
        --print-to-pdf="$PWD/$f.pdf" "file://$PWD/$f.html" >/dev/null 2>&1
    pages=$("$py" -c "import re,sys; print(len(re.findall(rb'/Type\\s*/Page[^s]', open(sys.argv[1],'rb').read())))" "$f.pdf")
    echo "wrote docs/quickref/$f.pdf ($pages page(s))"
    [ "$pages" -le "${MAX_PAGES:-1}" ] || { echo "ERROR: $f.pdf has $pages pages (max ${MAX_PAGES:-1})" >&2; fail=1; }
done
exit ${fail:-0}
