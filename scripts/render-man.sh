#!/bin/sh
#
# render-man.sh -- render every man page in man/ to HTML in docs/man-html/.
#
# Usage: scripts/render-man.sh [OUTDIR]
#
# Needs mandoc (macOS: built in; Linux: apt/dnf install mandoc). Without it
# the script says so and exits 0, so it is safe in bootstrap or CI.

set -eu
here=$(cd "$(dirname "$0")/.." && pwd)
out=${1:-"$here/docs/man-html"}

if ! command -v mandoc >/dev/null 2>&1; then
    echo "render-man.sh: mandoc not found; skipping HTML rendering" >&2
    exit 0
fi

mkdir -p "$out"
index="$out/index.html"
{
    echo '<!DOCTYPE html><html><head><meta charset="utf-8"><title>Fermi-IFBeam-AccessLib manual pages</title></head><body>'
    echo '<h1>Fermi-IFBeam-AccessLib manual pages</h1><ul>'
} > "$index"

n=0
for page in "$here"/man/man*/*.[0-9]; do
    [ -f "$page" ] || continue
    base=$(basename "$page")
    mandoc -Tlint -W warning "$page" >&2 || true
    mandoc -Thtml -Oman=%N.%S.html "$page" > "$out/$base.html"
    title=$(awk 'f && !/^\./ {print; exit} /^\.SH NAME/ {f=1}' "$page" | sed 's/\\-/-/g; s/\\[&e]//g; s/\\f[BIRP]//g')
    echo "<li><a href=\"$base.html\">$base</a> &mdash; $title</li>" >> "$index"
    n=$((n + 1))
done
echo '</ul></body></html>' >> "$index"
echo "rendered $n pages to $out"
