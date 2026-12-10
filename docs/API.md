# IFBeam Data Server — REST API Reference

This document describes the HTTP interface of the Fermilab IFBeam data server
as observed on 2026-12-10 (server versions `v11.5.1` data pages, `v11.6.13`
web application). Nothing here is from an official specification: every
statement was verified against the live service, and the responses used to
verify it are stored under `tests/fixtures/`.

The service is read by this project only. The web application also has routes
that change server state (bundle editing, collector restarts, alert resets,
Device Monitor list edits); they are listed in
[§7](#7-state-changing-routes-not-implemented) so that they can be avoided,
and are not implemented by any part of this project.

## 1. Hosts

| Base URL | Role | Auth for `/ifbeam/data`, `/memdb`, `/bmon` | Auth for `/ifbeam/app` |
|---|---|---|---|
| `https://ifb-data.fnal.gov:8104/ifbeam` | DNS alias used by the legacy `ifbeam`/`libwda` clients; **proxies `/ifbeam/data` only** — `/memdb` and `/bmon` return nginx `502` after a 30 s gateway timeout | none | n/a |
| `https://dbdata3vm.fnal.gov:9443/ifbeam` | data server named in the app's own pages | none | n/a |
| `https://dbweb-a.fnal.gov:8443/ifbeam` | web application front end (load balanced; backends `dbweb1`, `dbweb2`) | none | Fermilab SSO |

All three serve identical `/data/...` responses. The library sends `/data`
requests to `ifb-data`, then `dbdata3vm`, then `dbweb-a` (setting `urls`), and
`/memdb` and `/bmon` requests to `dbdata3vm`, then `dbweb-a` (setting
`status_urls`). A `502` fails over to the next host at once, and the host is
skipped for that route for the life of the client.

SSO for `/ifbeam/app/...` is a Shibboleth SP: an unauthenticated request is
`302` to `/ifbeam/app/sso/?p=<path>` and on to `pingprod.fnal.gov`. A
`FermiSSOSession` (from `Fermi-SSO-AccessLib`) with a valid cookie jar
completes the login transparently and lands on the backend host
(`dbweb1.fnal.gov:8443`). Pages that are public under `/ifbeam/app`:
`/`, `data_access`, `Dash/`, `a9_monitor`, `get_event_timestmaps`.

## 2. Concepts

* **Device / variable** — an ACNET device name such as `E:TOR101`
  (`<letter>:<name>`). Array devices carry a `[]` suffix (`E:HIBTGT[]`) and
  **must be requested with it**; `E:HIBTGT` (no brackets) returns no rows.
  The server does not support element indexing (`E:HIBTGT[2]` returns no
  rows); clients slice locally.
* **Event** — the ACNET clock event or periodic trigger on which the device
  was read: `e,a9` (NuMI), `e,1d` (BNB), `e,8f`, `p,5000` (every 5 s),
  `p,60000`, `q,300000`, `z,pdune` (external), `1min`, `5min`, ...
  The device list of an event is not published; it can be obtained from an
  event snapshot (§3.4).
* **Bundle** — a named set of devices read on one event (e.g. `NuMI_Muon`,
  20 devices on `e,a9`). Names prefixed `collect.`/`collector.` are the
  collector configurations; `external.` are externally fed.
* **Clock** — integer epoch **milliseconds** (UTC). Exception: binned JSON
  (§3.2) reports epoch **seconds**.

## 3. `/ifbeam/data/data` — data retrieval

`GET {base}/data/data?<params>`

| Param | Meaning |
|---|---|
| `v` | device name (single-variable query) |
| `e` | event; required with `v` (`400 Event must be specified` otherwise) |
| `b` | bundle name (bundle query) |
| `t` | single time: return the sample **nearest** to `t` (default: latest) |
| `t0`, `t1` | interval, `t0 < clock <= t1` approx.; reversed interval → no rows |
| `f` | `csv`, `xml`, `json`, `html` (see the format matrix) |
| `bin` | bin width in seconds, only meaningful with `f=json` |

### Time syntax (`t`, `t0`, `t1`)

| Form | Example | Notes |
|---|---|---|
| epoch seconds, fractional | `1796934686.5` | recommended; unambiguous |
| ISO-8601 naive | `2026-12-10T10:00:00` | interpreted as **US/Central** local time |
| ISO-8601 with numeric offset | `2012-11-11T11:11:11-05:00` | accepted |
| ISO-8601 with `Z` | `2026-12-10T16:00:00Z` | **HTTP 500** — do not use |
| relative | `-11h`, `-5d`, `-70s`, `-10m` | relative to server "now" |
| `now` | `now` | |

The client always resolves times locally and sends epoch seconds with
millisecond precision; this makes requests cacheable and timezone-safe.

### 3.1 Format matrix

| Query | `csv` | `xml` | `json` | `html` |
|---|---|---|---|---|
| `v,e` single time (`t` or none) | **500** | ok | ok | ok |
| `v,e,t0,t1` | ok (default `xml` if `f` omitted) | ok | ok | ok |
| `v,e,t0,t1,bin` | broken (seconds clock, empty values) | — | ok (binned) | — |
| `b` single time | ok (`f` ignored) | csv returned | csv | csv |
| `b,t0,t1` | ok (`f` ignored; csv) | csv returned | csv | csv |
| `e` only, optional `t` (event snapshot) | ok | **500** | **500** | — |
| `e,t0,t1` | `t0/t1` ignored: returns the latest snapshot | | | |

`f=tsv` (documented on the server's own page) returns HTTP 500.

### 3.2 Response schemas

**Single variable, interval, CSV** (`Event,Variable,Clock,Units,Value(s)`):

```
Event,Variable,Clock,Units,Value(s)
"e,a9",E:TOR101,1796934687217,E12,47.08833294920727
"e,a9",E:HIBTGT[],1796934686142,sum,8957.47,8582.43,8820.76,...
```

Array devices continue with one column per element.

**Single variable, XML** (single time or interval):

```xml
<ifbeam-dataset-single-variable variable="E:TOR101" event="e,a9" units="">
  <variable name="E:TOR101" event="e,a9" units="E12"
            time="2026-12-10T14:31:26.151000-06:00" clock="1796934686151">46.636
  </variable>
</ifbeam-dataset-single-variable>
```

Array values are comma-separated in the element text.

**Single variable, JSON** — a Google Charts DataTable with extra keys per row:

```json
{"cols":[{"id":"T","label":"Time","type":"datetime"},{"id":"V","label":"Value","type":"number"}],
 "rows":[{"c":[{"v":"Date(2026, 11, 10, 14, 31, 26)","f":"2026-12-10 14:31:26.151000-06:00"},{"v":46.63}],
          "value":46.63,"units":"E12","time":"2026-12-10T14:31:26.151000-06:00",
          "clock":1796934686151,"event":"e,a9","variable":"E:TOR101"}]}
```

* Array devices: all elements are in `c[1:]`; `value` holds element 0 only.
* `Date(...)` is a JavaScript month-zero date. In un-binned output it is local
  (US/Central) time; **in binned output it is UTC**. Use `time`/`f`, which
  carry an explicit offset.
* Binned output (`bin=N`): one row per bin, `value` is the bin mean, `clock`
  is epoch **seconds**, `time` has offset `+00:00`.

**Bundle, single time** (`Name,Time,Clock,Units,Value(s)`):

```
Name,Time,Clock,Units,Value(s)
E:MM1GPR,2026-12-10T14:31:26.150000-06:00,1796934686150,TORR,796.90625
```

**Bundle, interval** (`timestamp,name,units,value(s)`):

```
timestamp,name,units,value(s)
1796934686150,E:MM1GPR,TORR,796.90625
```

The interval file is ordered by timestamp, then device. Its size scales as
(devices × events): `NuMI_Physics_A9` over 2 minutes is ~1 MB.

**Event snapshot** (`name,clock,units,value(s)`), content type `text/csv`:

```
name,clock,units,value(s)
E:BAFT1,1796934686151,degC,50.0030517578125
```

Every device read on that event at the snapshot time (~577 for `e,a9`).

### 3.3 Snapshot timing

Within roughly one to two minutes of now, a bundle snapshot (`b=&t=`)
returns only the header line, and an event snapshot (`e=&t=`) returns only the
devices stored so far (105 of 577 rows for `e,a9` in one test). Devices of
one event are written progressively. The client therefore defaults the
snapshot time to now − `snapshot_lag_seconds` (120 s).

When the beam stops, the last stored event is also partial (11 devices for
`e,a9` on 2026-12-10 at 22:35), and no bundle event lies near "now". So a
default event snapshot is anchored 120 s before the event's newest stored
occurrence (`last_event_time`), and an empty default bundle snapshot steps
back 10 min, 30 min, 1 h, 4 h, 12 h and 1 day. An explicit time is never moved. Interval queries are
not affected. Bundle data also lags single-variable data: the newest
`E:TOR101` spill may not yet be in `NuMI_Muon`.

Within one bundle event, devices carry clocks that differ by about 1 ms
(e.g. `...686150` and `...686151`), so "same event" matching must use a
tolerance (the legacy `epsilon`, default 0.125 s).

Further observations (2026-12-10):

* An event snapshot can repeat a device row verbatim (10 of 576 rows for
  `e,a9`); the client removes exact duplicates.
* A bundle interval can include a row a fraction of a second before `t0`
  (09:54:59.529 for `t0` = 09:55:00).
* While the beam is off no `$A9`/`$1D` events are stored, so an empty
  interval is a real gap; binned queries return NaN bins for such periods,
  stamped at the bin centre.
* `last_event_time` reports `clock` truncated to whole seconds; `time` keeps
  the milliseconds.
* NuMI spills are 1.067 s apart (median over 2026-12-09).

### 3.4 Errors and empty results

| Condition | Response |
|---|---|
| unknown device, unknown event, empty interval | `200`, header line only |
| `v` without `e` | `400`, body `Event must be specified` |
| unknown bundle | `400`, body `Bundle not found` |
| unsupported format/time combination (§3.1) | `500`, Flask HTML error page |
| `Z` suffix in ISO time | `500` |

### 3.5 Performance (measured from FNAL VPN, 2026-12-10)

| Request | Size | Time |
|---|---|---|
| 1 h of a 1 Hz scalar (`E:TOR101`), csv | 122 kB | 0.07 s |
| 24 h of the same | 3.4 MB | 7.1 s |
| 24 h binned at 60 s, json | 650 kB | 0.6 s |
| `NuMI_Physics_A9` bundle, 2 min, csv | 1.0 MB | 0.13 s |

The client chunks long intervals (default 1 h per request for variables,
5 min for bundles; both configurable).

## 4. Other data-server routes (`/ifbeam/data/...`, no auth)

| Route | Returns |
|---|---|
| `last_event_time?event=e,a9` | `{"event","clock"(ms),"time"}` — newest stored event |
| `out_of_time_data?window=86400[&event=]` | `{"window","event","last_seen","data":[{event,device,min_clock,max_clock,count,max_store_time}], "__origin__"}` — samples stored with out-of-window clocks |
| `counts_db_data_logger` | `{"t0","t1","window","ifbeam_db_count","data_logger_count","event","device","cache_hit",...}` — A9 counter cross-check against the ACNET data logger |
| `data_loss` | `{"count":N,"loss":fraction}` — data loss over the last 24 h |

## 5. Collector status, `memdb` (no auth)

`GET {base}/memdb/get/Collector/<path>` returns the collectors' in-memory
status board as JSON. `*` is a wildcard for the last path element.

| Path | Content |
|---|---|
| `event/<event>` or `event/*` | recent event arrivals: `{event: [{"t", "data":{"id","clock","delay","t"}}]}` |
| `status/ping/*` | heartbeats: `{collector: {host: [{"t","data":{"t","pid"}}]}}` |
| `status/file/*` | last output file per collector/host: `{"name","nev","t"}` |
| `status/invoker/*` | per-host process table: `{host: [{"t","data":{collector:{"state","pid"}}}]}` |

## 6. Beam-monitor JSON (`/ifbeam/bmon/{numimon,bnbmon}/...`, no auth)

| Route | Returns |
|---|---|
| `get_spill_time?htime=<epoch>&spill_type=a9` | nearest spill: `{"htime","spill_type","spill","spill_epo"}` |
| `getBeamProfileJSON?dev=N&tstart=<epoch>` (numimon) | profile monitor plot data |
| `getGenMuonJSON?dev=N&tstart=<epoch>` | muon monitor plot data |
| `getGenHadronJSON?dev=N&tstart=<epoch>` (numimon) | hadron monitor plot data |
| `getBnbBeamProfileJSON?dev=N&tstart=<epoch>` (bnbmon) | BNB profile plot data |

These are display feeds for the web charts; the library exposes only
`get_spill_time`.

## 7. Web application (`/ifbeam/app/...`, SSO)

Read-only routes used by the catalogue part of the library:

| Route | Content | Parsed into |
|---|---|---|
| `GUI/` | bundle table: name, event, device count, last modified (user, date), group, collectable, storage, UDP, hosts | `BundleInfo` list |
| `GUI/edit_bundle?b=<name>` | bundle form: event, device list, collectable/storage/UDP, hosts (GET only renders the form) | `BundleDefinition` |
| `GUI/bundle_history?name=<name>` | change history table | `BundleHistoryEntry` list |
| `Browser/` | data browser; `<select name=e>` lists all known events | event list |
| `system_status`, `event_monitor` | dashboards built from the `memdb` routes of §5 | not parsed (use §5 directly) |
| `get_event_timestmaps` (public) | last event timestamps per collector | raw JSON |

### State-changing routes (not implemented)

`GUI/update_bundle` (POST), `GUI/create_bundle`, `AdminGUI/create_admin`,
`AdminGUI/create_group`, `system_status` → `restart_collector` (POST),
`vmon/reset_alert`, `vmon/remove_variable`, `vmon/update_variable`,
`vmon/upload_list`, `vmon/load_list`, `vmon/set_refresh_interval`,
`Browser/show_variable_action` (POST; a read, but form-driven HTML).
Some of these act on **GET**; automated crawlers must not follow links under
`/ifbeam/vmon/` or `/ifbeam/app/AdminGUI/`.

## 8. Mapping from the legacy clients

| Legacy (`libwda` / `ifbeam`) | URL | This project |
|---|---|---|
| `getBundleForTime(url,b,t)` | `data?b=&t=&f=csv` | `IFBeamClient.get_bundle(b, t)` |
| `getBundleForInterval(url,b,t0,t1)` | `data?b=&t0=&t1=&f=csv` | `get_bundle_series(b, t0, t1)` |
| `getEventVarForTime(url,e,v,t)` | `data?e=&v=&t=&f=csv` (now 500) | `get_variable(v, e, t)` (uses xml) |
| `getEventVarForInterval(url,e,v,t0,t1)` | `data?e=&v=&t0=&t1=&f=csv` | `get_variable_series(v, e, t0, t1)` |
| `BeamFolder::GetNamedData(t,"A,B[3]@",...)` | bundle interval around `t` | `BeamFolder.get_named_data()` (Python and C++) |
| `BeamFolder::GetNamedVector(t,"E:X[]")` | | `BeamFolder.get_named_vector()` |
| `BeamFolderScanner::NextDataRow` | | `BeamFolderScanner` iterator |
