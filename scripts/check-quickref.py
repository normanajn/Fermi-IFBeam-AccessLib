#!/usr/bin/env python3
"""Parse every `ifbeam ...` line in <pre class="cmd"> blocks of a quick-reference
HTML file with the real CLI parser (no network). Exit 1 on any failure."""
import html
import re
import shlex
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from fermi_ifbeam import cli  # noqa: E402

text = Path(sys.argv[1]).read_text()
bad = n = 0
MAXLEN = 66   # characters that fit a column at the sheet's code size
for block in re.findall(r'<pre class="[^"]*">(.*?)</pre>', text, re.S):
    for raw in html.unescape(block).splitlines():
        if len(raw) > MAXLEN:
            bad += 1
            print(f"TOO LONG ({len(raw)} > {MAXLEN}): {raw}", file=sys.stderr)
for block in re.findall(r'<pre class="cmd">(.*?)</pre>', text, re.S):
    joined = html.unescape(block).replace("\\\n", " ")
    for line in joined.splitlines():
        line = line.strip()
        if not line.startswith("ifbeam ") and not line.startswith("ifbeam-"):
            continue
        argv = shlex.split(line, comments=True)
        prog = argv[0]
        if prog in ("ifbeam-cpp",):
            continue
        only = prog[len("ifbeam-"):] if prog.startswith("ifbeam-") else None
        args = cli._join_time_values(argv[1:])
        try:
            cli.build_parser(only).parse_args(args)
            n += 1
        except SystemExit:
            bad += 1
            print(f"INVALID: {line}", file=sys.stderr)
print(f"checked {n + bad} command lines: {n} valid, {bad} invalid")
sys.exit(1 if bad else 0)
