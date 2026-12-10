"""Match DARPA-SpillServer (NOvA TDU) spill timestamps to IFBeam events.

The NOvA timing units (TDUs) timestamp accelerator events with GPS-disciplined
clocks at the Near Detector; IFBeam stores the same events with ACNET clocks in
milliseconds. The two agree to within IFBeam's millisecond rounding for $A9
(NuMI) and $8F (1 Hz), but the TDU's BNB event is recorded 35.41 ms after
IFBeam's $1D clock. BNB pulses come every 66.7 ms (15 Hz Booster cycles, in
trains of four), so matching to the *nearest* IFBeam event picks the wrong
pulse three times out of four. The matcher therefore

1. applies a calibrated per-event-type offset (config/spillmatch.yaml),
2. accepts the nearest IFBeam event inside a tolerance much narrower than the
   pulse spacing, pairing one TDU event with at most one IFBeam event,
3. re-fits the offset from the data on every run (alignment of train starts)
   and warns when it drifts from the configured value.

See docs/SPILLS.md for the measurements behind the defaults.

Input is a ``darpa-spill-dump`` file (CSV or JSON). Files blurred with
``darpa-spill-shift`` (dts1) are restored exactly with their token, using the
SpillServer's own ``darpa_spillserver.shift`` implementation; the token's
fingerprint must equal the one in the file. Tokens come from a file or the
environment (``DARPA_SPILL_SHIFT_TOKEN``, ``DARPA_SPILL_SHIFT_TOKEN_FILE``),
never from YAML, as in ``darpa-spill-shift``.
"""
from __future__ import annotations

import bisect
import csv
import json
import logging
import math
import os
import re
import statistics
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from .errors import IFBeamError
from .timeutil import format_time

log = logging.getLogger("fermi_ifbeam.spills")

TICKS_PER_SECOND = 64_000_000          # NOvA time base: 64 MHz
ENV_TOKEN = "DARPA_SPILL_SHIFT_TOKEN"
ENV_TOKEN_FILE = "DARPA_SPILL_SHIFT_TOKEN_FILE"
ENV_SPILL_CONFIG = "IFBEAM_SPILL_CONFIG"


class SpillError(IFBeamError):
    """Bad spill dump, missing or wrong token, or unusable configuration."""


# --------------------------------------------------------------------- rules
@dataclass
class MatchRule:
    """How one TDU spill type maps onto an IFBeam event."""
    spill_type_name: str
    event: str                         # IFBeam event, e.g. "e,a9"
    offset_ms: float                   # expected IFBeam clock - TDU time
    tolerance_ms: float                # accept |residual| <= tolerance
    reference_device: str              # device read on every occurrence of the event
    join_tolerance_ms: float = 25.0    # device/bundle rows belong to the spill if this close
    default_devices: List[str] = field(default_factory=list)
    description: str = ""


@dataclass
class SpillConfig:
    rules: Dict[str, MatchRule]
    sources: Optional[List[str]] = None      # None = every TDU source
    drift_warn_ms: float = 1.0
    train_gap_s: float = 0.2                 # gap that separates pulse trains
    fit_window_s: float = 0.5                # search half-width for train-start pairs
    max_snapshots: int = 200
    path: Optional[str] = None


DEFAULT_RULES = {
    "NUMI": MatchRule("NUMI", "e,a9", 0.0, 2.0, "E:TOR101", 25.0, ["E:TOR101", "E:TORTGT"],
                      "NuMI spill ($A9)"),
    "BNB_TCLK": MatchRule("BNB_TCLK", "e,1d", -35.41, 20.0, "E:TOR860", 25.0,
                          ["E:TOR860", "E:TOR875"], "Booster Neutrino Beam pulse ($1D)"),
    "ACCEL_ONE_HZ_TCLK": MatchRule("ACCEL_ONE_HZ_TCLK", "e,8f", 0.0, 2.0, "E:BTHP01", 25.0, [],
                                   "1 Hz accelerator clock event ($8F)"),
}


def load_spill_config(path: Optional[str] = None,
                      environ: Optional[Mapping[str, str]] = None) -> SpillConfig:
    """Read config/spillmatch.yaml (or ``path`` / $IFBEAM_SPILL_CONFIG);
    missing file -> built-in defaults."""
    environ = os.environ if environ is None else environ
    candidates = [path or environ.get(ENV_SPILL_CONFIG)] if (path or environ.get(ENV_SPILL_CONFIG)) else \
        [str(Path.cwd() / "config" / "spillmatch.yaml"),
         str(Path.home() / ".config" / "fermi_ifbeam" / "spillmatch.yaml")]
    rules = {k: MatchRule(**asdict(v)) for k, v in DEFAULT_RULES.items()}
    cfg = SpillConfig(rules=rules)
    for p in candidates:
        if not p or not Path(p).expanduser().is_file():
            if path:
                raise SpillError(f"spill match config {path} not found")
            continue
        import yaml
        data = (yaml.safe_load(Path(p).expanduser().read_text()) or {}).get("spillmatch", {})
        cfg.path = str(Path(p).expanduser())
        for key in ("sources", "drift_warn_ms", "train_gap_s", "fit_window_s", "max_snapshots"):
            if data.get(key) is not None:
                setattr(cfg, key, data[key])
        if data.get("rules"):
            cfg.rules = {}
            for name, r in data["rules"].items():
                cfg.rules[name] = MatchRule(
                    spill_type_name=name, event=r["event"], offset_ms=float(r.get("offset_ms", 0)),
                    tolerance_ms=float(r.get("tolerance_ms", 2.0)),
                    reference_device=r["reference_device"],
                    join_tolerance_ms=float(r.get("join_tolerance_ms", 25.0)),
                    default_devices=list(r.get("default_devices") or []),
                    description=r.get("description", ""))
        break
    for r in cfg.rules.values():
        if r.tolerance_ms <= 0:
            raise SpillError(f"{r.spill_type_name}: tolerance_ms must be positive")
    return cfg


# ---------------------------------------------------------------- dump files
@dataclass
class SpillEvent:
    """One TDU record. ``time`` is UNIX seconds (restored when the dump was
    shifted and a token was given); ``nova_time`` is in 64 MHz ticks."""
    nova_time: int
    time: float
    spill_type: int
    spill_type_name: str
    source: str
    event_number: int
    route: str = ""
    blurred: bool = False          # still carries the dts1 shift (no token)


@dataclass
class SpillDump:
    path: str
    format: str                       # "csv" | "json"
    events: List[SpillEvent]
    shift_state: str                  # "unshifted" | "restored" | "shifted"
    shift_params: Optional[str] = None
    fingerprint: Optional[str] = None
    max_blur_ms: float = 0.0
    meta: Dict[str, Any] = field(default_factory=dict)
    warnings: List[str] = field(default_factory=list)

    def summary(self) -> Dict[str, Any]:
        counts = Counter((e.spill_type_name, e.source) for e in self.events)
        times = [e.time for e in self.events]
        return {
            "path": self.path, "format": self.format, "events": len(self.events),
            "first": format_time(min(times)) if times else None,
            "last": format_time(max(times)) if times else None,
            "shift_state": self.shift_state, "shift_params": self.shift_params,
            "fingerprint": self.fingerprint, "max_blur_ms": self.max_blur_ms,
            "by_type_source": [{"spill_type_name": t, "source": s, "count": n}
                               for (t, s), n in sorted(counts.items(), key=lambda x: -x[1])],
            "warnings": self.warnings,
        }


_MARKER_RE = re.compile(r"darpa-spill-shift:\s*(\S+)\s+(\w+)(.*)")


def _parse_marker_line(line: str) -> Optional[Dict[str, str]]:
    """'# darpa-spill-shift: dts1 shifted, params=..., fingerprint=...'"""
    m = _MARKER_RE.search(line)
    if not m:
        return None
    out = {"spec": m.group(1), "state": m.group(2).rstrip(",")}
    for part in m.group(3).split(","):
        if "=" in part:
            k, _, v = part.strip().partition("=")
            out[k.strip()] = v.strip()
    return out


def _cut_ms(params: Optional[str]) -> float:
    """Largest |offset| a dts1 parameter string allows, in ms."""
    if not params:
        return 0.0
    m = re.search(r"cut=(\d+)", params) or re.search(r"\ba=(\d+)", params)
    return int(m.group(1)) / TICKS_PER_SECOND * 1e3 if m else 0.0


def read_token(token: Optional[str] = None, token_file: Optional[str] = None,
               environ: Optional[Mapping[str, str]] = None) -> Optional[str]:
    """Token text from ``token``, ``token_file``, $DARPA_SPILL_SHIFT_TOKEN or
    $DARPA_SPILL_SHIFT_TOKEN_FILE, in that order. Never logged."""
    environ = os.environ if environ is None else environ
    if token:
        return token.strip()
    path = token_file or (None if environ.get(ENV_TOKEN) else environ.get(ENV_TOKEN_FILE))
    if not token_file and environ.get(ENV_TOKEN):
        return environ[ENV_TOKEN].strip()
    if path:
        p = Path(path).expanduser()
        try:
            mode = p.stat().st_mode
            if os.name == "posix" and mode & 0o077:
                log.warning("token file %s is readable by group/others; chmod 600 it", p)
            with open(p, encoding="utf-8") as fh:
                return fh.readline().strip()
        except OSError as exc:
            raise SpillError(f"cannot read token file {p}: {exc}") from None
    return None


def _offset_function(token_text: str, fingerprint: Optional[str], params: Optional[str]):
    try:
        from darpa_spillserver import shift
    except ImportError as exc:
        raise SpillError(
            "restoring a shifted dump needs darpa_spillserver.shift: install "
            "nova-time-decoder and DARPA-SpillServer (pip install --no-deps), "
            "see docs/SPILLS.md") from exc
    try:
        tok = shift.Token.parse(token_text)
    except Exception as exc:  # TokenError; do not echo the token
        raise SpillError(f"invalid dts1 token: {type(exc).__name__}") from None
    if fingerprint and tok.fingerprint != fingerprint:
        raise SpillError(f"token fingerprint {tok.fingerprint} does not match the file's "
                         f"{fingerprint}: wrong token (one token per month of data)")
    if params and tok.params != params:
        raise SpillError(f"token parameters {tok.params} differ from the file's {params}")
    return shift.OffsetFunction(tok)


def _event_from_row(r: Mapping[str, Any]) -> SpillEvent:
    def i(k, default=0):
        v = r.get(k)
        return default if v in (None, "") else int(v)
    return SpillEvent(nova_time=i("nova_time"), time=i("unix_sec") + i("unix_nsec") * 1e-9,
                      spill_type=i("spill_type", -1), spill_type_name=str(r.get("spill_type_name") or ""),
                      source=str(r.get("source") or ""), event_number=i("event_number", -1),
                      route=str(r.get("route") or ""))


def read_spill_dump(path: str, token: Optional[str] = None, token_file: Optional[str] = None,
                    allow_shifted: bool = False,
                    environ: Optional[Mapping[str, str]] = None) -> SpillDump:
    """Read a darpa-spill-dump CSV or JSON file.

    A shifted (dts1) file is restored with the token when one is available;
    otherwise it is refused unless ``allow_shifted``, in which case times
    keep the blur (at most the token's cut, 150 us for the standard token).
    """
    p = Path(path).expanduser()
    if not p.is_file():
        raise SpillError(f"{p}: no such file")
    with open(p, encoding="utf-8") as fh:
        head = fh.read(1)
    fmt = "json" if head == "{" else "csv"
    marker: Optional[Dict[str, str]] = None
    meta: Dict[str, Any] = {}
    if fmt == "json":
        with open(p, encoding="utf-8") as fh:
            doc = json.load(fh)
        meta = doc.get("meta", {}) or {}
        marker = meta.get("shift") if isinstance(meta.get("shift"), dict) else None
        cols = meta.get("columns")
        rows = doc.get("events", [])
        if rows and isinstance(rows[0], list) and cols:
            rows = [dict(zip(cols, r)) for r in rows]
    else:
        comments: List[str] = []
        with open(p, encoding="utf-8", newline="") as fh:
            lines = [ln for ln in fh]
        body = []
        for ln in lines:
            (comments if ln.startswith("#") else body).append(ln)
        for c in comments:
            marker = marker or _parse_marker_line(c)
        meta = {"comments": [c[1:].strip() for c in comments]}
        rows = list(csv.DictReader(body))
    if not rows:
        raise SpillError(f"{p}: no events")
    required = {"nova_time", "unix_sec", "unix_nsec", "spill_type_name", "source", "event_number"}
    if not required <= set(rows[0]):
        raise SpillError(f"{p}: not a darpa-spill-dump file (missing {sorted(required - set(rows[0]))})")
    events = [_event_from_row(r) for r in rows]
    dump = SpillDump(path=str(p), format=fmt, events=events, shift_state="unshifted", meta=meta)
    state = (marker or {}).get("state")
    if state == "shifted":
        dump.shift_params = marker.get("params")
        dump.fingerprint = marker.get("fingerprint")
        tok = read_token(token, token_file, environ)
        if tok:
            off = _offset_function(tok, dump.fingerprint, dump.shift_params)
            for e in events:
                o = off(e.source, e.event_number)
                e.nova_time -= o
                e.time -= o / TICKS_PER_SECOND
            dump.shift_state = "restored"
        elif allow_shifted:
            dump.shift_state = "shifted"
            dump.max_blur_ms = _cut_ms(dump.shift_params)
            for e in events:
                e.blurred = True
            dump.warnings.append(f"shifted dump used without its token: times carry up to "
                                 f"+-{dump.max_blur_ms:.3f} ms of dts1 blur")
        else:
            raise SpillError(f"{p} is dts1-shifted (fingerprint {dump.fingerprint}); give its token "
                             f"(--token-file or ${ENV_TOKEN_FILE}) or allow_shifted/--allow-shifted")
    elif state:
        dump.warnings.append(f"shift marker state {state!r} ignored")
    events.sort(key=lambda e: (e.time, e.source))
    return dump


# ----------------------------------------------------------------- calibrate
def _trains(times: Sequence[float], gap: float) -> List[List[float]]:
    out: List[List[float]] = []
    for t in times:
        if out and t - out[-1][-1] < gap:
            out[-1].append(t)
        else:
            out.append([t])
    return out


def fit_offset(tdu: Sequence[float], ref: Sequence[float], gap_s: float = 0.2,
               window_s: float = 0.5) -> Dict[str, Any]:
    """Estimate IFBeam - TDU offset (ms) by aligning pulse-train starts.

    Each TDU train start is paired with the nearest IFBeam train start within
    ``window_s``; the mode of the differences (0.5 ms bins, +-1 ms merged)
    is refined by the median of the differences around it. Train starts are
    used because within a train (BNB: 4 pulses 66.7 ms apart) every pulse
    has neighbours at +-1 cycle, while the gap before a train is clean. A
    TDU train that misses its first pulse lands one cycle off and falls
    outside the mode.
    """
    tdu, ref = sorted(tdu), sorted(ref)
    if not tdu or not ref:
        return {"fitted_ms": None, "trains": 0, "reason": "no events"}
    tstarts = [t[0] for t in _trains(tdu, gap_s)]
    rstarts = [t[0] for t in _trains(ref, gap_s)]
    diffs = []
    for s in tstarts:
        i = bisect.bisect_left(rstarts, s)
        cand = [rstarts[j] for j in (i - 1, i) if 0 <= j < len(rstarts)]
        if not cand:
            continue
        r = min(cand, key=lambda x: abs(x - s))
        if abs(r - s) <= window_s:
            diffs.append((r - s) * 1e3)
    if not diffs:
        return {"fitted_ms": None, "trains": len(tstarts), "reason": "no train pairs in window"}
    bins = Counter(round(d * 2) / 2 for d in diffs)
    merged = {b: sum(bins.get(b + k * 0.5, 0) for k in (-2, -1, 0, 1, 2)) for b in bins}
    mode = max(merged, key=lambda b: (merged[b], -abs(b)))
    near = [d for d in diffs if abs(d - mode) <= 1.5]
    fitted = statistics.median(near)
    return {"fitted_ms": round(fitted, 3), "trains": len(tstarts), "paired": len(diffs),
            "in_mode": len(near), "mode_fraction": round(len(near) / len(diffs), 4),
            "spread_ms": round(statistics.pstdev(near), 3) if len(near) > 1 else 0.0}


# ---------------------------------------------------------------------- match
@dataclass
class SpillMatch:
    spill: SpillEvent
    rule: Optional[MatchRule]
    status: str                        # matched | unmatched | conflict | no_rule
    ifbeam_clock_ms: Optional[int] = None
    residual_ms: Optional[float] = None
    candidates: int = 0
    offset_ms: Optional[float] = None
    values: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self, tz: str = "UTC") -> Dict[str, Any]:
        s = self.spill
        d = {
            "source": s.source, "event_number": s.event_number,
            "spill_type_name": s.spill_type_name, "tdu_time": format_time_us(s.time, tz),
            "tdu_nova_time": s.nova_time, "tdu_blurred": s.blurred,
            "ifbeam_event": self.rule.event if self.rule else None,
            "ifbeam_clock_ms": self.ifbeam_clock_ms,
            "ifbeam_time": format_time(self.ifbeam_clock_ms / 1000, tz) if self.ifbeam_clock_ms else None,
            "offset_ms": self.offset_ms, "residual_ms": self.residual_ms,
            "candidates": self.candidates, "status": self.status,
        }
        d.update(self.values)
        return d


def format_time_us(epoch: float, tz: str = "UTC") -> str:
    from datetime import datetime
    from .timeutil import get_tz
    return datetime.fromtimestamp(epoch, get_tz(tz)).isoformat(timespec="microseconds")


def match_times(tdu: Sequence[SpillEvent], ref_ms: Sequence[int], offset_ms: float,
                tolerance_ms: float, rule: Optional[MatchRule] = None) -> Tuple[List[SpillMatch], List[int]]:
    """Pair TDU events with IFBeam clocks: nearest clock to t + offset within
    the tolerance, one IFBeam clock per TDU event and vice versa (per
    source). Returns (matches in input order, IFBeam clocks left unpaired
    inside the TDU span)."""
    ref = sorted(set(int(r) for r in ref_ms))
    out: List[SpillMatch] = []
    claimed: Dict[Tuple[str, int], int] = {}
    for idx, ev in enumerate(tdu):
        x = ev.time * 1e3 + offset_ms
        lo = bisect.bisect_left(ref, x - tolerance_ms)
        hi = bisect.bisect_right(ref, x + tolerance_ms)
        cands = ref[lo:hi]
        m = SpillMatch(spill=ev, rule=rule, status="unmatched", candidates=len(cands), offset_ms=offset_ms)
        if cands:
            best = min(cands, key=lambda c: abs(c - x))
            m.ifbeam_clock_ms = best
            m.residual_ms = round(best - x, 3)
            m.status = "matched"
            key = (ev.source, best)
            if key in claimed:
                other = out[claimed[key]]
                if abs(m.residual_ms) < abs(other.residual_ms):
                    other.status = "conflict"
                    claimed[key] = idx
                else:
                    m.status = "conflict"
            else:
                claimed[key] = idx
        out.append(m)
    used = {m.ifbeam_clock_ms for m in out if m.status == "matched"}
    if tdu:
        span_lo = min(e.time for e in tdu) * 1e3 + offset_ms - tolerance_ms
        span_hi = max(e.time for e in tdu) * 1e3 + offset_ms + tolerance_ms
        unpaired = [r for r in ref if span_lo <= r <= span_hi and r not in used]
    else:
        unpaired = []
    return out, unpaired


def _residual_stats(ms: List[SpillMatch]) -> Dict[str, Any]:
    r = [m.residual_ms for m in ms if m.status == "matched" and m.residual_ms is not None]
    if not r:
        return {}
    q = sorted(r)
    return {"residual_mean_ms": round(statistics.mean(r), 4),
            "residual_sd_ms": round(statistics.pstdev(r), 4),
            "residual_min_ms": q[0], "residual_max_ms": q[-1],
            "residual_p99_abs_ms": round(sorted(abs(x) for x in r)[int(0.99 * (len(r) - 1))], 3)}


class SpillMatcher:
    """Match a spill dump to IFBeam and look up beam data for each spill.

    >>> sm = SpillMatcher()                      # IFBeamClient() + config/spillmatch.yaml
    >>> dump = read_spill_dump("nd-numi.json")
    >>> result = sm.match(dump, devices=["E:TOR101", "E:HP121[]"])
    >>> result.summary["NUMI"]["matched"]
    """

    def __init__(self, client=None, config: Optional[SpillConfig] = None):
        if client is None:
            from .client import IFBeamClient
            client = IFBeamClient()
        self.client = client
        self.config = config or load_spill_config()

    # ------------------------------------------------------------ helpers
    def _select(self, dump: SpillDump, types: Optional[Iterable[str]],
                sources: Optional[Iterable[str]]) -> Dict[str, List[SpillEvent]]:
        types = set(types) if types else set(self.config.rules)
        srcs = set(sources) if sources else (set(self.config.sources) if self.config.sources else None)
        groups: Dict[str, List[SpillEvent]] = defaultdict(list)
        for e in dump.events:
            if e.spill_type_name in types and (srcs is None or e.source in srcs):
                groups[e.spill_type_name].append(e)
        return groups

    def reference_clocks(self, rule: MatchRule, t0: float, t1: float) -> List[int]:
        """IFBeam clocks (ms) of every stored occurrence of ``rule.event``."""
        rows = self.client.get_variable_series(rule.reference_device, rule.event, t0, t1)
        return sorted({r.clock_ms for r in rows})

    # ---------------------------------------------------------- calibrate
    def calibrate(self, dump: SpillDump, types: Optional[Iterable[str]] = None,
                  sources: Optional[Iterable[str]] = None) -> Dict[str, Dict[str, Any]]:
        """Fit the offset of every configured spill type present in the dump."""
        out = {}
        for name, evs in sorted(self._select(dump, types, sources).items()):
            rule = self.config.rules[name]
            times = [e.time for e in evs]
            margin = 1.0 + abs(rule.offset_ms) / 1e3
            ref = self.reference_clocks(rule, min(times) - margin, max(times) + margin)
            fit = fit_offset(times, [r / 1000 for r in ref], self.config.train_gap_s,
                             self.config.fit_window_s)
            fit.update(spill_type_name=name, event=rule.event, configured_ms=rule.offset_ms,
                       tdu_events=len(evs), ifbeam_events=len(ref))
            if fit.get("fitted_ms") is not None:
                drift = fit["fitted_ms"] - rule.offset_ms
                fit["drift_ms"] = round(drift, 3)
                fit["drift_warning"] = abs(drift) > self.config.drift_warn_ms
            out[name] = fit
        return out

    # -------------------------------------------------------------- match
    def match(self, dump: SpillDump, types: Optional[Iterable[str]] = None,
              sources: Optional[Iterable[str]] = None, devices: Optional[Sequence[str]] = None,
              bundle: Optional[str] = None, snapshot: bool = False,
              use_fitted: bool = False, offsets: Optional[Mapping[str, float]] = None,
              tolerances: Optional[Mapping[str, float]] = None,
              default_devices: bool = False) -> "MatchResult":
        """Match every selected spill type and optionally look up data.

        ``devices``: device names joined to each matched spill (array
        elements like ``E:HP121[3]`` allowed); ``default_devices`` adds the
        rule's defaults. ``bundle``: every device of a bundle. ``snapshot``:
        the whole event snapshot per spill (capped at ``max_snapshots``).
        ``offsets``/``tolerances`` override the configuration per type;
        ``use_fitted`` uses the offset fitted from this dump.
        """
        result = MatchResult(dump=dump, config=self.config)
        if dump.max_blur_ms:
            result.warnings.append(dump.warnings[-1])
        for name, evs in sorted(self._select(dump, types, sources).items()):
            rule = self.config.rules[name]
            times = [e.time for e in evs]
            tol = (tolerances or {}).get(name, rule.tolerance_ms) + dump.max_blur_ms
            margin = 1.0 + (abs(rule.offset_ms) + tol) / 1e3
            ref = self.reference_clocks(rule, min(times) - margin, max(times) + margin)
            fit = fit_offset(times, [r / 1000 for r in ref], self.config.train_gap_s,
                             self.config.fit_window_s)
            offset = (offsets or {}).get(name, rule.offset_ms)
            if fit.get("fitted_ms") is not None:
                drift = fit["fitted_ms"] - rule.offset_ms
                if abs(drift) > self.config.drift_warn_ms:
                    result.warnings.append(
                        f"{name}: fitted offset {fit['fitted_ms']:.3f} ms differs from the "
                        f"configured {rule.offset_ms:.3f} ms by {drift:+.3f} ms")
                if use_fitted and not (offsets and name in offsets):
                    offset = fit["fitted_ms"]
            matches, unpaired = match_times(evs, ref, offset, tol, rule)
            st = Counter(m.status for m in matches)
            summ = {"event": rule.event, "tdu_events": len(evs), "ifbeam_events": len(ref),
                    "offset_ms": offset, "configured_ms": rule.offset_ms,
                    "fitted_ms": fit.get("fitted_ms"), "tolerance_ms": tol,
                    "matched": st.get("matched", 0), "unmatched": st.get("unmatched", 0),
                    "conflict": st.get("conflict", 0),
                    "ifbeam_unpaired": len(unpaired),
                    "match_fraction": round(st.get("matched", 0) / len(evs), 5) if evs else 0.0}
            summ.update(_residual_stats(matches))
            result.summary[name] = summ
            result.matches.extend(matches)
            want = list(devices or [])
            if default_devices:
                want = list(dict.fromkeys(rule.default_devices + want))
            ok = [m for m in matches if m.status == "matched"]
            if ok and want:
                self._join_devices(ok, rule, want, result)
            if ok and bundle:
                self._join_bundle(ok, rule, bundle, result)
            if ok and snapshot:
                self._join_snapshots(ok, rule, result)
        result.matches.sort(key=lambda m: (m.spill.time, m.spill.source))
        return result

    # ------------------------------------------------------------- lookups
    def _window(self, ok: List[SpillMatch]) -> Tuple[float, float]:
        clocks = [m.ifbeam_clock_ms for m in ok]
        return min(clocks) / 1000 - 1.0, max(clocks) / 1000 + 1.0

    @staticmethod
    def _join(ok: List[SpillMatch], rows: Iterable, tol_ms: float, result: "MatchResult",
              label: str) -> None:
        by_name: Dict[str, Tuple[List[int], List[Any]]] = {}
        for r in sorted(rows, key=lambda r: r.clock_ms):
            clocks, vals = by_name.setdefault(r.name, ([], []))
            clocks.append(r.clock_ms)
            vals.append(r)
        joined = Counter()
        for m in ok:
            c = m.ifbeam_clock_ms
            for name, (clocks, vals) in by_name.items():
                i = bisect.bisect_left(clocks, c)
                best = None
                for j in (i - 1, i):
                    if 0 <= j < len(clocks) and abs(clocks[j] - c) <= tol_ms and \
                            (best is None or abs(clocks[j] - c) < abs(clocks[best] - c)):
                        best = j
                if best is None:
                    m.values.setdefault(name, None)
                    continue
                r = vals[best]
                m.values[name] = list(r.values) if r.is_vector else r.value
                joined[name] += 1
        result.joined[label] = {"devices": len(by_name), "joined": dict(joined)}

    def _join_devices(self, ok, rule, devices, result):
        a, b = self._window(ok)
        rows = []
        for d in devices:
            rows.extend(self.client.get_variable_series(d, rule.event, a, b))
        for m in ok:
            for d in devices:
                m.values.setdefault(d, None)
        self._join(ok, rows, rule.join_tolerance_ms, result, f"{rule.spill_type_name}:devices")

    def _join_bundle(self, ok, rule, bundle, result):
        a, b = self._window(ok)
        rows = list(self.client.iter_bundle_series(bundle, a, b))
        self._join(ok, rows, rule.join_tolerance_ms, result, f"{rule.spill_type_name}:bundle:{bundle}")

    def _join_snapshots(self, ok, rule, result):
        cap = self.config.max_snapshots
        if len(ok) > cap:
            result.warnings.append(f"{rule.spill_type_name}: snapshots limited to the first {cap} of "
                                   f"{len(ok)} matched spills (spillmatch max_snapshots)")
        rows = []
        for m in ok[:cap]:
            rows.extend(self.client.get_event_snapshot(rule.event, m.ifbeam_clock_ms / 1000))
        self._join(ok[:cap], rows, rule.join_tolerance_ms, result,
                   f"{rule.spill_type_name}:snapshot")


@dataclass
class MatchResult:
    dump: SpillDump
    config: SpillConfig
    matches: List[SpillMatch] = field(default_factory=list)
    summary: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    joined: Dict[str, Any] = field(default_factory=dict)
    warnings: List[str] = field(default_factory=list)

    def records(self, tz: str = "UTC", status: Optional[str] = None) -> List[Dict[str, Any]]:
        return [m.to_dict(tz) for m in self.matches if status is None or m.status == status]

    def to_dataframe(self, tz: str = "UTC"):
        import pandas as pd
        return pd.DataFrame(self.records(tz))

    def report(self) -> Dict[str, Any]:
        return {"dump": {k: v for k, v in self.dump.summary().items() if k != "by_type_source"},
                "summary": self.summary, "joined": self.joined, "warnings": self.warnings}


def write_records(records: List[Dict[str, Any]], path_or_fh, fmt: str = "csv") -> None:
    """Write match records as csv (arrays as JSON lists), json or jsonl."""
    own = isinstance(path_or_fh, (str, os.PathLike))
    fh = open(path_or_fh, "w", newline="") if own else path_or_fh
    try:
        if fmt == "json":
            json.dump(records, fh, indent=1, default=str)
            fh.write("\n")
        elif fmt == "jsonl":
            for r in records:
                fh.write(json.dumps(r, default=str) + "\n")
        else:
            cols: List[str] = []
            for r in records:
                for k in r:
                    if k not in cols:
                        cols.append(k)
            w = csv.DictWriter(fh, fieldnames=cols)
            w.writeheader()
            for r in records:
                w.writerow({k: (json.dumps(v) if isinstance(v, list) else
                                "" if v is None or (isinstance(v, float) and math.isnan(v)) else v)
                            for k, v in r.items()})
    finally:
        if own:
            fh.close()
