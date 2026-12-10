"""Command-line tools.

``ifbeam <command> ...`` and the standalone equivalents ``ifbeam-var``,
``ifbeam-bundle``, ``ifbeam-event``, ``ifbeam-status``, ``ifbeam-catalog``,
``ifbeam-diag``. Settings resolve as: command line > environment > .env >
config file > defaults.

Exit status: 0 success, 1 no data / unhealthy, 2 usage error,
3 SSO failure, 4 server or connection error.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import logging
import math
import sys
import time
from typing import Any, Dict, Iterable, List, Optional, Sequence

from ._version import __version__
from .analysis import downsample, summarize
from .config import load_settings
from .errors import ConnectionFailed, HTTPError, IFBeamError, SSOError
from .models import Measurement
from .timeutil import format_time, parse_time

EXIT_OK, EXIT_NODATA, EXIT_USAGE, EXIT_SSO, EXIT_SERVER = 0, 1, 2, 3, 4
FORMATS = ("table", "csv", "json", "jsonl")


# ----------------------------------------------------------------- options
def _common(p: argparse.ArgumentParser, output: bool = True) -> None:
    g = p.add_argument_group("connection and configuration")
    g.add_argument("--url", action="append", metavar="URL",
                   help="data server base URL, repeatable for failover ($IFBEAM_URLS; "
                        "default ifb-data, dbdata3vm, dbweb-a)")
    g.add_argument("--timeout", type=float, help="HTTP timeout, seconds ($IFBEAM_TIMEOUT; 120)")
    g.add_argument("--retries", type=int, help="retries per host ($IFBEAM_RETRIES; 2)")
    g.add_argument("--config", metavar="FILE", help="YAML config file ($IFBEAM_CONFIG)")
    g.add_argument("--env-file", metavar="FILE", help=".env file (default ./.env, ~/.fermi_ifbeam.env)")
    g.add_argument("--no-env-file", action="store_true", help="ignore .env files")
    g.add_argument("--cache", dest="cache", action="store_true", default=None,
                   help="use the local response cache ($IFBEAM_CACHE)")
    g.add_argument("--no-cache", dest="cache", action="store_false", help="disable the cache")
    g.add_argument("--cache-url", help="SQLAlchemy URL of the cache ($IFBEAM_CACHE_URL)")
    g.add_argument("--no-native", action="store_true", help="do not use the C++ parser")
    g.add_argument("-d", "--debug", action="store_true", help="log HTTP requests")
    g.add_argument("-V", "--version", action="version", version=f"%(prog)s {__version__}")
    if output:
        o = p.add_argument_group("output")
        o.add_argument("-f", "--format", choices=FORMATS, default=None,
                       help="output format (default: table on a terminal, csv otherwise)")
        o.add_argument("-o", "--output", metavar="FILE", help="write to FILE instead of stdout")
        o.add_argument("--tz", help="time zone for printed times: UTC, local, or IANA name ($IFBEAM_TZ; UTC)")
        o.add_argument("--naive-tz", help="zone of input times without offset ($IFBEAM_NAIVE_TZ; "
                                          "America/Chicago, as the server)")
        o.add_argument("--max-rows", type=int, default=None, help="print at most N rows (evenly thinned)")
        o.add_argument("--elements", type=int, default=None, metavar="N",
                       help="table format: show at most N array elements (default 8)")


def _sso_opts(p: argparse.ArgumentParser) -> None:
    g = p.add_argument_group("SSO (catalogue commands)")
    g.add_argument("--app-url", help="web application URL ($IFBEAM_APP_URL)")
    g.add_argument("--sso-auth", choices=("cookie", "password", "kerberos", "yubikey"),
                   help="SSO method ($IFBEAM_SSO_AUTH or $FERMI_SSO_AUTH; cookie)")
    g.add_argument("-c", "--cookie-file", help="SSO cookie jar ($IFBEAM_SSO_COOKIE_FILE; ~/.fermi_sso.cookies)")
    g.add_argument("-u", "--sso-user", help="account for --sso-auth password ($FERMI_USER)")


def _time_opts(p: argparse.ArgumentParser, interval: bool = True) -> None:
    g = p.add_argument_group("time selection",
                             "times: epoch seconds, ISO-8601 (naive = America/Chicago), "
                             "relative (-30s, -5m, -2h, -1d), now, today, yesterday")
    g.add_argument("-t", "--time", help="single time: sample nearest to it (default: latest)")
    if interval:
        g.add_argument("--t0", "--from", dest="t0", help="interval start")
        g.add_argument("--t1", "--to", dest="t1", help="interval end (default now)")
        g.add_argument("--last", metavar="DURATION",
                       help="interval of this length ending now (or at --t1), e.g. 1h")


def _settings(args: argparse.Namespace):
    overrides = {
        "urls": args.url,
        "timeout": args.timeout,
        "retries": args.retries,
        "cache_enabled": args.cache,
        "cache_url": args.cache_url,
        "use_native": False if args.no_native else None,
        "tz": getattr(args, "tz", None),
        "naive_tz": getattr(args, "naive_tz", None),
        "app_url": getattr(args, "app_url", None),
        "sso_auth": getattr(args, "sso_auth", None),
        "sso_cookie_file": getattr(args, "cookie_file", None),
        "sso_user": getattr(args, "sso_user", None),
    }
    return load_settings(overrides, config_file=args.config, env_file=args.env_file,
                         use_env_file=not args.no_env_file)


def _client(args):
    from .client import IFBeamClient
    return IFBeamClient(_settings(args))


def _interval(args, settings):
    from .timeutil import parse_duration
    now = time.time()
    if getattr(args, "last", None):
        t1 = parse_time(args.t1, now, settings.naive_tz) if args.t1 else now
        return t1 - parse_duration(args.last), t1
    if getattr(args, "t0", None):
        return (parse_time(args.t0, now, settings.naive_tz),
                parse_time(args.t1, now, settings.naive_tz) if args.t1 else now)
    if getattr(args, "t1", None):
        raise SystemExit("--t1 needs --t0 or --last")
    return None


# ------------------------------------------------------------------ output
class Out:
    def __init__(self, args, settings):
        self.fmt = args.format or ("table" if (sys.stdout.isatty() and not args.output) else "csv")
        self.tz = settings.tz
        self.fh = open(args.output, "w", newline="") if args.output else sys.stdout
        self.max_rows = args.max_rows
        self.elements = args.elements if args.elements is not None else 8

    def close(self):
        if self.fh is not sys.stdout:
            self.fh.close()

    def measurements(self, rows: Sequence[Measurement]) -> None:
        if self.max_rows:
            rows = downsample(rows, self.max_rows)
        if self.fmt in ("json", "jsonl"):
            dicts = [r.to_dict(self.tz) for r in rows]
            self.records(dicts)
            return
        if self.fmt == "csv":
            w = csv.writer(self.fh)
            w.writerow(["event", "name", "time", "clock_ms", "units", "values"])
            for r in rows:
                w.writerow([r.event, r.name, format_time(r.time, self.tz), r.clock_ms, r.units]
                           + [_num(v) for v in r.values])
            return
        table = []
        for r in rows:
            vals = list(r.values)
            if len(vals) == 1:
                vtxt = _num(vals[0])
            else:
                shown = ", ".join(_num(v) for v in vals[:self.elements])
                more = f", ... ({len(vals)})" if len(vals) > self.elements else ""
                vtxt = f"[{shown}{more}]"
            table.append({"time": format_time(r.time, self.tz), "event": r.event, "name": r.name,
                          "units": r.units, "value": vtxt})
        self.table(table, ["time", "event", "name", "units", "value"])

    def records(self, recs: List[Dict[str, Any]], columns: Optional[List[str]] = None) -> None:
        if self.fmt == "json":
            json.dump(recs, self.fh, indent=1, default=str)
            self.fh.write("\n")
        elif self.fmt == "jsonl":
            for r in recs:
                self.fh.write(json.dumps(r, default=str) + "\n")
        elif self.fmt == "csv":
            cols = columns or (list(recs[0].keys()) if recs else [])
            w = csv.DictWriter(self.fh, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            for r in recs:
                w.writerow({k: _cell(r.get(k)) for k in cols})
        else:
            self.table(recs, columns)

    def obj(self, d: Any) -> None:
        if self.fmt in ("json", "jsonl"):
            json.dump(d, self.fh, indent=1 if self.fmt == "json" else None, default=str)
            self.fh.write("\n")
        else:
            for k, v in (d.items() if isinstance(d, dict) else enumerate(d)):
                self.fh.write(f"{k:<24} {_cell(v)}\n")

    def table(self, recs: List[Dict[str, Any]], columns: Optional[List[str]] = None) -> None:
        cols = columns or (list(recs[0].keys()) if recs else [])
        cells = [[_cell(r.get(c)) for c in cols] for r in recs]
        widths = [max([len(c)] + [len(row[i]) for row in cells]) for i, c in enumerate(cols)]
        self.fh.write("  ".join(c.upper().ljust(w) for c, w in zip(cols, widths)).rstrip() + "\n")
        for row in cells:
            self.fh.write("  ".join(v.ljust(w) for v, w in zip(row, widths)).rstrip() + "\n")


def _num(v: float) -> str:
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return ""
    return repr(float(v)) if abs(v) >= 1e-3 or v == 0 else f"{v:.6g}"


def _cell(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, float):
        return _num(v)
    if isinstance(v, (list, tuple)):
        return " ".join(_cell(x) for x in v)
    if isinstance(v, dict):
        return json.dumps(v, default=str)
    return str(v)


# ---------------------------------------------------------------- commands
def cmd_var(args) -> int:
    c = _client(args)
    out = Out(args, c.settings)
    try:
        iv = _interval(args, c.settings)
        rows: List[Measurement] = []
        if iv is None:
            for v in args.variable:
                m = c.get_variable(v, args.event, args.time)
                if m:
                    rows.append(m)
        else:
            for v in args.variable:
                rows.extend(c.get_variable_series(v, args.event, iv[0], iv[1], bin_seconds=args.bin))
        if args.stats:
            from .analysis import group_by_name
            recs = []
            for name, rs in group_by_name(rows).items():
                s = summarize(rs, element=args.element, threshold=args.threshold, tz=out.tz)
                s["name"] = name
                recs.append(s)
            out.records(recs)
        else:
            out.measurements(rows)
        return EXIT_OK if rows else EXIT_NODATA
    finally:
        out.close()


def cmd_bundle(args) -> int:
    c = _client(args)
    out = Out(args, c.settings)
    try:
        iv = _interval(args, c.settings)
        if iv is None:
            rows = c.get_bundle(args.bundle, args.time)
            if args.device:
                from .client import _name_filter
                f = _name_filter(args.device)
                rows = [r for r in rows if f(r.name)]
        else:
            rows = c.get_bundle_series(args.bundle, iv[0], iv[1], devices=args.device)
        if args.stats:
            from .analysis import group_by_name
            out.records([dict(summarize(rs, tz=out.tz), name=n) for n, rs in group_by_name(rows).items()])
        else:
            out.measurements(rows)
        return EXIT_OK if rows else EXIT_NODATA
    finally:
        out.close()


def cmd_event(args) -> int:
    c = _client(args)
    out = Out(args, c.settings)
    try:
        if args.list:
            devs = c.list_event_devices(args.event, args.device[0] if args.device else None)
            out.records(devs, ["name", "units", "length"])
            return EXIT_OK if devs else EXIT_NODATA
        if args.last_time:
            le = c.last_event_time(args.event)
            out.obj({"event": le.event, "time": format_time(le.time, out.tz), "clock_ms": le.clock_ms,
                     "age_seconds": round(time.time() - le.time, 1)})
            return EXIT_OK
        rows = c.get_event_snapshot(args.event, args.time, devices=args.device)
        out.measurements(rows)
        return EXIT_OK if rows else EXIT_NODATA
    finally:
        out.close()


def cmd_status(args) -> int:
    c = _client(args)
    out = Out(args, c.settings)
    now = time.time()
    try:
        if args.heartbeats:
            out.records([h.to_dict(now, out.tz) for h in c.collector_heartbeats()])
        elif args.processes:
            out.records(c.collector_processes())
        elif args.files:
            out.records(c.collector_files())
        elif args.events:
            recs = [{"event": ev, "last_clock": format_time((v["clock_ms"] or 0) / 1000, out.tz),
                     "age_seconds": round(now - (v["clock_ms"] or 0) / 1000, 1),
                     "delay_ms": v["delay_ms"]} for ev, v in sorted(c.collector_events().items())]
            out.records(recs)
        elif args.quality:
            ooT = c.out_of_time_data(args.window, args.event)
            out.obj({"data_loss_24h": c.data_loss(), "logger_crosscheck": c.logger_crosscheck(),
                     "out_of_time_window_s": ooT.get("window"),
                     "out_of_time_entries": len(ooT.get("data", [])),
                     "out_of_time_devices": sorted({f"{d['event']} {d['device']}" for d in ooT.get("data", [])})[:50]})
        elif args.replication:
            out.records(c.replication_status())
        else:
            h = c.health(stale_after=args.stale_after)
            summary = {"ok": h["ok"], "checked_at": format_time(h["checked_at"], out.tz),
                       "heartbeats": h["heartbeats"], "stale_heartbeats": len(h["stale_heartbeats"]),
                       "processes": h["processes"], "not_running": len(h["not_running"])}
            for ev, age in h["event_age_seconds"].items():
                summary[f"event_age[{ev}]"] = age
            for s in h["stale_heartbeats"]:
                summary[f"stale[{s['collector']}@{s['host']}]"] = f"{s['age_seconds']} s"
            for p in h["not_running"]:
                summary[f"state[{p['collector']}@{p['host']}]"] = p["state"]
            out.obj(summary)
            return EXIT_OK if h["ok"] else EXIT_NODATA
        return EXIT_OK
    finally:
        out.close()


def cmd_catalog(args) -> int:
    from .catalog import IFBeamCatalog
    settings = _settings(args)
    cat = IFBeamCatalog(settings)
    out = Out(args, settings)
    try:
        if args.what == "bundles":
            rows = cat.list_bundles(args.pattern, args.group, args.event)
            out.records([b.to_dict() for b in rows],
                        ["name", "event", "device_count", "group", "collectable", "storage",
                         "modified_by", "modified_date"] if out.fmt in ("table", "csv") else None)
            return EXIT_OK if rows else EXIT_NODATA
        if args.what == "show":
            d = cat.get_bundle_definition(args.name)
            if out.fmt in ("table", "csv"):
                out.records([{"name": d.name, "event": d.event, "device": dev} for dev in d.devices])
            else:
                out.obj(d.to_dict())
            return EXIT_OK
        if args.what == "history":
            out.records([h.to_dict() for h in cat.bundle_history(args.name)])
            return EXIT_OK
        if args.what == "events":
            out.records([{"event": e} for e in cat.list_events()])
            return EXIT_OK
        if args.what == "whoami":
            out.obj({"user": cat.whoami(), "app_url": cat.app_url})
            return EXIT_OK
        raise SystemExit(f"unknown catalog command {args.what}")
    finally:
        out.close()


def cmd_cache(args) -> int:
    from .cache import ResponseCache
    s = _settings(args)
    cache = ResponseCache(s.cache_url, s.cache_min_age_seconds)
    out = Out(args, s)
    try:
        if args.action == "clear":
            out.obj({"removed": cache.clear(), "url": cache.url})
        else:
            out.obj(cache.stats())
        return EXIT_OK
    finally:
        out.close()


def cmd_diag(args) -> int:
    from .client import IFBeamClient, _load_native
    s = _settings(args)
    out = Out(args, s)
    report: Dict[str, Any] = {"version": __version__, "python": sys.version.split()[0]}
    native = _load_native()
    report["native_module"] = getattr(native, "version", lambda: "built")() if native else "not built"
    report["settings"] = s.as_dict(with_sources=True)
    ok = True
    try:
        if args.parse_time:
            now = time.time()
            report["parse_time"] = {t: {"epoch": parse_time(t, now, s.naive_tz),
                                        "utc": format_time(parse_time(t, now, s.naive_tz), "UTC"),
                                        "local": format_time(parse_time(t, now, s.naive_tz), s.naive_tz)}
                                    for t in args.parse_time}
        if not args.offline:
            c = IFBeamClient(s)
            report["hosts"] = c.ping()
            ok = any(h["ok"] for h in report["hosts"])
            try:
                le = c.last_event_time("e,a9")
                report["latest_e,a9"] = {"time": format_time(le.time, s.tz),
                                         "age_seconds": round(time.time() - le.time, 1)}
            except IFBeamError as exc:
                report["latest_e,a9"] = f"error: {exc}"
        if s.cache_enabled:
            from .cache import ResponseCache
            report["cache"] = ResponseCache(s.cache_url, s.cache_min_age_seconds).stats()
        if args.sso:
            from .catalog import IFBeamCatalog
            try:
                report["sso"] = {"user": IFBeamCatalog(s).whoami(), "ok": True}
            except IFBeamError as exc:
                report["sso"] = {"ok": False, "error": str(exc)}
                ok = False
        if args.format is None or out.fmt in ("table", "csv"):
            out.fmt = "json"      # nested report: JSON unless jsonl was asked for
        out.obj(report)
        return EXIT_OK if ok else EXIT_SERVER
    finally:
        out.close()


# ------------------------------------------------------------------ parsers
def _add_var(sub):
    p = sub("var", help="device values: latest, at a time, over an interval, binned",
            description="Read one or more devices on an event.")
    p.add_argument("variable", nargs="+", help="device name, e.g. E:TOR101, E:HIBTGT[], E:HIBTGT[2]")
    p.add_argument("-e", "--event", required=True, help="event, e.g. e,a9 (NuMI), e,1d (BNB), p,5000")
    _time_opts(p)
    p.add_argument("--bin", type=float, metavar="SECONDS", help="server-side averaging bin (intervals)")
    p.add_argument("--stats", action="store_true", help="print summary statistics instead of samples")
    p.add_argument("--threshold", type=float, help="with --stats: fraction/sum above this value")
    p.add_argument("--element", type=int, default=0, help="with --stats: array element (default 0)")
    _common(p)
    p.set_defaults(func=cmd_var)


def _add_bundle(sub):
    p = sub("bundle", help="all devices of a bundle at a time or over an interval")
    p.add_argument("bundle", help="bundle name, e.g. NuMI_Muon")
    _time_opts(p)
    p.add_argument("--device", action="append", help="only these devices (glob allowed), repeatable")
    p.add_argument("--stats", action="store_true", help="summary statistics per device")
    _common(p)
    p.set_defaults(func=cmd_bundle)


def _add_event(sub):
    p = sub("event", help="every device read on an event (snapshot), or the device list")
    p.add_argument("event", help="event, e.g. e,a9")
    _time_opts(p, interval=False)
    p.add_argument("--device", action="append", help="only these devices (glob allowed)")
    p.add_argument("--list", action="store_true", help="list device names, units and array lengths")
    p.add_argument("--last-time", action="store_true", help="time of the newest stored event")
    _common(p)
    p.set_defaults(func=cmd_event)


def _add_status(sub):
    p = sub("status", help="collector health, heartbeats, data quality")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--heartbeats", action="store_true", help="collector heartbeat table")
    g.add_argument("--processes", action="store_true", help="collector process table per host")
    g.add_argument("--files", action="store_true", help="last output file per collector")
    g.add_argument("--events", action="store_true", help="last arrival per event")
    g.add_argument("--quality", action="store_true", help="data loss, logger cross-check, out-of-time data")
    g.add_argument("--replication", action="store_true", help="realtime/historical DB latest timestamps")
    p.add_argument("--stale-after", type=float, default=120.0, help="heartbeat age counted as stale (s)")
    p.add_argument("--window", type=float, default=86400, help="--quality out-of-time window (s)")
    p.add_argument("--event", help="--quality: restrict out-of-time data to this event")
    _common(p)
    _sso_opts(p)
    p.set_defaults(func=cmd_status)


def _add_catalog(sub):
    p = sub("catalog", help="bundle catalogue from the SSO-protected web app")
    p.add_argument("what", choices=("bundles", "show", "history", "events", "whoami"))
    p.add_argument("name", nargs="?", help="bundle name for show/history")
    p.add_argument("--pattern", help="bundles: regex on the name")
    p.add_argument("--group", help="bundles: group (NuMI, uBooNe or BNB, DUNE, NOvA, SBND, MCenter, Gm2, root, ...)")
    p.add_argument("--event", help="bundles: event")
    _common(p)
    _sso_opts(p)
    p.set_defaults(func=cmd_catalog)


def _add_cache(sub):
    p = sub("cache", help="inspect or clear the local response cache")
    p.add_argument("action", choices=("stats", "clear"))
    _common(p)
    p.set_defaults(func=cmd_cache)


def _add_diag(sub):
    p = sub("diag", help="diagnostics: resolved settings, host reachability, SSO check")
    p.add_argument("--sso", action="store_true", help="also check the SSO login to the web app")
    p.add_argument("--offline", action="store_true", help="do not contact any server")
    p.add_argument("--parse-time", action="append", metavar="TIME", help="show how TIME is parsed")
    _common(p)
    _sso_opts(p)
    p.set_defaults(func=cmd_diag)


def _kv_floats(items, what):
    out = {}
    for it in items or []:
        name, sep, val = it.partition("=")
        if not sep:
            raise ValueError(f"{what} must be TYPE=MS, got {it!r}")
        out[name.strip()] = float(val)
    return out


def cmd_spills(args) -> int:
    from .spills import SpillMatcher, load_spill_config, read_spill_dump, write_records
    s = _settings(args)
    from .client import IFBeamClient
    cfg = load_spill_config(args.spill_config)
    dump = read_spill_dump(args.dump, token_file=args.token_file, allow_shifted=args.allow_shifted)
    for w in dump.warnings:
        print(f"warning: {w}", file=sys.stderr)
    out = Out(args, s)
    try:
        if args.action == "info":
            info = dump.summary()
            if out.fmt in ("table", "csv"):
                out.records(info.pop("by_type_source"), ["spill_type_name", "source", "count"])
                for k, v in info.items():
                    print(f"# {k}: {v}", file=sys.stderr)
            else:
                out.obj(info)
            return EXIT_OK
        sm = SpillMatcher(IFBeamClient(s), cfg)
        types = args.types.split(",") if args.types else None
        if args.action == "calibrate":
            fits = sm.calibrate(dump, types, args.source)
            out.records(list(fits.values()),
                        ["spill_type_name", "event", "configured_ms", "fitted_ms", "drift_ms",
                         "drift_warning", "trains", "paired", "mode_fraction", "spread_ms",
                         "tdu_events", "ifbeam_events"] if out.fmt in ("table", "csv") else None)
            return EXIT_NODATA if any(f.get("drift_warning") for f in fits.values()) else EXIT_OK
        res = sm.match(dump, types, args.source, devices=args.device, bundle=args.bundle,
                       snapshot=args.snapshot, use_fitted=args.use_fitted,
                       offsets=_kv_floats(args.offset, "--offset"),
                       tolerances=_kv_floats(args.tolerance, "--tolerance"),
                       default_devices=args.defaults)
        for w in res.warnings:
            print(f"warning: {w}", file=sys.stderr)
        if args.report:
            with open(args.report, "w") as fh:
                json.dump(res.report(), fh, indent=1, default=str)
        recs = res.records(out.tz, args.status)
        if out.fmt == "table":
            keep = ["tdu_time", "spill_type_name", "ifbeam_event", "ifbeam_time", "residual_ms",
                    "status"] + [k for k in (recs[0] if recs else {}) if ":" in k][:4]
            out.table([{k: r.get(k) for k in keep} for r in recs[: args.max_rows or len(recs)]], keep)
            for name, sm_ in res.summary.items():
                print(f"# {name}: {sm_['matched']}/{sm_['tdu_events']} matched, "
                      f"{sm_['unmatched']} unmatched, {sm_['conflict']} conflict, "
                      f"{sm_['ifbeam_unpaired']} IFBeam events without TDU record, offset "
                      f"{sm_['offset_ms']} ms (fitted {sm_['fitted_ms']}), residual "
                      f"{sm_.get('residual_mean_ms')} +- {sm_.get('residual_sd_ms')} ms", file=sys.stderr)
        else:
            write_records(recs, out.fh, out.fmt)
        if not res.summary:
            return EXIT_NODATA
        return EXIT_OK if all(v["matched"] for v in res.summary.values()) else EXIT_NODATA
    finally:
        out.close()


def _add_spills(sub):
    p = sub("spills", help="match DARPA-SpillServer spill timestamps to IFBeam and look up beam data",
            description="Match NOvA TDU spill timestamps (darpa-spill-dump CSV/JSON, optionally "
                        "dts1-shifted) to IFBeam events and join IFBeam data to each spill.")
    p.add_argument("action", choices=("info", "calibrate", "match"),
                   help="info: summarise the dump; calibrate: fit offsets; match: pair and look up")
    p.add_argument("dump", help="darpa-spill-dump file (.csv or .json)")
    g = p.add_argument_group("shifted dumps")
    g.add_argument("--token-file", help="dts1 token file for a shifted dump "
                                        "($DARPA_SPILL_SHIFT_TOKEN_FILE; or $DARPA_SPILL_SHIFT_TOKEN)")
    g.add_argument("--allow-shifted", action="store_true",
                   help="use a shifted dump without its token (times keep up to the cut, 150 us, of blur)")
    m = p.add_argument_group("matching")
    m.add_argument("--spill-config", help="matching rules ($IFBEAM_SPILL_CONFIG; config/spillmatch.yaml)")
    m.add_argument("--types", help="comma list of spill types (default: every type with a rule)")
    m.add_argument("--source", action="append", help="TDU source(s) to use (default: all)")
    m.add_argument("--offset", action="append", metavar="TYPE=MS", help="override a rule's offset")
    m.add_argument("--tolerance", action="append", metavar="TYPE=MS", help="override a rule's tolerance")
    m.add_argument("--use-fitted", action="store_true", help="use the offset fitted from this dump")
    m.add_argument("--status", choices=("matched", "unmatched", "conflict"), help="only these rows")
    m.add_argument("--report", metavar="FILE", help="write the match summary (JSON) here")
    l = p.add_argument_group("data lookup")
    l.add_argument("--device", action="append", help="device to join to each spill (repeatable; E:HP121[3] ok)")
    l.add_argument("--defaults", action="store_true", help="add each rule's default devices (toroids)")
    l.add_argument("--bundle", help="join every device of this bundle")
    l.add_argument("--snapshot", action="store_true", help="join the full event snapshot (max_snapshots spills)")
    _common(p)
    p.set_defaults(func=cmd_spills)


_ADDERS = {"spills": _add_spills, "var": _add_var, "bundle": _add_bundle, "event": _add_event, "status": _add_status,
           "catalog": _add_catalog, "cache": _add_cache, "diag": _add_diag}


def build_parser(only: Optional[str] = None) -> argparse.ArgumentParser:
    epilog = ("Settings resolve as: command line > environment > .env > config/ifbeam.yaml > "
              "defaults. See ifbeam(1).")
    if only:
        parser = argparse.ArgumentParser(prog=f"ifbeam-{only}", epilog=epilog)

        def sub(name, **kw):
            parser.description = kw.get("description") or kw.get("help")
            return parser
        _ADDERS[only](sub)
        return parser
    parser = argparse.ArgumentParser(prog="ifbeam", description="Fermilab IFBeam data server client",
                                     epilog=epilog)
    parser.add_argument("-V", "--version", action="version", version=f"%(prog)s {__version__}")
    subs = parser.add_subparsers(dest="command", metavar="command")
    subs.required = True

    def sub(name, **kw):
        return subs.add_parser(name, epilog=epilog, **kw)
    for add in _ADDERS.values():
        add(sub)
    return parser


_TIME_OPTS = {"-t", "--time", "--t0", "--from", "--t1", "--to", "--last"}


def _join_time_values(argv: Sequence[str]) -> List[str]:
    """argparse treats '-1h' as an option; attach such values to their
    time option ('--t0 -1h' -> '--t0=-1h')."""
    out: List[str] = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in _TIME_OPTS and i + 1 < len(argv) and argv[i + 1].startswith("-") \
                and len(argv[i + 1]) > 1 and (argv[i + 1][1].isdigit() or argv[i + 1][1] == "."):
            out.append(f"{a}={argv[i + 1]}")
            i += 2
            continue
        out.append(a)
        i += 1
    return out


def _spill_error():
    from .spills import SpillError
    return SpillError


def run(argv: Optional[Sequence[str]] = None, only: Optional[str] = None) -> int:
    parser = build_parser(only)
    argv = _join_time_values(list(sys.argv[1:] if argv is None else argv))
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if getattr(args, "debug", False) else logging.WARNING,
                        format="%(levelname)s %(name)s: %(message)s")
    try:
        return args.func(args)
    except SSOError as exc:
        print(f"SSO error: {exc}", file=sys.stderr)
        return EXIT_SSO
    except _spill_error() as exc:
        print(f"spill error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    except (ConnectionFailed, HTTPError) as exc:
        print(f"server error: {exc}", file=sys.stderr)
        return EXIT_SERVER
    except (ValueError, KeyError) as exc:
        print(f"usage error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    except IFBeamError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_SERVER
    except BrokenPipeError:
        return EXIT_OK
    except KeyboardInterrupt:
        return 130


def main() -> None:
    sys.exit(run())


def main_var() -> None:
    sys.exit(run(only="var"))


def main_bundle() -> None:
    sys.exit(run(only="bundle"))


def main_event() -> None:
    sys.exit(run(only="event"))


def main_status() -> None:
    sys.exit(run(only="status"))


def main_catalog() -> None:
    sys.exit(run(only="catalog"))


def main_spills() -> None:
    sys.exit(run(only="spills"))


def main_diag() -> None:
    sys.exit(run(only="diag"))


if __name__ == "__main__":
    main()
