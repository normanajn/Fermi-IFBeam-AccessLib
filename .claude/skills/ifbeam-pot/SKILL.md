---
name: ifbeam-pot
description: Compute protons on target (POT), spill counts and beam-on fraction for NuMI or the Booster Neutrino Beam over a time range from IFBeam toroid devices (E:TOR101/E:TORTGT on e,a9; E:TOR860/E:TOR875 on e,1d). Use when the user asks how much beam / POT was delivered, beam uptime, or spill statistics for a shift, day, run or period.
---

# POT accounting from IFBeam toroids

| Beam | Event | Toroids (units E12 protons per spill) |
|---|---|---|
| NuMI | `e,a9` | `E:TOR101` (upstream), `E:TORTGT` (target) |
| BNB  | `e,1d` | `E:TOR860`, `E:TOR875` |

POT = **sum over spills** of the toroid reading (E12 each). Do not multiply binned means by
a nominal rate; the server's bins average over spills and lose the count.

```
ifbeam var E:TOR101 -e e,a9 --t0 "2026-12-09T00:00" --t1 "2026-12-10T00:00" --stats --threshold 0.5
```
`sum_above` (E12) is POT from spills above the threshold (0.5 E12 rejects pedestal/no-beam
readings), `count` the number of $A9 events, `fraction_above` the beam-on fraction.
Report POT as `sum_above * 1e12`, e.g. 1.5e17 POT, with the interval and its time zone.
Cross-check the two toroids of the same beam; they normally agree within a few percent.

MCP: `ifbeam_series_stats(variable="E:TOR101", event="e,a9", t0=..., t1=..., threshold=0.5)`.
Python: `examples/python/pot_summary.py --t0 ... --t1 ...` or
`summarize(c.get_variable_series(...), threshold=0.5)`.
Intervals over a day: fetch in pieces (the client chunks automatically; ~7 s per day of 1 Hz data).
