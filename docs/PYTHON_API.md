# Python API (`fermi_ifbeam`)

Man pages: `fermi_ifbeam(3)`, `IFBeamClient(3)`, `IFBeamCatalog(3)`,
`BeamFolder(3)`, `fermi_ifbeam.analysis(3)`.

## Settings

```python
from fermi_ifbeam import load_settings, IFBeamClient
s = load_settings({"timeout": 30}, config_file=None, env_file=None)
s.as_dict(with_sources=True)        # value and origin of every setting
c = IFBeamClient(s)                 # or IFBeamClient(timeout=30, cache_enabled=True)
```

| Field | Default | Meaning |
|---|---|---|
| `urls` | ifb-data, dbdata3vm, dbweb-a | `/ifbeam/data` hosts, tried in order |
| `status_urls` | dbdata3vm, dbweb-a | `/memdb` and `/bmon` hosts |
| `timeout`, `retries`, `retry_backoff` | 120, 2, 1.0 | per request; retries on connection errors, 503, 504 |
| `variable_chunk_seconds` | 3600 | interval split for device series |
| `bundle_chunk_seconds` | 300 | interval split for bundles |
| `snapshot_lag_seconds` | 120 | default age of bundle/event snapshots |
| `tz`, `naive_tz` | UTC, America/Chicago | output zone; zone of offset-less input times |
| `use_native` | True | use `_native.parse_csv` for bodies > 64 kB |
| `cache_enabled`, `cache_url`, `cache_min_age_seconds` | False, sqlite in `~/.cache`, 600 | response cache |
| `app_url`, `sso_auth`, `sso_cookie_file`, `sso_user` | web app, cookie, `~/.fermi_sso.cookies`, "" | catalogue login |
| `mcp_max_rows` | 2000 | MCP row cap |

## `Measurement`

Frozen dataclass: `name`, `clock_ms` (int, UTC epoch ms), `values` (tuple),
`units`, `event`; properties `time` (epoch s), `value` (element 0 or NaN),
`is_vector`; methods `datetime(tz)`, `to_dict(tz)`.

## `IFBeamClient`

Times accept anything `parse_time` does: epoch, ISO-8601, relative strings,
`datetime`.

| Method | Returns | Server route |
|---|---|---|
| `get_variable(var, event, t=None)` | `Measurement` or None | `data?v&e[&t]&f=xml` |
| `get_variable_series(var, event, t0, t1=None, bin_seconds=None, chunk_seconds=None)` | list | `f=csv` chunked, or `bin&f=json` |
| `iter_variable_series(...)` | iterator | same, streaming per chunk |
| `get_variables(vars, event, t0, t1)` | dict name → list | |
| `get_bundle(bundle, t=None)` | list | `data?b&t&f=csv` |
| `get_bundle_series(bundle, t0, t1=None, devices=None, chunk_seconds=None)` / `iter_bundle_series` | list / iterator | `data?b&t0&t1` |
| `get_event_snapshot(event, t=None, devices=None)` | list | `data?e[&t]&f=csv` |
| `list_event_devices(event, pattern=None)` | `[{name, units, length}]` | snapshot |
| `last_event_time(event)` | `LastEvent` | `data/last_event_time` |
| `data_loss()`, `out_of_time_data(window, event)`, `logger_crosscheck()` | dict | `data/...` |
| `collector_heartbeats()`, `collector_processes()`, `collector_files()`, `collector_events(event="*")`, `memdb(path)` | lists / dicts | `memdb/get/Collector/...` |
| `health(stale_after=120)` | dict with `ok` | memdb |
| `replication_status()` | list | `app/get_event_timestmaps` (public) |
| `spill_time(t, spill_type="a9", beamline="numimon")` | dict | `bmon/...` |
| `ping()` | per-host reachability | |
| `raw_get(path, params, cache_t1=None)` | body text | any |

`devices` arguments take exact names or globs (`E:MM*`, `E:HP*[]`).
Array elements: `"E:HIBTGT[2]"` requests `E:HIBTGT[]` and returns element 2.

Exceptions (all `IFBeamError`): `ConnectionFailed`, `HTTPError` →
`BadRequest` → `NotFound` (`Bundle not found`), `ServerError` (5xx; also the
server's answer to unsupported format combinations), `SSOError`.

## `IFBeamCatalog` (SSO)

```python
from fermi_ifbeam import IFBeamCatalog
cat = IFBeamCatalog()                      # cookie jar by default
cat.whoami(); cat.list_bundles(group="NuMI", pattern="Muon")
cat.get_bundle_definition("NuMI_Muon").devices
cat.bundle_history("NuMI_Muon"); cat.list_events()
```

`IFBeamCatalog(settings, session=...)` accepts an existing authenticated
`requests.Session` (e.g. a `FermiSSOSession` you already hold).

## `BeamFolder`, `BeamFolderScanner`

Port of the legacy C++ API; see `BeamFolder(3)` and notebook 05.

## `fermi_ifbeam.analysis`

`summarize(rows, element=0, threshold=None)`, `group_by_name(rows)`,
`downsample(rows, max_points)`, `to_dataframe(rows, tz, expand_vectors)`,
`to_wide(rows, tz, element)` (pandas extra).

## Time helpers (`fermi_ifbeam.timeutil`)

`parse_time(value, now=None, naive_tz="America/Chicago") -> float`,
`parse_duration("1h30m")`, `format_time(epoch, tz)`, `split_interval`.
