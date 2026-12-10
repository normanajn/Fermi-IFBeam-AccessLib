"""MCP server for the IFBeam data server (read only).

Run ``ifbeam-mcp`` (stdio, for Claude Code) or
``ifbeam-mcp --transport streamable-http --port 8765``.

Every tool is read only: nothing here can change collector, bundle or
alert state on the server. Results are capped at ``mcp_max_rows`` rows
(default 2000); pass ``output_file`` to write the complete result as CSV
or JSON on the local disk and receive only a summary.
"""
from __future__ import annotations

import argparse
import csv
import json
import logging
import os
import sys
import time
from typing import Any, Dict, List, Optional

from ._version import __version__
from .analysis import downsample, group_by_name, summarize
from .config import Settings, load_settings
from .errors import IFBeamError, SSOError
from .models import Measurement
from .timeutil import format_time, parse_time

INSTRUCTIONS = """\
IFBeam is Fermilab's beam-instrumentation database (NuMI, BNB, Muon Campus,
test beams, ProtoDUNE): ACNET device readings stored per accelerator event.

Vocabulary: a device/variable is an ACNET name like E:TOR101 (NuMI toroid,
units E12 protons). Array devices end in [] (E:HIBTGT[]); select one element
with E:HIBTGT[2]. An event is when it was read: e,a9 = NuMI spill,
e,1d = BNB spill, p,5000 = every 5 s, z,pdune = ProtoDUNE (external).
A bundle is a named set of devices on one event (NuMI_Muon, NuMI_Physics_A9).

Times: epoch seconds, ISO-8601 (no offset = America/Chicago, like the web
UI; append Z or +00:00 for UTC), or relative (-30s, -5m, -2h, -1d, now).
Use ifbeam_parse_time when unsure how a time will be read.

Size before you fetch: a 1 Hz device is ~3600 rows/hour; NuMI_Physics_A9 is
~1 MB per 2 minutes. For long spans use bin_seconds (server-side averaging)
or ifbeam_series_stats, and output_file for complete data.
Device lists: ifbeam_list_event_devices(event). Bundle catalogue tools
(ifbeam_list_bundles, ifbeam_get_bundle_definition, ifbeam_bundle_history,
ifbeam_list_events) need a Fermilab SSO cookie jar; the data tools do not.
Spill matching: ifbeam_spill_dump_info, ifbeam_calibrate_spills and
ifbeam_match_spills read darpa-spill-dump files (NOvA TDU timestamps) and
pair each spill with its IFBeam event. Shifted dumps need a token FILE path;
never ask for or pass the token text.
All tools are read only.
"""


def _settings_from_env() -> Settings:
    return load_settings(config_file=os.environ.get("IFBEAM_CONFIG"))


class IFBeamTools:
    """Tool implementations, kept independent of the MCP SDK for testing."""

    def __init__(self, settings: Optional[Settings] = None, client=None, catalog=None):
        self.settings = settings or _settings_from_env()
        self._client = client
        self._catalog = catalog

    @property
    def client(self):
        if self._client is None:
            from .client import IFBeamClient
            self._client = IFBeamClient(self.settings)
        return self._client

    @property
    def catalog(self):
        if self._catalog is None:
            from .catalog import IFBeamCatalog
            self._catalog = IFBeamCatalog(self.settings)
        return self._catalog

    # ------------------------------------------------------------ helpers
    @property
    def tz(self) -> str:
        return self.settings.tz

    def _rows_result(self, rows: List[Measurement], max_rows: Optional[int],
                     output_file: Optional[str], query: Dict[str, Any]) -> Dict[str, Any]:
        limit = max_rows or self.settings.mcp_max_rows
        res: Dict[str, Any] = {"query": query, "total_rows": len(rows)}
        if rows:
            res["first_time"] = format_time(rows[0].time, self.tz)
            res["last_time"] = format_time(rows[-1].time, self.tz)
        if output_file:
            path = os.path.abspath(os.path.expanduser(output_file))
            _write_rows(rows, path, self.tz)
            res["output_file"] = path
            res["devices"] = sorted({r.name for r in rows})[:200]
            return res
        shown = downsample(rows, limit)
        if len(shown) < len(rows):
            res["note"] = (f"{len(rows)} rows thinned to {len(shown)} (every "
                           f"{-(-len(rows) // limit)}th); use bin_seconds, a shorter "
                           "interval, or output_file for all rows")
        res["rows"] = [_compact(r, self.tz) for r in shown]
        return res

    def _t(self, t):
        return None if t in (None, "") else parse_time(t, naive_tz=self.settings.naive_tz)

    # -------------------------------------------------------------- tools
    def get_variable(self, variable: str, event: str, time: Optional[str] = None) -> Dict[str, Any]:
        m = self.client.get_variable(variable, event, self._t(time))
        if m is None:
            return {"found": False, "variable": variable, "event": event,
                    "hint": "check the name with ifbeam_list_event_devices; arrays need []"}
        return dict(found=True, **_compact(m, self.tz))

    def get_series(self, variable: str, event: str, t0: str, t1: Optional[str] = None,
                   bin_seconds: Optional[float] = None, max_points: Optional[int] = None,
                   output_file: Optional[str] = None) -> Dict[str, Any]:
        a, b = self._t(t0), self._t(t1) or time.time()
        rows = self.client.get_variable_series(variable, event, a, b, bin_seconds=bin_seconds)
        res = self._rows_result(rows, max_points, output_file,
                                {"variable": variable, "event": event, "t0": format_time(a, self.tz),
                                 "t1": format_time(b, self.tz), "bin_seconds": bin_seconds})
        res["stats"] = summarize(rows, tz=self.tz) if rows else None
        return res

    def series_stats(self, variable: str, event: str, t0: str, t1: Optional[str] = None,
                     threshold: Optional[float] = None, element: int = 0) -> Dict[str, Any]:
        a, b = self._t(t0), self._t(t1) or time.time()
        rows = self.client.get_variable_series(variable, event, a, b)
        s = summarize(rows, element=element, threshold=threshold, tz=self.tz)
        s.update(variable=variable, event=event, t0=format_time(a, self.tz), t1=format_time(b, self.tz))
        return s

    def get_bundle(self, bundle: str, time: Optional[str] = None,
                   devices: Optional[List[str]] = None) -> Dict[str, Any]:
        rows = self.client.get_bundle(bundle, self._t(time))
        if devices:
            from .client import _name_filter
            f = _name_filter(devices)
            rows = [r for r in rows if f(r.name)]
        return self._rows_result(rows, None, None, {"bundle": bundle, "time": time})

    def get_bundle_series(self, bundle: str, t0: str, t1: Optional[str] = None,
                          devices: Optional[List[str]] = None, max_rows: Optional[int] = None,
                          output_file: Optional[str] = None) -> Dict[str, Any]:
        a, b = self._t(t0), self._t(t1) or time.time()
        if b - a > 6 * 3600 and not output_file:
            return {"error": "interval longer than 6 h: pass output_file, narrow the interval, "
                             "or use ifbeam_get_series with bin_seconds for single devices"}
        rows = self.client.get_bundle_series(bundle, a, b, devices=devices)
        res = self._rows_result(rows, max_rows, output_file,
                                {"bundle": bundle, "t0": format_time(a, self.tz),
                                 "t1": format_time(b, self.tz), "devices": devices})
        res["per_device"] = {n: summarize(rs, tz=self.tz) for n, rs in group_by_name(rows).items()} \
            if rows and len(group_by_name(rows)) <= 100 else None
        return res

    def event_snapshot(self, event: str, time: Optional[str] = None,
                       devices: Optional[List[str]] = None, max_rows: Optional[int] = None) -> Dict[str, Any]:
        rows = self.client.get_event_snapshot(event, self._t(time), devices=devices)
        return self._rows_result(rows, max_rows, None, {"event": event, "time": time, "devices": devices})

    def list_event_devices(self, event: str, pattern: Optional[str] = None) -> Dict[str, Any]:
        devs = self.client.list_event_devices(event, pattern)
        return {"event": event, "pattern": pattern, "count": len(devs), "devices": devs[:2000]}

    def last_event_time(self, event: str) -> Dict[str, Any]:
        le = self.client.last_event_time(event)
        return {"event": le.event, "time": format_time(le.time, self.tz), "clock_ms": le.clock_ms,
                "age_seconds": round(time.time() - le.time, 1)}

    def collector_status(self, detail: str = "summary", stale_after: float = 120.0) -> Dict[str, Any]:
        c, now = self.client, time.time()
        if detail == "summary":
            return c.health(stale_after)
        if detail == "heartbeats":
            return {"heartbeats": [h.to_dict(now, self.tz) for h in c.collector_heartbeats()]}
        if detail == "processes":
            return {"processes": c.collector_processes()}
        if detail == "files":
            return {"files": c.collector_files()}
        if detail == "events":
            return {"events": c.collector_events()}
        if detail == "replication":
            return {"replication": c.replication_status()}
        return {"error": "detail must be summary|heartbeats|processes|files|events|replication"}

    def data_quality(self, window: float = 86400, event: Optional[str] = None) -> Dict[str, Any]:
        c = self.client
        oot = c.out_of_time_data(window, event)
        return {"data_loss_24h": c.data_loss(), "logger_crosscheck": c.logger_crosscheck(),
                "out_of_time": {"window": oot.get("window"), "entries": oot.get("data", [])[:200],
                                "total_entries": len(oot.get("data", []))}}

    def spill_time(self, time: Optional[str] = None, spill_type: str = "a9",
                   beamline: str = "numimon") -> Dict[str, Any]:
        return self.client.spill_time(self._t(time), spill_type, beamline)

    def list_bundles(self, pattern: Optional[str] = None, group: Optional[str] = None,
                     event: Optional[str] = None) -> Dict[str, Any]:
        rows = self.catalog.list_bundles(pattern, group, event)
        return {"count": len(rows), "bundles": [b.to_dict() for b in rows]}

    def get_bundle_definition(self, name: str) -> Dict[str, Any]:
        return self.catalog.get_bundle_definition(name).to_dict()

    def bundle_history(self, name: str) -> Dict[str, Any]:
        return {"bundle": name, "history": [h.to_dict() for h in self.catalog.bundle_history(name)]}

    def list_events(self) -> Dict[str, Any]:
        from .events import known_events
        known = known_events()
        try:
            live = self.catalog.list_events()
            source = "web app Data Browser (live)"
        except SSOError as exc:
            live, source = list(known), f"static table (SSO unavailable: {exc})"
        return {"source": source,
                "events": [{"event": e, **known.get(e, {"description": "not documented"})} for e in live]}

    # ------------------------------------------------------- spill matching
    def _dump(self, path, token_file, allow_shifted):
        from .spills import read_spill_dump
        return read_spill_dump(os.path.expanduser(path), token_file=token_file,
                               allow_shifted=allow_shifted)

    def _spill_matcher(self):
        from .spills import SpillMatcher, load_spill_config
        return SpillMatcher(self.client, load_spill_config())

    def spill_dump_info(self, path: str, token_file: Optional[str] = None,
                        allow_shifted: bool = False) -> Dict[str, Any]:
        return self._dump(path, token_file, allow_shifted).summary()

    def calibrate_spills(self, path: str, token_file: Optional[str] = None,
                         allow_shifted: bool = False, types: Optional[List[str]] = None) -> Dict[str, Any]:
        d = self._dump(path, token_file, allow_shifted)
        return {"shift_state": d.shift_state, "fits": self._spill_matcher().calibrate(d, types)}

    def match_spills(self, path: str, token_file: Optional[str] = None, allow_shifted: bool = False,
                     types: Optional[List[str]] = None, devices: Optional[List[str]] = None,
                     default_devices: bool = False, bundle: Optional[str] = None,
                     snapshot: bool = False, use_fitted: bool = False,
                     max_rows: Optional[int] = None, output_file: Optional[str] = None) -> Dict[str, Any]:
        from .spills import write_records
        d = self._dump(path, token_file, allow_shifted)
        res = self._spill_matcher().match(d, types, devices=devices, bundle=bundle, snapshot=snapshot,
                                          use_fitted=use_fitted, default_devices=default_devices)
        out = res.report()
        recs = res.records(self.tz)
        out["total_rows"] = len(recs)
        if output_file:
            path_out = os.path.abspath(os.path.expanduser(output_file))
            fmt = "json" if path_out.endswith(".json") else "jsonl" if path_out.endswith(".jsonl") else "csv"
            write_records(recs, path_out, fmt)
            out["output_file"] = path_out
            return out
        limit = max_rows or self.settings.mcp_max_rows
        if len(recs) > limit:
            step = -(-len(recs) // limit)
            out["note"] = (f"{len(recs)} rows thinned to every {step}th; use output_file for all rows")
            recs = recs[::step]
        out["rows"] = recs
        return out

    def parse_time(self, time_text: str) -> Dict[str, Any]:
        t = parse_time(time_text, naive_tz=self.settings.naive_tz)
        return {"input": time_text, "epoch": t, "utc": format_time(t, "UTC"),
                "chicago": format_time(t, "America/Chicago"), "naive_tz": self.settings.naive_tz}

    def current_context(self) -> Dict[str, Any]:
        from .client import _load_native
        return {"version": __version__, "settings": self.settings.as_dict(),
                "native_parser": bool(_load_native()), "hosts": self.client.ping()}


def _compact(m: Measurement, tz: str) -> Dict[str, Any]:
    d = {"name": m.name, "event": m.event, "time": format_time(m.time, tz), "units": m.units}
    if m.is_vector:
        d["values"] = list(m.values)
    else:
        d["value"] = m.value
    return d


def _write_rows(rows: List[Measurement], path: str, tz: str) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    if path.endswith((".json", ".jsonl")):
        with open(path, "w") as fh:
            if path.endswith(".jsonl"):
                for r in rows:
                    fh.write(json.dumps(r.to_dict(tz)) + "\n")
            else:
                json.dump([r.to_dict(tz) for r in rows], fh)
        return
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["event", "name", "time", "clock_ms", "units", "values"])
        for r in rows:
            w.writerow([r.event, r.name, format_time(r.time, tz), r.clock_ms, r.units, *r.values])


# ------------------------------------------------------------------ server
def _read_only():
    try:
        from mcp.types import ToolAnnotations
    except ImportError:  # pragma: no cover
        return None
    for kw in ({"read_only_hint": True, "open_world_hint": True},
               {"readOnlyHint": True, "openWorldHint": True}):
        try:
            return ToolAnnotations(**kw)
        except Exception:
            continue
    return None


def build_server(tools: Optional[IFBeamTools] = None):
    try:
        from mcp.server.mcpserver import MCPServer as Server
    except ImportError:
        from mcp.server.fastmcp import FastMCP as Server
    tools = tools or IFBeamTools()
    server = Server(name="ifbeam", instructions=INSTRUCTIONS)
    ann = _read_only()

    def tool(fn):
        kwargs = {"name": fn.__name__}
        if ann is not None:
            kwargs["annotations"] = ann
        return server.tool(**kwargs)(fn)

    def guard(call):
        try:
            return call()
        except SSOError as exc:
            return {"error": f"SSO: {exc}", "hint": "refresh ~/.fermi_sso.cookies with fermi-sso-probe"}
        except IFBeamError as exc:
            return {"error": str(exc)}
        except ValueError as exc:
            return {"error": f"bad argument: {exc}"}

    @tool
    def ifbeam_get_variable(variable: str, event: str, time: Optional[str] = None) -> dict:
        """Value of one device on an event at the occurrence nearest `time`
        (latest if omitted). variable e.g. 'E:TOR101', 'E:HIBTGT[]' (whole
        array) or 'E:HIBTGT[2]' (one element); event e.g. 'e,a9'."""
        return guard(lambda: tools.get_variable(variable, event, time))

    @tool
    def ifbeam_get_series(variable: str, event: str, t0: str, t1: Optional[str] = None,
                          bin_seconds: Optional[float] = None, max_points: Optional[int] = None,
                          output_file: Optional[str] = None) -> dict:
        """Time series of one device between t0 and t1 (default now), with
        summary stats. bin_seconds averages server-side (use for spans over
        ~1 h). Rows are thinned to max_points (default 2000); output_file
        (.csv/.json/.jsonl) writes every row locally."""
        return guard(lambda: tools.get_series(variable, event, t0, t1, bin_seconds, max_points, output_file))

    @tool
    def ifbeam_series_stats(variable: str, event: str, t0: str, t1: Optional[str] = None,
                            threshold: Optional[float] = None, element: int = 0) -> dict:
        """count/mean/std/min/max/sum of a device over [t0, t1]. With
        threshold also fraction_above and sum_above (e.g. E:TOR101 with
        threshold 0.5 gives beam-on fraction and protons on target in E12)."""
        return guard(lambda: tools.series_stats(variable, event, t0, t1, threshold, element))

    @tool
    def ifbeam_get_bundle(bundle: str, time: Optional[str] = None,
                          devices: Optional[List[str]] = None) -> dict:
        """All devices of a bundle at the event nearest `time` (default two
        minutes ago, since the newest event is still being stored). devices
        filters by name or glob ('E:MM*')."""
        return guard(lambda: tools.get_bundle(bundle, time, devices))

    @tool
    def ifbeam_get_bundle_series(bundle: str, t0: str, t1: Optional[str] = None,
                                 devices: Optional[List[str]] = None, max_rows: Optional[int] = None,
                                 output_file: Optional[str] = None) -> dict:
        """Every reading of a bundle in [t0, t1] with per-device stats.
        Large: NuMI_Physics_A9 is ~1 MB per 2 min. Filter with devices and
        use output_file for complete data; spans > 6 h require output_file."""
        return guard(lambda: tools.get_bundle_series(bundle, t0, t1, devices, max_rows, output_file))

    @tool
    def ifbeam_event_snapshot(event: str, time: Optional[str] = None,
                              devices: Optional[List[str]] = None, max_rows: Optional[int] = None) -> dict:
        """Every device read on an event at one occurrence (e,a9 has ~600
        devices). Filter with devices globs, e.g. ['E:TOR*', 'E:HP*']."""
        return guard(lambda: tools.event_snapshot(event, time, devices, max_rows))

    @tool
    def ifbeam_list_event_devices(event: str, pattern: Optional[str] = None) -> dict:
        """Device names (with units and array length) read on an event;
        pattern is a glob such as 'E:MM*'. Use this to find device names."""
        return guard(lambda: tools.list_event_devices(event, pattern))

    @tool
    def ifbeam_last_event_time(event: str) -> dict:
        """Time of the newest stored occurrence of an event and its age;
        a large age on e,a9 or e,1d means no beam or a collection problem."""
        return guard(lambda: tools.last_event_time(event))

    @tool
    def ifbeam_collector_status(detail: str = "summary", stale_after: float = 120.0) -> dict:
        """Collector health. detail: summary (ok flag, stale heartbeats,
        stopped processes, per-event age), heartbeats, processes, files,
        events, replication (realtime/historical DB latest timestamps)."""
        return guard(lambda: tools.collector_status(detail, stale_after))

    @tool
    def ifbeam_data_quality(window: float = 86400, event: Optional[str] = None) -> dict:
        """Data loss over 24 h, IFBeam vs ACNET data-logger count cross-check,
        and devices stored with out-of-window clocks over `window` seconds."""
        return guard(lambda: tools.data_quality(window, event))

    @tool
    def ifbeam_spill_time(time: Optional[str] = None, spill_type: str = "a9",
                          beamline: str = "numimon") -> dict:
        """Nearest spill to `time` from the beam-monitor service
        (beamline numimon with spill_type a9, or bnbmon with 1d)."""
        return guard(lambda: tools.spill_time(time, spill_type, beamline))

    @tool
    def ifbeam_list_bundles(pattern: Optional[str] = None, group: Optional[str] = None,
                            event: Optional[str] = None) -> dict:
        """Bundle catalogue (SSO): name, event, device count, group,
        collectable, storage, hosts. pattern is a regex on the name. group is
        one of NuMI, uBooNe (BNB bundles; 'BNB' is accepted), DUNE, NOvA, SBND,
        MCenter, Gm2, Emphatic, NobleDetector, root (collector configs)."""
        return guard(lambda: tools.list_bundles(pattern, group, event))

    @tool
    def ifbeam_get_bundle_definition(name: str) -> dict:
        """Devices, event and collection settings of one bundle (SSO)."""
        return guard(lambda: tools.get_bundle_definition(name))

    @tool
    def ifbeam_bundle_history(name: str) -> dict:
        """Change history of one bundle (SSO)."""
        return guard(lambda: tools.bundle_history(name))

    @tool
    def ifbeam_list_events() -> dict:
        """Known events with descriptions (live list needs SSO; falls back
        to the static table)."""
        return guard(tools.list_events)

    @tool
    def ifbeam_spill_dump_info(path: str, token_file: Optional[str] = None,
                               allow_shifted: bool = False) -> dict:
        """Summarise a darpa-spill-dump file (NOvA TDU spill timestamps, CSV or
        JSON): time span, counts per spill type and TDU source, and whether it
        is dts1-shifted. A shifted file needs token_file (a path; never pass
        the token itself) or allow_shifted=true."""
        return guard(lambda: tools.spill_dump_info(path, token_file, allow_shifted))

    @tool
    def ifbeam_calibrate_spills(path: str, token_file: Optional[str] = None,
                                allow_shifted: bool = False, types: Optional[List[str]] = None) -> dict:
        """Fit the IFBeam-minus-TDU time offset per spill type from a dump
        (NUMI->e,a9 ~0 ms, BNB_TCLK->e,1d ~-35.41 ms, ACCEL_ONE_HZ_TCLK->e,8f
        ~0 ms) and compare with the configured values (drift_warning)."""
        return guard(lambda: tools.calibrate_spills(path, token_file, allow_shifted, types))

    @tool
    def ifbeam_match_spills(path: str, token_file: Optional[str] = None, allow_shifted: bool = False,
                            types: Optional[List[str]] = None, devices: Optional[List[str]] = None,
                            default_devices: bool = False, bundle: Optional[str] = None,
                            snapshot: bool = False, use_fitted: bool = False,
                            max_rows: Optional[int] = None, output_file: Optional[str] = None) -> dict:
        """Match each TDU spill in a darpa-spill-dump file to its IFBeam event
        (calibrated offset + tolerance, one-to-one) and join IFBeam data:
        devices (e.g. ['E:TOR101','E:HP121[3]']), default_devices (the
        beam's toroids), a bundle, or full event snapshots. Returns per-type
        match statistics and rows (thinned to max_rows); output_file
        (.csv/.json/.jsonl) writes every row."""
        return guard(lambda: tools.match_spills(path, token_file, allow_shifted, types, devices,
                                                default_devices, bundle, snapshot, use_fitted,
                                                max_rows, output_file))

    @tool
    def ifbeam_parse_time(time_text: str) -> dict:
        """Show how a time string is interpreted (epoch, UTC, Chicago)."""
        return guard(lambda: tools.parse_time(time_text))

    @tool
    def ifbeam_current_context() -> dict:
        """Library version, resolved settings and reachability of each server."""
        return guard(tools.current_context)

    return server


def main(argv: Optional[List[str]] = None) -> None:
    p = argparse.ArgumentParser(prog="ifbeam-mcp", description="Read-only MCP server for IFBeam",
                                epilog="Settings resolve as: command line > environment > .env > "
                                       "config file > defaults. See ifbeam-mcp(1).")
    p.add_argument("--transport", choices=("stdio", "streamable-http", "sse"),
                   default=os.environ.get("IFBEAM_MCP_TRANSPORT", "stdio"))
    p.add_argument("--host", default=os.environ.get("IFBEAM_MCP_HOST", "127.0.0.1"))
    p.add_argument("--port", type=int, default=int(os.environ.get("IFBEAM_MCP_PORT", "8765")))
    p.add_argument("--config", help="YAML config file ($IFBEAM_CONFIG)")
    p.add_argument("--env-file", help=".env file")
    p.add_argument("--url", action="append", help="data server URL(s)")
    p.add_argument("--max-rows", type=int, help="row cap per result ($IFBEAM_MCP_MAX_ROWS; 2000)")
    p.add_argument("--tz", help="output time zone ($IFBEAM_TZ; UTC)")
    p.add_argument("--cache", dest="cache", action="store_true", default=None)
    p.add_argument("--pid-file", default=os.environ.get("IFBEAM_MCP_PID_FILE"),
                   help="write the process id here (used by stop-ifbeam-mcp.sh)")
    p.add_argument("-V", "--version", action="version", version=f"%(prog)s {__version__}")
    a = p.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr)
    settings = load_settings({"urls": a.url, "mcp_max_rows": a.max_rows, "tz": a.tz,
                              "cache_enabled": a.cache}, config_file=a.config, env_file=a.env_file)
    if a.pid_file:
        with open(a.pid_file, "w") as fh:
            fh.write(str(os.getpid()))
    server = build_server(IFBeamTools(settings))
    try:
        if a.transport == "stdio":
            server.run()
        else:
            server.run(transport=a.transport, host=a.host, port=a.port)
    finally:
        if a.pid_file and os.path.exists(a.pid_file):
            os.unlink(a.pid_file)


if __name__ == "__main__":
    main()
