#!/usr/bin/env python3
"""pot_summary.py -- NuMI protons-on-target summary from the IFBeam toroid.

Sums the per-spill intensity of a toroid (default E:TOR101, units E12 protons
per spill, event e,a9) over [t0, t1] and reports POT, spill counts, beam-on
fraction and the live fraction estimated from gaps between spills.

Example:
    ./pot_summary.py --t0 2026-12-09T00:00 --t1 2026-12-10T00:00
    ./pot_summary.py --t0 -8h --device E:TORTGT --threshold 1 --json
"""
import argparse
import json
import sys

from fermi_ifbeam import IFBeamClient, IFBeamError, format_time, parse_time
from fermi_ifbeam.analysis import summarize


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0],
                                formatter_class=argparse.RawDescriptionHelpFormatter,
                                epilog=__doc__.split("\n", 2)[2])
    p.add_argument("--t0", required=True, help="start (ISO = America/Chicago, epoch, or -8h)")
    p.add_argument("--t1", default="now", help="end (default now)")
    p.add_argument("--threshold", type=float, default=0.5, help="beam-on threshold in E12 (0.5)")
    p.add_argument("--device", default="E:TOR101", help="toroid device (E:TOR101)")
    p.add_argument("--event", default="e,a9", help="event (e,a9)")
    p.add_argument("--gap", type=float, default=10.0, help="a gap longer than this many spill periods counts as downtime (10)")
    p.add_argument("--tz", default="America/Chicago", help="zone for printed times")
    p.add_argument("--json", action="store_true", help="print JSON")
    a = p.parse_args(argv)
    try:
        t0, t1 = parse_time(a.t0), parse_time(a.t1)
        rows = IFBeamClient().get_variable_series(a.device, a.event, t0, t1)
    except (IFBeamError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2 if isinstance(exc, ValueError) else 4
    if not rows:
        print("no spills recorded in the interval", file=sys.stderr)
        return 1
    s = summarize(rows, threshold=a.threshold, tz=a.tz)
    dts = sorted(b.time - x.time for x, b in zip(rows, rows[1:]))
    period = dts[len(dts) // 2] if dts else float("nan")
    down = sum(d for d in dts if d > a.gap * period)
    out = {
        "device": a.device, "event": a.event,
        "t0": format_time(t0, a.tz), "t1": format_time(t1, a.tz),
        "spills_recorded": s["count"],
        "beam_spills": round(s["fraction_above"] * s["count"]),
        "beam_on_fraction_of_recorded": round(s["fraction_above"], 4),
        "pot": s["sum_above"] * 1e12,
        "mean_e12_per_beam_spill": s["sum_above"] / max(1, s["fraction_above"] * s["count"]),
        "median_spill_period_s": round(period, 4),
        "downtime_h": round(down / 3600, 3),
        "live_fraction": round(1 - down / (t1 - t0), 4),
    }
    if a.json:
        print(json.dumps(out, indent=1))
    else:
        for k, v in out.items():
            print(f"{k:<32} {v:.4e}" if k == "pot" else f"{k:<32} {v}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
