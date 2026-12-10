# Command-line tools

`ifbeam <command>` and the standalone equivalents take the same options.
Each has a man page (`man -M man ifbeam-var`).

| Command | Standalone | Purpose |
|---|---|---|
| `ifbeam var` | `ifbeam-var` | device values: latest, at a time, interval, binned, statistics |
| `ifbeam bundle` | `ifbeam-bundle` | bundle snapshot or interval |
| `ifbeam event` | `ifbeam-event` | event snapshot, device list, newest event time |
| `ifbeam status` | `ifbeam-status` | collector health, heartbeats, replication, data quality |
| `ifbeam catalog` | `ifbeam-catalog` | bundle catalogue, bundle history, event list (SSO) |
| `ifbeam spills` | `ifbeam-spills` | match DARPA-SpillServer spill dumps to IFBeam, look up data per spill ([SPILLS.md](SPILLS.md)) |
| `ifbeam cache` | — | cache statistics / clear |
| `ifbeam diag` | `ifbeam-diag` | resolved settings with sources, host reachability, SSO check, time parsing |
| — | `ifbeam-mcp` | MCP server ([MCP.md](MCP.md)) |
| — | `ifbeam-cpp` | C++ client tool ([CPP.md](CPP.md)) |

## Common options

| Option | Environment | Default |
|---|---|---|
| `--url URL` (repeatable) | `IFBEAM_URLS` (comma list) | ifb-data:8104, dbdata3vm:9443, dbweb-a:8443 |
| `--timeout S` | `IFBEAM_TIMEOUT` | 120 |
| `--retries N` | `IFBEAM_RETRIES` | 2 |
| `--config FILE` | `IFBEAM_CONFIG` | `./config/ifbeam.yaml`, `~/.config/fermi_ifbeam/ifbeam.yaml` |
| `--env-file FILE`, `--no-env-file` | | `./.env`, `~/.fermi_ifbeam.env` |
| `--cache`, `--no-cache`, `--cache-url URL` | `IFBEAM_CACHE`, `IFBEAM_CACHE_URL` | off, `sqlite:///~/.cache/fermi_ifbeam/cache.sqlite` |
| `--no-native` | `IFBEAM_USE_NATIVE=0` | use C++ parser if built |
| `-f table\|csv\|json\|jsonl` | | table on a terminal, csv otherwise |
| `-o FILE` | | stdout |
| `--tz ZONE` | `IFBEAM_TZ` | UTC (`local`, `America/Chicago`, ...) |
| `--naive-tz ZONE` | `IFBEAM_NAIVE_TZ` | America/Chicago |
| `--max-rows N` | | all rows (thinning keeps first and last) |
| `--elements N` | | 8 array elements in tables |
| `-d` | | debug logging of requests |

Precedence: command line > environment > `.env` > config file > defaults.

## Time selection

`-t TIME` (nearest sample), `--t0 TIME [--t1 TIME]` (interval, `--t1`
defaults to now), `--last DURATION` (interval ending now or at `--t1`).

TIME is epoch seconds (or ms), ISO-8601 (`2026-12-09T08:00`, `...Z`,
`...-06:00`), relative (`-30s`, `-5m`, `-2h`, `-1d`, `-1w`, `-1h30m`,
`now-10m`), `now`, `today`, `yesterday`. ISO times without an offset are
America/Chicago, as on the IFBeam web pages.

## Examples

```sh
ifbeam var E:TOR101 -e e,a9
ifbeam var E:TOR101 E:TORTGT -e e,a9 --last 2h -f csv -o tor.csv
ifbeam var E:HIBTGT[] -e e,a9 -t -1h -f json            # whole array
ifbeam var 'E:HIBTGT[2]' -e e,a9 --last 10m             # one element (quote [] in zsh)
ifbeam var E:TOR101 -e e,a9 --t0 yesterday --t1 today --bin 600 --tz America/Chicago
ifbeam var E:TOR860 -e e,1d --last 1d --stats --threshold 0.5
ifbeam bundle NuMI_Muon -t "2026-12-09 12:00"
ifbeam bundle NuMI_Physics_A9 --last 5m --device 'E:HP*' --device E:TRTGTD -f jsonl
ifbeam event e,a9 --list --device 'E:MM*'
ifbeam event p,5000 -f table
ifbeam event e,1d --last-time
ifbeam status ; ifbeam status --heartbeats ; ifbeam status --quality
ifbeam catalog bundles --group BNB
ifbeam catalog show NuMI_Physics_A9 -f json
ifbeam diag --parse-time "2026-03-08 02:30" --offline
```

## Exit status

| Code | Meaning |
|---|---|
| 0 | success |
| 1 | no data returned, or `status` found a problem |
| 2 | usage error (bad option, unparseable time) |
| 3 | SSO login failed or SSO library missing |
| 4 | server error or no server reachable |

## Output formats

* `csv`: `event,name,time,clock_ms,units,values...` (one column per array element)
* `json`: list of `{event,name,time,clock_ms,units,value,values}` (`values` only for arrays)
* `jsonl`: one such object per line
* `table`: aligned columns; arrays abbreviated to `--elements`
