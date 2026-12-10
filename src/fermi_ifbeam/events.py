"""Static table of known events (fermi_ifbeam/data/events.yaml)."""
from __future__ import annotations

from typing import Dict, List

_CACHE: Dict[str, dict] = {}


def known_events() -> Dict[str, dict]:
    if not _CACHE:
        import yaml
        try:
            from importlib.resources import files
            text = files("fermi_ifbeam").joinpath("data/events.yaml").read_text()
        except (ImportError, AttributeError):  # Python 3.8 fallback
            import pkgutil
            text = pkgutil.get_data("fermi_ifbeam", "data/events.yaml").decode()
        _CACHE.update((yaml.safe_load(text) or {}).get("events", {}))
    return dict(_CACHE)


def event_list() -> List[Dict[str, str]]:
    return [dict(event=k, **v) for k, v in known_events().items()]
