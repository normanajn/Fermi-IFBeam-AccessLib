"""Layered configuration.

Priority, highest first:

1. explicit overrides (command-line options, keyword arguments)
2. environment variables (IFBEAM_*)
3. a .env file (./.env, then ~/.fermi_ifbeam.env; or --env-file)
4. YAML config files (--config / $IFBEAM_CONFIG, else ./config/ifbeam.yaml,
   then ~/.config/fermi_ifbeam/ifbeam.yaml; later files are overridden by
   earlier ones)
5. built-in defaults

Settings.sources records where each value came from (shown by ifbeam-diag).
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional

DEFAULT_URLS = [
    "https://ifb-data.fnal.gov:8104/ifbeam",
    "https://dbdata3vm.fnal.gov:9443/ifbeam",
    "https://dbweb-a.fnal.gov:8443/ifbeam",
]
# The ifb-data alias proxies only /ifbeam/data; /memdb and /bmon answer 502
# there after a 30 s gateway timeout, so status routes use their own list.
DEFAULT_STATUS_URLS = [
    "https://dbdata3vm.fnal.gov:9443/ifbeam",
    "https://dbweb-a.fnal.gov:8443/ifbeam",
]


@dataclass
class Settings:
    urls: List[str] = field(default_factory=lambda: list(DEFAULT_URLS))
    status_urls: List[str] = field(default_factory=lambda: list(DEFAULT_STATUS_URLS))
    timeout: float = 120.0
    retries: int = 2
    retry_backoff: float = 1.0
    user_agent: str = ""
    variable_chunk_seconds: float = 3600.0
    bundle_chunk_seconds: float = 300.0
    snapshot_lag_seconds: float = 120.0   # default age of bundle/event snapshots
    tz: str = "UTC"                       # output time zone: UTC, local, or IANA name
    naive_tz: str = "America/Chicago"     # zone assumed for ISO times without offset
    use_native: bool = True               # use the C++ parser when it is built
    cache_enabled: bool = False
    cache_url: str = "sqlite:///~/.cache/fermi_ifbeam/cache.sqlite"
    cache_min_age_seconds: float = 600.0  # only cache intervals ending this long ago
    app_url: str = "https://dbweb-a.fnal.gov:8443/ifbeam/app"
    sso_cookie_file: str = "~/.fermi_sso.cookies"
    sso_auth: str = "cookie"              # cookie | password | kerberos | yubikey
    sso_user: str = ""
    mcp_max_rows: int = 2000
    sources: Dict[str, str] = field(default_factory=dict, compare=False, repr=False)

    def as_dict(self, with_sources: bool = False) -> Dict[str, Any]:
        d = {f.name: getattr(self, f.name) for f in fields(self) if f.name != "sources"}
        if with_sources:
            return {k: {"value": v, "source": self.sources.get(k, "default")} for k, v in d.items()}
        return d


# environment variable -> setting name. Several names map to the same setting
# so that the SSO library's own variables are honoured.
ENV_MAP = {
    "IFBEAM_URLS": "urls",
    "IFBEAM_URL": "urls",
    "IFBEAM_STATUS_URLS": "status_urls",
    "IFBEAM_TIMEOUT": "timeout",
    "IFBEAM_RETRIES": "retries",
    "IFBEAM_RETRY_BACKOFF": "retry_backoff",
    "IFBEAM_USER_AGENT": "user_agent",
    "IFBEAM_VAR_CHUNK": "variable_chunk_seconds",
    "IFBEAM_BUNDLE_CHUNK": "bundle_chunk_seconds",
    "IFBEAM_SNAPSHOT_LAG": "snapshot_lag_seconds",
    "IFBEAM_TZ": "tz",
    "IFBEAM_NAIVE_TZ": "naive_tz",
    "IFBEAM_USE_NATIVE": "use_native",
    "IFBEAM_CACHE": "cache_enabled",
    "IFBEAM_CACHE_URL": "cache_url",
    "IFBEAM_CACHE_MIN_AGE": "cache_min_age_seconds",
    "IFBEAM_APP_URL": "app_url",
    "IFBEAM_SSO_COOKIE_FILE": "sso_cookie_file",
    "FERMI_SSO_COOKIE_FILE": "sso_cookie_file",
    "IFBEAM_SSO_AUTH": "sso_auth",
    "FERMI_SSO_AUTH": "sso_auth",
    "IFBEAM_SSO_USER": "sso_user",
    "FERMI_USER": "sso_user",
    "IFBEAM_MCP_MAX_ROWS": "mcp_max_rows",
}
# The IFBEAM_* name wins over the FERMI_* alias when both are set.
_ENV_PRIORITY = sorted(ENV_MAP, key=lambda k: 0 if k.startswith("IFBEAM_") else 1)

# YAML layout (config/ifbeam.yaml) -> setting name
YAML_MAP = {
    ("server", "urls"): "urls",
    ("server", "status_urls"): "status_urls",
    ("server", "timeout"): "timeout",
    ("server", "retries"): "retries",
    ("server", "retry_backoff"): "retry_backoff",
    ("server", "user_agent"): "user_agent",
    ("query", "variable_chunk_seconds"): "variable_chunk_seconds",
    ("query", "bundle_chunk_seconds"): "bundle_chunk_seconds",
    ("query", "snapshot_lag_seconds"): "snapshot_lag_seconds",
    ("query", "use_native"): "use_native",
    ("time", "output_tz"): "tz",
    ("time", "naive_tz"): "naive_tz",
    ("cache", "enabled"): "cache_enabled",
    ("cache", "url"): "cache_url",
    ("cache", "min_age_seconds"): "cache_min_age_seconds",
    ("sso", "app_url"): "app_url",
    ("sso", "cookie_file"): "sso_cookie_file",
    ("sso", "auth"): "sso_auth",
    ("sso", "user"): "sso_user",
    ("mcp", "max_rows"): "mcp_max_rows",
}


def _coerce(name: str, value: Any) -> Any:
    default = getattr(Settings(), name)
    if isinstance(default, bool):
        if isinstance(value, bool):
            return value
        return str(value).strip().lower() in ("1", "true", "yes", "on")
    if isinstance(default, list):
        if isinstance(value, (list, tuple)):
            return [str(v).strip() for v in value if str(v).strip()]
        return [v.strip() for v in str(value).replace(";", ",").split(",") if v.strip()]
    if isinstance(default, float):
        return float(value)
    if isinstance(default, int):
        return int(value)
    return str(value)


def read_env_file(path: Path) -> Dict[str, str]:
    """Minimal .env reader: KEY=VALUE lines, # comments, optional quotes,
    optional leading 'export '."""
    out: Dict[str, str] = {}
    try:
        text = path.read_text()
    except OSError:
        return out
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[7:]
        k, _, v = line.partition("=")
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
            v = v[1:-1]
        out[k.strip()] = v
    return out


def default_config_paths() -> List[Path]:
    return [Path.cwd() / "config" / "ifbeam.yaml",
            Path.home() / ".config" / "fermi_ifbeam" / "ifbeam.yaml"]


def load_settings(overrides: Optional[Mapping[str, Any]] = None,
                  config_file: Optional[str] = None,
                  env_file: Optional[str] = None,
                  use_env_file: bool = True,
                  environ: Optional[Mapping[str, str]] = None) -> Settings:
    """Resolve settings from all layers. ``overrides`` holds command-line or
    keyword values; entries whose value is None are ignored."""
    s = Settings()
    environ = os.environ if environ is None else environ

    # 4. YAML files, lowest priority first
    paths: List[Path] = []
    explicit = config_file or environ.get("IFBEAM_CONFIG")
    if explicit:
        paths = [Path(explicit).expanduser()]
    else:
        paths = [p for p in reversed(default_config_paths()) if p.is_file()]
    for p in paths:
        try:
            import yaml  # PyYAML
        except ImportError:  # pragma: no cover
            break
        try:
            data = yaml.safe_load(p.read_text()) or {}
        except (OSError, yaml.YAMLError) as exc:
            if explicit:
                raise
            import warnings
            warnings.warn(f"ignoring unreadable config {p}: {exc}")
            continue
        for (section, key), name in YAML_MAP.items():
            sec = data.get(section) or {}
            if isinstance(sec, dict) and key in sec and sec[key] is not None:
                setattr(s, name, _coerce(name, sec[key]))
                s.sources[name] = f"config:{p}"

    # 3. .env file
    if use_env_file:
        candidates = [Path(env_file).expanduser()] if env_file else \
            [Path.cwd() / ".env", Path.home() / ".fermi_ifbeam.env"]
        for p in candidates:
            if p.is_file():
                values = read_env_file(p)
                for key in reversed(_ENV_PRIORITY):
                    if key in values and values[key] != "":
                        setattr(s, ENV_MAP[key], _coerce(ENV_MAP[key], values[key]))
                        s.sources[ENV_MAP[key]] = f"envfile:{p}"
                break

    # 2. environment
    for key in reversed(_ENV_PRIORITY):
        if environ.get(key, "") != "":
            setattr(s, ENV_MAP[key], _coerce(ENV_MAP[key], environ[key]))
            s.sources[ENV_MAP[key]] = f"env:{key}"

    # 1. explicit overrides
    for name, value in (overrides or {}).items():
        if value is None:
            continue
        if not hasattr(s, name) or name == "sources":
            raise KeyError(f"unknown setting {name!r}")
        setattr(s, name, _coerce(name, value))
        s.sources[name] = "override"
    return s
