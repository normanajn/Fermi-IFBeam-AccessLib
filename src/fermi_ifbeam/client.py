"""IFBeamClient: read access to the public IFBeam data server API.

See docs/API.md for the server behaviour this code works around:
single-time CSV is broken (so single-time queries use XML), array devices
need a '[]' suffix and cannot be indexed server side, ISO times are
interpreted as US/Central (so all times are sent as epoch seconds), and long
intervals are split into chunks.
"""
from __future__ import annotations

import fnmatch
import json
import logging
import time
from typing import Any, Dict, Iterable, Iterator, List, Mapping, Optional, Sequence

import requests

from ._version import __version__
from .config import Settings, load_settings
from .errors import (BadRequest, ConnectionFailed, HTTPError, IFBeamError, NotFound,
                     ServerError)
from .models import CollectorHeartbeat, LastEvent, Measurement
from . import parsers
from .timeutil import TimeLike, parse_time, split_interval, to_server

log = logging.getLogger("fermi_ifbeam")

_RETRY_STATUS = {503, 504}       # retried on the same host
_FAILOVER_STATUS = {502}         # gateway error: go straight to the next host


def _load_native():
    try:
        from . import _native  # built by CMake with -DIFBEAM_BUILD_PYTHON=ON
        return _native
    except ImportError:
        return None


class IFBeamClient:
    """Client for ``/ifbeam/data``, ``/ifbeam/memdb`` and ``/ifbeam/bmon``.

    Parameters
    ----------
    settings:
        a Settings object; by default resolved with load_settings()
    session:
        an existing requests.Session (e.g. a FermiSSOSession) to reuse
    **overrides:
        any Settings field, e.g. ``urls=[...]``, ``timeout=30``,
        ``cache_enabled=True``
    """

    def __init__(self, settings: Optional[Settings] = None,
                 session: Optional[requests.Session] = None, **overrides: Any):
        if settings is None:
            settings = load_settings(overrides)
        elif overrides:
            for k, v in overrides.items():
                if v is not None:
                    setattr(settings, k, v)
        self.settings = settings
        if isinstance(self.settings.urls, str):
            self.settings.urls = [self.settings.urls]
        self.urls = [u.rstrip("/") for u in self.settings.urls]
        if not self.urls:
            raise IFBeamError("no server URLs configured")
        status = self.settings.status_urls or self.settings.urls
        self.status_urls = [u.rstrip("/") for u in ([status] if isinstance(status, str) else status)]
        self._good: Dict[str, int] = {}
        self._bad_routes: set = set()      # (base, route) pairs that answered 502
        self.session = session or requests.Session()
        self.session.headers.setdefault(
            "User-Agent", self.settings.user_agent or f"fermi-ifbeam-accesslib/{__version__}")
        self.native = _load_native() if self.settings.use_native else None
        self.cache = None
        if self.settings.cache_enabled:
            from .cache import ResponseCache
            self.cache = ResponseCache(self.settings.cache_url, self.settings.cache_min_age_seconds)
        self.last_url: Optional[str] = None
        self.request_count = 0

    # ------------------------------------------------------------------ HTTP
    def _time(self, t: TimeLike, now: Optional[float] = None) -> float:
        return parse_time(t, now=now, naive_tz=self.settings.naive_tz)

    def _snapshot_time(self, t: TimeLike) -> float:
        if t is None:
            return time.time() - self.settings.snapshot_lag_seconds
        return self._time(t)

    def raw_get(self, path: str, params: Optional[Mapping[str, Any]] = None,
                cache_t1: Optional[float] = None) -> str:
        """GET ``{base}/{path}`` with failover and retries; return the body.

        ``cache_t1`` is the end of the requested interval: when the cache is
        enabled and that is old enough, the body is served from or stored to
        the cache.
        """
        params = {k: str(v) for k, v in (params or {}).items() if v is not None}
        path = path.lstrip("/")
        use_cache = self.cache is not None and self.cache.cacheable(cache_t1)
        if use_cache:
            body = self.cache.get(path, params)
            if body is not None:
                log.debug("cache hit %s %s", path, params)
                return body
        body = self._get_uncached(path, params)
        if use_cache:
            self.cache.put(path, params, cache_t1, body)
        return body

    def _bases_for(self, path: str) -> List[str]:
        route = path.split("/", 1)[0]
        urls = self.urls if route == "data" else self.status_urls
        good = self._good.get(route, 0) % len(urls)
        ordered = urls[good:] + urls[:good]
        usable = [b for b in ordered if (b, route) not in self._bad_routes]
        return usable or ordered

    def _get_uncached(self, path: str, params: Dict[str, str]) -> str:
        errors: List[str] = []
        route = path.split("/", 1)[0]
        urls = self.urls if route == "data" else self.status_urls
        for base in self._bases_for(path):
            url = f"{base}/{path}"
            for attempt in range(self.settings.retries + 1):
                try:
                    self.request_count += 1
                    r = self.session.get(url, params=params, timeout=self.settings.timeout)
                    self.last_url = r.url
                except (requests.ConnectionError, requests.Timeout) as exc:
                    errors.append(f"{base}: {type(exc).__name__}")
                    log.info("connection problem with %s (%s)", base, exc)
                else:
                    if r.status_code in _FAILOVER_STATUS:
                        errors.append(f"{base}: HTTP {r.status_code}")
                        self._bad_routes.add((base, route))
                        log.info("%s answered %s for /%s; using the next host", base,
                                 r.status_code, route)
                        break
                    if r.status_code in _RETRY_STATUS:
                        errors.append(f"{base}: HTTP {r.status_code}")
                    elif r.status_code >= 400:
                        self._raise_for(r)
                    else:
                        if base in urls:
                            self._good[route] = urls.index(base)
                        r.encoding = r.encoding or "utf-8"
                        return r.text
                if attempt < self.settings.retries:
                    time.sleep(self.settings.retry_backoff * (2 ** attempt))
        raise ConnectionFailed("no IFBeam server answered: " + "; ".join(errors))

    @staticmethod
    def _raise_for(r: requests.Response) -> None:
        body = r.text or ""
        if r.status_code == 400:
            if "not found" in body.lower():
                raise NotFound(r.status_code, r.url, body)
            raise BadRequest(r.status_code, r.url, body)
        if r.status_code >= 500:
            raise ServerError(r.status_code, r.url, body)
        raise HTTPError(r.status_code, r.url, body)

    # --------------------------------------------------------------- parsing
    def _parse_csv(self, text: str, event: str = "") -> List[Measurement]:
        if self.native is not None and len(text) > 65536:
            try:
                return [Measurement(name=n, clock_ms=c, values=tuple(v), units=u, event=e or event)
                        for (e, n, c, u, v) in self.native.parse_csv(text)]
            except Exception as exc:  # fall back to the Python parser
                log.debug("native parser failed (%s); using Python parser", exc)
        return parsers.parse_csv(text, event=event)

    # ------------------------------------------------------- variable queries
    def get_variable(self, variable: str, event: str, t: TimeLike = None) -> Optional[Measurement]:
        """Sample of ``variable`` on ``event`` nearest to time ``t`` (latest
        if None). Returns None when the server has no such sample.

        ``variable`` may index an array device: ``E:HIBTGT[2]``.
        """
        name, index = parsers.split_vector_index(variable)
        params = {"v": name, "e": event, "f": "xml"}
        if t is not None:
            params["t"] = to_server(self._time(t))
        rows = parsers.parse_xml(self.raw_get("data/data", params))
        rows = parsers.select_element(rows, index, variable)
        return rows[0] if rows else None

    def iter_variable_series(self, variable: str, event: str, t0: TimeLike, t1: TimeLike = None,
                             chunk_seconds: Optional[float] = None) -> Iterator[Measurement]:
        now = time.time()
        a, b = self._time(t0, now), self._time(t1, now)
        name, index = parsers.split_vector_index(variable)
        chunk = self.settings.variable_chunk_seconds if chunk_seconds is None else chunk_seconds
        seen = set()
        for ca, cb in split_interval(a, b, chunk):
            params = {"v": name, "e": event, "t0": to_server(ca), "t1": to_server(cb), "f": "csv"}
            rows = self._parse_csv(self.raw_get("data/data", params, cache_t1=cb), event=event)
            for r in parsers.select_element(rows, index, variable):
                key = (r.name, r.clock_ms)
                if key in seen:
                    continue
                seen.add(key)
                yield r

    def get_variable_series(self, variable: str, event: str, t0: TimeLike, t1: TimeLike = None,
                            bin_seconds: Optional[float] = None,
                            chunk_seconds: Optional[float] = None) -> List[Measurement]:
        """All samples of ``variable`` on ``event`` in [t0, t1] (t1 default now).

        With ``bin_seconds`` the server averages into bins (JSON route);
        binned rows carry the bin mean of element 0 for array devices unless
        an element index is given.
        """
        if bin_seconds:
            now = time.time()
            a, b = self._time(t0, now), self._time(t1, now)
            name, index = parsers.split_vector_index(variable)
            params = {"v": name, "e": event, "t0": to_server(a), "t1": to_server(b),
                      "bin": f"{float(bin_seconds):g}", "f": "json"}
            rows = parsers.parse_json(self.raw_get("data/data", params, cache_t1=b))
            return parsers.select_element(rows, index, variable)
        return list(self.iter_variable_series(variable, event, t0, t1, chunk_seconds))

    def get_variables(self, variables: Sequence[str], event: str, t0: TimeLike,
                      t1: TimeLike = None) -> Dict[str, List[Measurement]]:
        """Series for several variables of the same event."""
        now = time.time()
        a, b = self._time(t0, now), self._time(t1, now)
        return {v: self.get_variable_series(v, event, a, b) for v in variables}

    # --------------------------------------------------------- bundle queries
    # Default bundle snapshots step back through these ages (seconds) until
    # one has data: with no beam there is no bundle event near "now".
    SNAPSHOT_BACKOFF = (600, 1800, 3600, 4 * 3600, 12 * 3600, 86400)

    def get_bundle(self, bundle: str, t: TimeLike = None) -> List[Measurement]:
        """Every device of ``bundle`` at the bundle event nearest to ``t``.

        With ``t=None`` the snapshot is taken ``snapshot_lag_seconds`` (120 s)
        in the past, because the server returns an empty file within about a
        minute of now while the event is still being stored. If that is
        empty (e.g. the beam is off) it steps back 10 min, 30 min, 1 h, 4 h,
        12 h and 1 day and returns the first non-empty snapshot. An explicit
        ``t`` is never moved.
        """
        def snap(ts: float) -> List[Measurement]:
            return self._parse_csv(self.raw_get("data/data",
                                                {"b": bundle, "f": "csv", "t": to_server(ts)}))
        if t is not None:
            return snap(self._time(t))
        now = time.time()
        rows = snap(now - self.settings.snapshot_lag_seconds)
        for age in self.SNAPSHOT_BACKOFF:
            if rows:
                break
            rows = snap(now - age)
        return rows

    def iter_bundle_series(self, bundle: str, t0: TimeLike, t1: TimeLike = None,
                           devices: Optional[Iterable[str]] = None,
                           chunk_seconds: Optional[float] = None) -> Iterator[Measurement]:
        now = time.time()
        a, b = self._time(t0, now), self._time(t1, now)
        chunk = self.settings.bundle_chunk_seconds if chunk_seconds is None else chunk_seconds
        wanted = _name_filter(devices)
        seen = set()
        for ca, cb in split_interval(a, b, chunk):
            params = {"b": bundle, "t0": to_server(ca), "t1": to_server(cb), "f": "csv"}
            for r in self._parse_csv(self.raw_get("data/data", params, cache_t1=cb)):
                if wanted and not wanted(r.name):
                    continue
                key = (r.name, r.clock_ms)
                if key in seen:
                    continue
                seen.add(key)
                yield r

    def get_bundle_series(self, bundle: str, t0: TimeLike, t1: TimeLike = None,
                          devices: Optional[Iterable[str]] = None,
                          chunk_seconds: Optional[float] = None) -> List[Measurement]:
        """All readings of ``bundle`` in [t0, t1]; ``devices`` filters by
        name or glob pattern (``E:MM*``)."""
        return list(self.iter_bundle_series(bundle, t0, t1, devices, chunk_seconds))

    # ---------------------------------------------------------- event queries
    def get_event_snapshot(self, event: str, t: TimeLike = None,
                           devices: Optional[Iterable[str]] = None) -> List[Measurement]:
        """Every device read on ``event`` at the occurrence nearest ``t``.

        With ``t=None`` the snapshot is taken ``snapshot_lag_seconds`` before
        the event's newest stored occurrence (not before the wall clock): the
        newest occurrence is incomplete while its devices arrive, and when
        the beam stops the last stored event is partial too.
        """
        if t is None:
            try:
                ts = self.last_event_time(event).time - self.settings.snapshot_lag_seconds
            except (IFBeamError, ValueError):
                ts = self._snapshot_time(None)
        else:
            ts = self._time(t)
        params = {"e": event, "f": "csv", "t": to_server(ts)}
        rows = self._parse_csv(self.raw_get("data/data", params), event=event)
        wanted = _name_filter(devices)
        seen, out = set(), []
        for r in rows:   # the server repeats some devices verbatim in a snapshot
            key = (r.name, r.clock_ms)
            if key in seen or (wanted and not wanted(r.name)):
                continue
            seen.add(key)
            out.append(r)
        return out

    def list_event_devices(self, event: str, pattern: Optional[str] = None) -> List[Dict[str, Any]]:
        """Devices read on ``event`` (from the latest snapshot), with units
        and array length."""
        rows = self.get_event_snapshot(event, devices=[pattern] if pattern else None)
        return sorted(({"name": r.name, "units": r.units, "length": len(r.values)} for r in rows),
                      key=lambda d: d["name"])

    def last_event_time(self, event: str) -> LastEvent:
        return parsers.parse_last_event(self.raw_get("data/last_event_time", {"event": event}))

    # ------------------------------------------------------- data quality
    def data_loss(self) -> Dict[str, Any]:
        """{'count': N, 'loss': fraction} over the last 24 h."""
        return json.loads(self.raw_get("data/data_loss"))

    def out_of_time_data(self, window: float = 86400, event: Optional[str] = None) -> Dict[str, Any]:
        params = {"window": int(window)}
        if event:
            params["event"] = event
        d = json.loads(self.raw_get("data/out_of_time_data", params))
        d.pop("__origin__", None)
        return d

    def logger_crosscheck(self) -> Dict[str, Any]:
        """IFBeam vs ACNET data-logger counts of the A9 counter (24 h)."""
        return json.loads(self.raw_get("data/counts_db_data_logger"))

    # ------------------------------------------------------- collector status
    def memdb(self, path: str) -> Dict[str, Any]:
        """Raw ``/ifbeam/memdb/get/Collector/<path>`` JSON."""
        return json.loads(self.raw_get("memdb/get/Collector/" + path.lstrip("/")))

    def collector_heartbeats(self) -> List[CollectorHeartbeat]:
        d = self.memdb("status/ping/*").get("Collector", {}).get("status", {}).get("ping", {})
        out = []
        for collector, hosts in d.items():
            for host, entries in hosts.items():
                if not entries:
                    continue
                e = entries[-1]
                data = e.get("data", {})
                out.append(CollectorHeartbeat(collector=collector, host=host,
                                              last_seen=float(data.get("t", e.get("t", 0))),
                                              pid=data.get("pid")))
        return sorted(out, key=lambda h: (h.collector, h.host))

    def collector_files(self) -> List[Dict[str, Any]]:
        d = self.memdb("status/file/*").get("Collector", {}).get("status", {}).get("file", {})
        out = []
        for collector, hosts in d.items():
            for host, entries in hosts.items():
                if entries:
                    data = entries[-1].get("data", {})
                    out.append({"collector": collector, "host": host, "file": data.get("name"),
                                "events": data.get("nev"), "closed": data.get("t")})
        return sorted(out, key=lambda x: (x["collector"], x["host"]))

    def collector_processes(self) -> List[Dict[str, Any]]:
        d = self.memdb("status/invoker/*").get("Collector", {}).get("status", {}).get("invoker", {})
        out = []
        for host, entries in d.items():
            if not entries:
                continue
            e = entries[-1]
            for collector, info in (e.get("data") or {}).items():
                out.append({"host": host, "collector": collector, "state": info.get("state"),
                            "pid": info.get("pid"), "reported": e.get("t")})
        return sorted(out, key=lambda x: (x["collector"], x["host"]))

    def collector_events(self, event: str = "*") -> Dict[str, Dict[str, Any]]:
        """Most recent arrival per event: clock, delay and receive time."""
        d = self.memdb(f"event/{event}").get("Collector", {}).get("event", {})
        out = {}
        for ev, entries in d.items():
            if entries:
                data = entries[-1].get("data", {})
                out[ev] = {"clock_ms": data.get("clock"), "delay_ms": data.get("delay"),
                           "received": data.get("t")}
        return out

    def health(self, stale_after: float = 120.0) -> Dict[str, Any]:
        """Summary used by ``ifbeam-status`` and the MCP server."""
        beats = self.collector_heartbeats()
        procs = self.collector_processes()
        events = self.collector_events()
        now = time.time()   # after the fetches, so slow responses do not skew ages
        stale = [b.to_dict(now) for b in beats if b.age(now) > stale_after]
        not_running = [p for p in procs if (p.get("state") or "").lower() != "running"]
        ev_age = {ev: round(now - (v["clock_ms"] or 0) / 1000.0, 1) for ev, v in events.items()}
        return {"checked_at": now, "heartbeats": len(beats), "stale_heartbeats": stale,
                "processes": len(procs), "not_running": not_running,
                "event_age_seconds": dict(sorted(ev_age.items())),
                "ok": not stale and not not_running}

    def replication_status(self) -> List[Dict[str, Any]]:
        """Latest event timestamp per database (realtime / historical) from
        the web application's public ``get_event_timestmaps`` route."""
        url = self.settings.app_url.rstrip("/") + "/get_event_timestmaps"
        r = self.session.get(url, timeout=self.settings.timeout)
        if r.status_code >= 400:
            self._raise_for(r)
        out = []
        for d in r.json():
            ts = d.get("timestamp") or -1
            now = d.get("now") or 0
            out.append({"type": d.get("type"), "event": d.get("event"), "host": d.get("host"),
                        "latest_ms": ts if ts and ts > 0 else None,
                        "lag_seconds": round((now - ts) / 1000.0, 1) if ts and ts > 0 and now else None,
                        "error": (d.get("error") or "").strip() or None})
        return out

    # ------------------------------------------------------------ beam monitor
    def spill_time(self, t: TimeLike = None, spill_type: str = "a9",
                   beamline: str = "numimon") -> Dict[str, Any]:
        """Nearest spill to time ``t`` from the beam monitor service."""
        params = {"htime": int(self._time(t)), "spill_type": spill_type}
        return json.loads(self.raw_get(f"bmon/{beamline}/get_spill_time", params))

    # ------------------------------------------------------------- utilities
    def ping(self) -> List[Dict[str, Any]]:
        """Round-trip check of every configured URL."""
        out = []
        checks = [(b, "data/last_event_time", {"event": "e,a9"}) for b in self.urls] + \
                 [(b, "memdb/get/Collector/status/ping/*", None) for b in self.status_urls]
        for base, path, params in checks:
            t = time.time()
            try:
                r = self.session.get(f"{base}/{path}", params=params,
                                     timeout=min(self.settings.timeout, 15))
                out.append({"url": base, "route": path.split("/")[0], "status": r.status_code,
                            "seconds": round(time.time() - t, 3), "ok": r.ok})
            except requests.RequestException as exc:
                out.append({"url": base, "route": path.split("/")[0], "status": None,
                            "seconds": round(time.time() - t, 3), "ok": False,
                            "error": type(exc).__name__})
        return out


def _name_filter(devices: Optional[Iterable[str]]):
    if not devices:
        return None
    pats = [d for d in devices if d]
    if not pats:
        return None
    exact = {p for p in pats if not any(c in p for c in "*?")}
    # '[' is literal in ACNET array names; escape it for fnmatch
    globs = [p.replace("[", "[[]") for p in pats if p not in exact]

    def match(name: str) -> bool:
        return name in exact or any(fnmatch.fnmatchcase(name, g) for g in globs)
    return match
