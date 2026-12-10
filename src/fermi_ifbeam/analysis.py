"""Small, dependency-free analysis helpers and the optional pandas adapter."""
from __future__ import annotations

import math
from collections import defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence

from .models import Measurement
from .timeutil import format_time


def summarize(rows: Sequence[Measurement], element: int = 0,
              threshold: Optional[float] = None, tz: str = "UTC") -> Dict[str, Any]:
    """Count, mean, standard deviation, min, max, sum and time span of one
    element of a series. With ``threshold`` also the fraction of samples
    above it (e.g. beam-on fraction for a toroid) and the sum above it."""
    vals = [r.values[element] for r in rows
            if len(r.values) > element and not math.isnan(r.values[element])]
    out: Dict[str, Any] = {"count": len(rows), "valid": len(vals)}
    if rows:
        out["first"] = format_time(rows[0].time, tz)
        out["last"] = format_time(rows[-1].time, tz)
        out["units"] = rows[0].units
        out["name"] = rows[0].name
    if vals:
        n = len(vals)
        mean = sum(vals) / n
        var = sum((v - mean) ** 2 for v in vals) / (n - 1) if n > 1 else 0.0
        out.update(mean=mean, std=math.sqrt(var), min=min(vals), max=max(vals), sum=sum(vals))
        if threshold is not None:
            above = [v for v in vals if v > threshold]
            out.update(threshold=threshold, fraction_above=len(above) / n, sum_above=sum(above))
    return out


def group_by_name(rows: Iterable[Measurement]) -> Dict[str, List[Measurement]]:
    out: Dict[str, List[Measurement]] = defaultdict(list)
    for r in rows:
        out[r.name].append(r)
    return dict(out)


def downsample(rows: Sequence[Measurement], max_points: int) -> List[Measurement]:
    """Every k-th sample so that at most ``max_points`` remain (keeps the
    last sample). For averaging use the server's bin_seconds instead."""
    n = len(rows)
    if max_points <= 0 or n <= max_points:
        return list(rows)
    step = math.ceil(n / max_points)
    out = list(rows[::step])
    if out[-1] is not rows[-1]:
        out[-1] = rows[-1]
    return out


def _pandas():
    try:
        import pandas as pd
    except ImportError as exc:  # pragma: no cover
        raise ImportError("pandas is required: pip install 'fermi-ifbeam-accesslib[pandas]'") from exc
    return pd


def to_dataframe(rows: Iterable[Measurement], tz: str = "UTC", expand_vectors: bool = False):
    """Long-format DataFrame: time (tz-aware), clock_ms, event, name, units,
    value, values. With ``expand_vectors`` array elements become columns
    v0, v1, ..."""
    pd = _pandas()
    rows = list(rows)
    df = pd.DataFrame({
        "time": pd.to_datetime([r.clock_ms for r in rows], unit="ms", utc=True),
        "clock_ms": [r.clock_ms for r in rows],
        "event": [r.event for r in rows],
        "name": [r.name for r in rows],
        "units": [r.units for r in rows],
        "value": [r.value for r in rows],
        "values": [list(r.values) for r in rows],
    })
    if tz and tz.upper() != "UTC":
        from .timeutil import get_tz
        df["time"] = df["time"].dt.tz_convert(get_tz(tz))
    if expand_vectors and rows:
        width = max(len(r.values) for r in rows)
        expanded = pd.DataFrame([list(r.values) + [math.nan] * (width - len(r.values)) for r in rows],
                                columns=[f"v{i}" for i in range(width)])
        df = pd.concat([df.drop(columns=["values"]), expanded], axis=1)
    return df


def to_wide(rows: Iterable[Measurement], tz: str = "UTC", element: int = 0):
    """Wide DataFrame indexed by time with one column per device (element
    ``element`` of arrays). Rows of a bundle share the event clock, so each
    index entry is one event."""
    pd = _pandas()
    df = to_dataframe(rows, tz=tz)
    if df.empty:
        return df
    df["v"] = [v[element] if len(v) > element else math.nan for v in df["values"]]
    return df.pivot_table(index="time", columns="name", values="v", aggfunc="last")
