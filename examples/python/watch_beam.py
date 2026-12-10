#!/usr/bin/env python3
"""watch_beam.py -- poll the newest NuMI event and toroid reading.

Every --interval seconds prints the time and age of the newest stored
occurrence of the event (last_event_time) and the latest value of the device.
An age much larger than the spill period means no beam or a collection problem.

Example:
    ./watch_beam.py --interval 5 --count 3
    ./watch_beam.py --event e,1d --device E:TOR875 --interval 10
"""
import argparse
import sys
import time

from fermi_ifbeam import IFBeamClient, IFBeamError, format_time


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0],
                                formatter_class=argparse.RawDescriptionHelpFormatter,
                                epilog=__doc__.split("\n", 2)[2])
    p.add_argument("--event", default="e,a9", help="event (e,a9)")
    p.add_argument("--device", default="E:TOR101", help="device (E:TOR101)")
    p.add_argument("--interval", type=float, default=10.0, help="seconds between polls (10)")
    p.add_argument("--count", type=int, default=0, help="number of polls; 0 = until interrupted")
    p.add_argument("--tz", default="America/Chicago", help="zone for printed times")
    a = p.parse_args(argv)
    c = IFBeamClient()
    n = 0
    try:
        while True:
            now = time.time()
            try:
                le = c.last_event_time(a.event)
                m = c.get_variable(a.device, a.event)
                val = f"{m.value:.3f} {m.units}" if m else "no data"
                mt = format_time(m.time, a.tz) if m else "-"
                print(f"{format_time(now, a.tz)}  {a.event} newest {format_time(le.time, a.tz)} "
                      f"(age {now - le.time:6.1f} s)  {a.device} {val} at {mt}", flush=True)
            except IFBeamError as exc:
                print(f"{format_time(now, a.tz)}  error: {exc}", file=sys.stderr, flush=True)
            n += 1
            if a.count and n >= a.count:
                return 0
            time.sleep(a.interval)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
