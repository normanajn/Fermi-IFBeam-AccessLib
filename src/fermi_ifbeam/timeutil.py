"""Time parsing and formatting.

The client resolves every time locally to epoch seconds and sends that to the
server, because the server's own parser treats naive ISO strings as US/Central
and fails (HTTP 500) on a trailing 'Z'.

Accepted inputs for parse_time():

* None or "now"                      -> current time
* int/float epoch seconds            -> as is (values > 1e11 are taken as ms)
* numeric strings "1796934686.5"     -> epoch seconds (or ms if > 1e11)
* datetime                           -> naive values use ``naive_tz``
* ISO-8601 "2026-12-10T10:00", "2026-12-10 10:00:00.5-06:00", "...Z"
* relative "-30s", "-5m", "-2h", "-3d", "-1w", "-1h30m", "now-10m", "+5m"
* "today" / "yesterday"              -> local midnight in ``naive_tz``
"""
from __future__ import annotations

import re
import time as _time
from datetime import date, datetime, timedelta, timezone, tzinfo
from typing import Optional, Union

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover - Python < 3.9
    ZoneInfo = None  # type: ignore

TimeLike = Union[None, int, float, str, datetime, date]

_UNITS = {"s": 1, "sec": 1, "m": 60, "min": 60, "h": 3600, "hr": 3600,
          "d": 86400, "day": 86400, "w": 604800, "week": 604800}
_REL_RE = re.compile(r"^(?:now)?\s*([+-])\s*((?:\d+(?:\.\d+)?\s*[a-z]+\s*)+)$", re.I)
_REL_PART = re.compile(r"(\d+(?:\.\d+)?)\s*([a-z]+)", re.I)


def get_tz(name: Optional[str]) -> tzinfo:
    """'UTC', 'local' or an IANA zone name -> tzinfo."""
    if not name or name.upper() == "UTC":
        return timezone.utc
    if name.lower() == "local":
        return datetime.now().astimezone().tzinfo or timezone.utc
    if ZoneInfo is None:  # pragma: no cover
        raise ValueError("zoneinfo unavailable; use UTC or local")
    return ZoneInfo(name)


def parse_duration(text: str) -> float:
    """'1h30m' -> 5400.0; a bare number is seconds."""
    text = text.strip()
    try:
        return float(text)
    except ValueError:
        pass
    total, pos = 0.0, 0
    for m in _REL_PART.finditer(text):
        if text[pos:m.start()].strip():
            raise ValueError(f"bad duration {text!r}")
        unit = m.group(2).lower()
        if unit not in _UNITS and unit.rstrip("s") not in _UNITS:
            raise ValueError(f"bad duration unit {unit!r} in {text!r}")
        total += float(m.group(1)) * _UNITS.get(unit, _UNITS.get(unit.rstrip("s"), 0))
        pos = m.end()
    if pos == 0 or text[pos:].strip():
        raise ValueError(f"bad duration {text!r}")
    return total


def _from_number(x: float) -> float:
    return x / 1000.0 if abs(x) > 1e11 else float(x)


def parse_time(value: TimeLike, now: Optional[float] = None,
               naive_tz: str = "America/Chicago") -> float:
    """Return epoch seconds (float) for any accepted time form."""
    now = _time.time() if now is None else now
    if value is None:
        return now
    if isinstance(value, bool):
        raise TypeError("bool is not a time")
    if isinstance(value, (int, float)):
        return _from_number(float(value))
    if isinstance(value, datetime):
        dt = value if value.tzinfo else value.replace(tzinfo=get_tz(naive_tz))
        return dt.timestamp()
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day, tzinfo=get_tz(naive_tz)).timestamp()
    text = str(value).strip()
    low = text.lower()
    if low in ("", "now"):
        return now
    if low in ("today", "yesterday"):
        tz = get_tz(naive_tz)
        d = datetime.fromtimestamp(now, tz).date()
        if low == "yesterday":
            d -= timedelta(days=1)
        return datetime(d.year, d.month, d.day, tzinfo=tz).timestamp()
    try:
        return _from_number(float(text))
    except ValueError:
        pass
    m = _REL_RE.match(low)
    if m:
        delta = parse_duration(m.group(2))
        return now - delta if m.group(1) == "-" else now + delta
    iso = text.replace(" ", "T", 1) if re.match(r"^\d{4}-\d\d-\d\d \d", text) else text
    if iso.endswith(("Z", "z")):
        iso = iso[:-1] + "+00:00"
    # Python < 3.11 fromisoformat accepts only 0, 3 or 6 fractional digits
    iso = re.sub(r"(\.\d{1,6})\d*", lambda mm: mm.group(1).ljust(7, "0"), iso, count=1)
    try:
        dt = datetime.fromisoformat(iso)
    except ValueError:
        raise ValueError(f"unrecognised time {value!r}") from None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=get_tz(naive_tz))
    return dt.timestamp()


def to_server(epoch: float) -> str:
    """Server parameter form: epoch seconds with millisecond precision."""
    return f"{epoch:.3f}"


def format_time(epoch: float, tz: str = "UTC") -> str:
    """ISO-8601 with offset, millisecond precision."""
    return datetime.fromtimestamp(epoch, get_tz(tz)).isoformat(timespec="milliseconds")


def split_interval(t0: float, t1: float, chunk: float):
    """Yield (a, b) sub-intervals of [t0, t1] no longer than ``chunk``."""
    if chunk <= 0 or t1 - t0 <= chunk:
        yield t0, t1
        return
    a = t0
    while a < t1:
        b = min(a + chunk, t1)
        yield a, b
        a = b
