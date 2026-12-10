---
name: ifbeam-status
description: Check the health of the Fermilab IFBeam data collection - collector heartbeats and processes, per-event arrival age, realtime/historical database replication, 24 h data loss, ACNET data-logger cross-check and out-of-time data - with ifbeam status. Use when the user asks whether IFBeam/beam data collection is working, why beam data is missing, whether there is beam right now, or for a data-quality check.
---

# IFBeam collection health

```
ifbeam status                 # summary; exit 1 when unhealthy
ifbeam status --heartbeats    # per collector@host age (stale after --stale-after, 120 s)
ifbeam status --processes     # invoker state per collector@host (should be Running)
ifbeam status --events        # newest arrival per event and its age
ifbeam status --replication   # realtime vs historical DB latest timestamps and errors
ifbeam status --quality       # data_loss (24 h), logger cross-check, out-of-time devices
ifbeam event e,a9 --last-time # newest *stored* NuMI event
```

## Interpreting
- `event_age[e,a9]` / `[e,1d]` of a few seconds: NuMI / BNB beam is being delivered and
  collected. Minutes to hours: no beam (check the accelerator status) or a collector problem;
  `--heartbeats` and `--processes` distinguish the two.
- Events like `e,30`, `e,35` with ages of a day are normal when those beam lines are off.
- `--replication` rows with `error: canceling statement due to statement timeout` mean the
  historical database did not answer the status query; realtime data still flows.
- `logger_crosscheck`: `ifbeam_db_count` should equal `data_logger_count` (A9 counter, 24 h).
- `out_of_time` entries are samples stored with clocks outside the expected window,
  per event/device - a symptom of timing problems for that device.

All status routes are read only. Collector restarts and alert resets exist in the web app but
are deliberately not implemented: tell the user to use the IFBeam web application
(https://dbweb-a.fnal.gov:8443/ifbeam/app/system_status) for those.
