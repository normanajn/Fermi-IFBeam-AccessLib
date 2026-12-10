"""Python port of the legacy ifbeam ``BeamFolder`` / ``BeamFolderScanner``.

Semantics follow fnal-fife/ifbeam src/ifbeam.cc:

* the folder caches one bundle interval of ``time_width`` seconds; the
  window is aligned to 60 s (width <= 600), 900 s (<= 2700) or 3600 s
* ``get_named_data(when, "A,B[3],C@")`` returns the values of the named
  devices at the bundle event whose time is within ``epsilon`` of ``when``
  (``[n]`` selects an array element, a trailing ``@`` also returns the
  actual sample time)
* ``get_named_vector(when, "E:X[]")`` returns the whole array, and raises
  if the nearest sample is further than ``valid_window`` seconds away

The legacy CamelCase method names are provided as aliases so existing
analysis code can be ported by changing only the import.
"""
from __future__ import annotations

import bisect
import math
from typing import Dict, Iterator, List, Optional, Tuple, Union

from .client import IFBeamClient
from .errors import IFBeamError
from .models import Measurement


class BeamFolderError(IFBeamError):
    """Variable not found / no data / stale data (legacy WebAPIException)."""


def _round_to(width: float) -> int:
    if width <= 600:
        return 60
    if width <= 2700:
        return 900
    return 3600


class BeamFolder:
    def __init__(self, bundle_name: str, url: str = "", time_width: float = 1200.0,
                 client: Optional[IFBeamClient] = None):
        self.bundle = bundle_name
        self.time_width = float(time_width)
        if client is None:
            client = IFBeamClient(urls=[url]) if url else IFBeamClient()
        self.client = client
        self.epsilon = 0.125
        self.valid_window = 120.0
        self.throw_on_empty = True
        self.cache_start = 0.0
        self.cache_end = 0.0
        # name -> (sorted times, measurements)
        self._by_name: Dict[str, Tuple[List[float], List[Measurement]]] = {}
        self._rows: List[Measurement] = []

    # ---------------------------------------------------------------- cache
    def fill_cache(self, when: float) -> None:
        if self.cache_start <= when < self.cache_end:
            return
        r = _round_to(self.time_width)
        t0 = math.floor(when / r) * r
        t1 = math.ceil((when + self.time_width) / r) * r
        rows = self.client.get_bundle_series(self.bundle, t0, t1)
        rows.sort(key=lambda m: (m.clock_ms, m.name))
        self._rows = rows
        self._by_name = {}
        for m in rows:
            times, ms = self._by_name.setdefault(m.name, ([], []))
            times.append(m.time)
            ms.append(m)
        self.cache_start, self.cache_end = float(t0), float(t1)
        if not rows and self.throw_on_empty:
            raise BeamFolderError(f"no ifbeam data for bundle {self.bundle} at {when:.3f}")

    def _nearest(self, name: str, when: float) -> Measurement:
        entry = self._by_name.get(name)
        if not entry:
            raise BeamFolderError(f"{name} -- variable not found")
        times, ms = entry
        i = bisect.bisect_left(times, when)
        cand = [j for j in (i - 1, i) if 0 <= j < len(times)]
        j = min(cand, key=lambda k: abs(times[k] - when))
        return ms[j]

    # ------------------------------------------------------------- accessors
    def set_epsilon(self, e: float) -> None:
        self.epsilon = float(e)

    def set_valid_window(self, w: float) -> None:
        self.valid_window = float(w)

    def get_valid_window(self) -> float:
        return self.valid_window

    def get_named_data(self, when: float, variable_list: str) -> List[Union[float, Tuple[float, float]]]:
        """Values for a comma-separated list; entries with '@' give
        (value, time) tuples."""
        self.fill_cache(when)
        out: List[Union[float, Tuple[float, float]]] = []
        for spec in [v.strip() for v in variable_list.split(",") if v.strip()]:
            want_time = "@" in spec
            spec = spec.replace("@", "")
            index = 0
            name = spec
            if "[" in spec:
                base, _, rest = spec.partition("[")
                idx = rest.rstrip("]")
                index = int(idx) if idx else 0
                name = base + "[]"
            m = self._nearest(name, when)
            if abs(m.time - when) > self.epsilon:
                raise BeamFolderError(f"{name} -- variable not found")
            if index >= len(m.values):
                raise BeamFolderError(f"{name} -- not that many values in vector")
            val = m.values[index]
            out.append((val, m.time) if want_time else val)
        return out

    def get_named_vector(self, when: float, variable_name: str) -> Tuple[List[float], float]:
        """(values, actual_time) for an array device."""
        self.fill_cache(when)
        m = self._nearest(variable_name, when)
        if abs(m.time - when) > self.valid_window:
            raise BeamFolderError(f"{variable_name} -- only stale data found")
        if abs(m.time - when) > self.epsilon:
            raise BeamFolderError(f"{variable_name} -- variable not found")
        return list(m.values), m.time

    def get_time_list(self, lookfor: str = "") -> List[float]:
        if not self._rows:
            return []
        name = lookfor or self._rows[0].name
        return list(self._by_name.get(name, ([], []))[0])

    def get_device_list(self) -> List[str]:
        seen: Dict[str, None] = {}
        for m in self._rows:
            seen.setdefault(m.name, None)
        return list(seen)

    def get_cache_start_time(self) -> float:
        return self.cache_start

    def get_cache_end_time(self) -> float:
        return self.cache_end

    # legacy names
    FillCache = fill_cache
    GetNamedData = get_named_data
    GetNamedVector = get_named_vector
    GetTimeList = get_time_list
    GetDeviceList = get_device_list
    GetCacheStartTime = get_cache_start_time
    GetCacheEndTime = get_cache_end_time
    setValidWindow = set_valid_window
    getValidWindow = get_valid_window


class BeamFolderScanner(BeamFolder):
    """Iterate over every row of a bundle from ``start_time`` onward.

    ``for t, name, values in BeamFolderScanner("NuMI_Muon", t0, end_time=t1)``
    """

    def __init__(self, bundle: str, start_time: float, end_time: Optional[float] = None,
                 url: str = "", time_width: float = 1200.0,
                 client: Optional[IFBeamClient] = None):
        super().__init__(bundle, url, time_width, client)
        self.throw_on_empty = False
        self.end_time = end_time
        self._slot = 0
        self._last_key: Optional[Tuple[int, str]] = None
        self.fill_cache(start_time)
        self._skip_before = start_time

    def next_data_row(self) -> Optional[Tuple[float, str, List[float]]]:
        import time as _t
        stop = self.end_time if self.end_time is not None else _t.time()
        while True:
            while self._slot < len(self._rows):
                m = self._rows[self._slot]
                self._slot += 1
                key = (m.clock_ms, m.name)
                if m.time < self._skip_before or (self._last_key and key <= self._last_key):
                    continue
                if m.time > stop:
                    return None
                self._last_key = key
                return m.time, m.name, list(m.values)
            if self.cache_end >= stop:
                return None
            self.fill_cache(self.cache_end + 0.001)
            self._slot = 0

    def __iter__(self) -> Iterator[Tuple[float, str, List[float]]]:
        while True:
            row = self.next_data_row()
            if row is None:
                return
            yield row

    def NextDataRow(self):  # legacy name; returns None at the end
        return self.next_data_row()
