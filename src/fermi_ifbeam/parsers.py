"""Parsers for the data server's wire formats (docs/API.md section 3.2).

Four CSV schemas are recognised from their header line:

==================================== ===========================
header                               produced by
==================================== ===========================
Event,Variable,Clock,Units,Value(s)  v=&e=&t0=&t1=&f=csv
Name,Time,Clock,Units,Value(s)       b=&t=           (bundle snapshot)
timestamp,name,units,value(s)        b=&t0=&t1=      (bundle interval)
name,clock,units,value(s)            e=[&t=]         (event snapshot)
==================================== ===========================
"""
from __future__ import annotations

import csv
import io
import json
import math
import re
import xml.etree.ElementTree as ET
from typing import Dict, List, Optional

from .models import LastEvent, Measurement

_SCHEMAS = {
    "event,variable,clock,units,value(s)": ("event", "name", "clock", "units"),
    "name,time,clock,units,value(s)": ("name", None, "clock", "units"),
    "timestamp,name,units,value(s)": ("clock", "name", "units"),
    "name,clock,units,value(s)": ("name", "clock", "units"),
}


def _float(s: str) -> float:
    s = s.strip()
    if not s:
        return math.nan
    try:
        return float(s)
    except ValueError:
        # hex integers appear when the server's hex option is used
        try:
            return float(int(s, 16))
        except ValueError:
            return math.nan


def _clock_ms(s) -> int:
    x = float(s)
    return int(round(x * 1000)) if abs(x) < 1e11 else int(round(x))


def parse_csv(text: str, event: str = "") -> List[Measurement]:
    """Parse any of the four CSV schemas. ``event`` fills in the event for
    schemas that do not carry one (bundle and event-snapshot files)."""
    lines = text.lstrip("﻿").splitlines()
    if not lines:
        return []
    header = lines[0].strip().lower().replace(" ", "")
    cols = _SCHEMAS.get(header)
    if cols is None:
        if header.startswith("<"):
            raise ValueError("expected CSV, got HTML/XML")
        raise ValueError(f"unrecognised CSV header {lines[0][:80]!r}")
    nfix = len(cols)
    out: List[Measurement] = []
    for row in csv.reader(io.StringIO("\n".join(lines[1:]))):
        if not row or (len(row) == 1 and not row[0].strip()):
            continue
        rec: Dict[str, str] = {}
        for key, val in zip(cols, row):
            if key:
                rec[key] = val
        try:
            clock = _clock_ms(rec["clock"])
        except (KeyError, ValueError):
            continue
        values = tuple(_float(v) for v in row[nfix:])
        out.append(Measurement(name=rec.get("name", ""), clock_ms=clock, values=values,
                               units=rec.get("units", ""), event=rec.get("event", event)))
    return out


def parse_xml(text: str) -> List[Measurement]:
    """Parse <ifbeam-dataset-single-variable> documents."""
    text = text.strip()
    if not text:
        return []
    if not text.startswith("<"):
        # bundle queries ignore f=xml and answer CSV
        return parse_csv(text)
    root = ET.fromstring(text)
    out = []
    for el in root.iter("variable"):
        body = (el.text or "").strip()
        values = tuple(_float(v) for v in body.split(",")) if body else ()
        out.append(Measurement(name=el.get("name", ""), clock_ms=_clock_ms(el.get("clock", "0")),
                               values=values, units=el.get("units", ""),
                               event=el.get("event", "")))
    return out


def parse_json(text: str) -> List[Measurement]:
    """Parse the Google-Charts style JSON (binned or not).

    Element values come from ``c[1:]`` (``value`` carries element 0 only).
    Binned output reports ``clock`` in seconds; _clock_ms normalises it.
    """
    data = json.loads(text)
    out = []
    for row in data.get("rows", []):
        cells = row.get("c", [])
        values = tuple(math.nan if c is None or c.get("v") is None else float(c["v"])
                       for c in cells[1:])
        if not values and row.get("value") is not None:
            values = (float(row["value"]),)
        clock = row.get("clock", 0)
        if abs(float(clock)) < 1e11 and row.get("time"):
            # binned rows: clock is whole seconds, 'time' keeps the fraction
            from .timeutil import parse_time
            clock_ms = int(round(parse_time(row["time"]) * 1000))
        else:
            clock_ms = _clock_ms(clock)
        out.append(Measurement(name=row.get("variable", ""), clock_ms=clock_ms,
                               values=values, units=row.get("units", ""),
                               event=row.get("event", "")))
    return out


def parse_last_event(text: str) -> LastEvent:
    d = json.loads(text)
    clock_ms = int(d.get("clock", 0))
    if d.get("time"):
        # 'clock' is truncated to whole seconds; 'time' keeps the milliseconds
        from .timeutil import parse_time
        try:
            clock_ms = int(round(parse_time(d["time"]) * 1000))
        except ValueError:
            pass
    return LastEvent(event=d.get("event", ""), clock_ms=clock_ms, time_text=d.get("time", ""))


_VEC_INDEX = re.compile(r"^(.*)\[(\d+)\]$")


def split_vector_index(name: str):
    """'E:HIBTGT[2]' -> ('E:HIBTGT[]', 2); 'E:TOR101' -> ('E:TOR101', None);
    'E:HIBTGT[]' -> ('E:HIBTGT[]', None)."""
    m = _VEC_INDEX.match(name.strip())
    if m:
        return m.group(1) + "[]", int(m.group(2))
    return name.strip(), None


def select_element(rows: List[Measurement], index: Optional[int], name: str) -> List[Measurement]:
    if index is None:
        return rows
    out = []
    for r in rows:
        v = (r.values[index],) if index < len(r.values) else (math.nan,)
        out.append(Measurement(name=name, clock_ms=r.clock_ms, values=v, units=r.units, event=r.event))
    return out
