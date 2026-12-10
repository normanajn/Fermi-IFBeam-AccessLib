"""Data classes returned by the client and the catalogue."""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from .timeutil import format_time, get_tz


@dataclass(frozen=True)
class Measurement:
    """One reading of one device on one event.

    ``values`` holds every element; scalar devices have one element. Clocks
    are integer epoch milliseconds (UTC), as stored by the server.
    """
    name: str
    clock_ms: int
    values: Tuple[float, ...]
    units: str = ""
    event: str = ""

    @property
    def time(self) -> float:
        """Epoch seconds."""
        return self.clock_ms / 1000.0

    @property
    def value(self) -> float:
        """First element (the scalar value for scalar devices); NaN if empty."""
        return self.values[0] if self.values else math.nan

    @property
    def is_vector(self) -> bool:
        return self.name.endswith("[]") or len(self.values) > 1

    def datetime(self, tz: str = "UTC") -> datetime:
        return datetime.fromtimestamp(self.time, get_tz(tz))

    def to_dict(self, tz: str = "UTC") -> Dict[str, Any]:
        return {
            "event": self.event,
            "name": self.name,
            "time": format_time(self.time, tz),
            "clock_ms": self.clock_ms,
            "units": self.units,
            "value": None if not self.values or math.isnan(self.value) else self.value,
            "values": [None if math.isnan(v) else v for v in self.values]
            if self.is_vector else None,
        }


@dataclass(frozen=True)
class LastEvent:
    event: str
    clock_ms: int
    time_text: str

    @property
    def time(self) -> float:
        return self.clock_ms / 1000.0


@dataclass
class BundleInfo:
    """One row of the bundle table on the web application's Bundles page."""
    name: str
    event: str
    device_count: int
    modified_by: str = ""
    modified_date: str = ""
    group: str = ""
    collectable: Optional[bool] = None
    storage: str = ""
    udp: Optional[bool] = None
    hosts: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class BundleDefinition:
    """Contents of a bundle (from the bundle editor page, read only)."""
    name: str
    event: str
    devices: List[str]
    collectable: Optional[bool] = None
    storage: str = ""
    udp: Optional[bool] = None
    hosts: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class BundleHistoryEntry:
    updated: str
    updated_by: str
    event: str
    deleted: str
    device_count: str
    collectable: str
    storage: str
    udp: str
    hosts: str
    group: str
    comment: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class CollectorHeartbeat:
    collector: str
    host: str
    last_seen: float        # epoch seconds
    pid: Optional[int] = None

    def age(self, now: float) -> float:
        return now - self.last_seen

    def to_dict(self, now: Optional[float] = None, tz: str = "UTC") -> Dict[str, Any]:
        d = {"collector": self.collector, "host": self.host,
             "last_seen": format_time(self.last_seen, tz), "pid": self.pid}
        if now is not None:
            d["age_seconds"] = round(self.age(now), 1)
        return d
