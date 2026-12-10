"""Spill matching: synthetic timing (offline), dts1 round trip (needs
darpa_spillserver), and the real test-data dumps (when present)."""
import csv
import json
import os
from pathlib import Path

import pytest

from conftest import live
from fermi_ifbeam import spills
from fermi_ifbeam.spills import (MatchRule, SpillError, SpillEvent, fit_offset, load_spill_config,
                                 match_times, read_spill_dump, write_records)

ROOT = Path(__file__).resolve().parents[1]
TESTDATA = ROOT / "test-data"
CYCLE = 1 / 15.0
COLUMNS = ["nova_time", "utc", "utc_string", "unix_sec", "unix_nsec", "gps", "gps_seconds", "gps_nsec",
           "gps_psec", "gps_week", "gps_tow", "gps_tow_exact", "spill_type", "spill_type_name", "signal",
           "signal_name", "event_number", "delta", "pps_offset", "source", "route"]
T0 = 1796893200.0


def ev(t, n, name="BNB_TCLK", source="tdu-near-master-ppc-01"):
    return SpillEvent(nova_time=int(t * 64e6), time=t, spill_type=2, spill_type_name=name,
                      source=source, event_number=n)


def bnb_trains(n_trains=50, start=T0, missing=()):
    """4-pulse trains every 17 cycles; ``missing`` = pulse indices dropped."""
    out, k = [], 0
    for i in range(n_trains):
        base = start + i * 17 * CYCLE
        for j in range(4):
            if k not in missing:
                out.append(base + j * CYCLE)
            k += 1
    return out


def ifb_clocks(times, offset_ms, jitter=None):
    return [int(round(t * 1000 + offset_ms + (jitter(i) if jitter else 0))) for i, t in enumerate(times)]


# --------------------------------------------------------------- synthetic
def test_nearest_neighbour_would_fail_but_offset_match_does_not():
    tdu = bnb_trains()
    ref = ifb_clocks(tdu, -35.41)
    events = [ev(t, i) for i, t in enumerate(tdu)]
    wrong, _ = match_times(events, ref, 0.0, 40.0)     # no offset, wide window
    assert sum(abs(m.residual_ms - 31.26) < 1 for m in wrong if m.residual_ms is not None) > len(tdu) / 2
    good, unpaired = match_times(events, ref, -35.41, 5.0)
    assert all(m.status == "matched" and abs(m.residual_ms) <= 0.6 for m in good)
    assert [m.ifbeam_clock_ms for m in good] == sorted(ref) and unpaired == []


def test_fit_offset_trains_and_missing_first_pulse():
    tdu = bnb_trains(200, missing=set(range(0, 800, 28)))   # TDU loses some first pulses
    ref = ifb_clocks(bnb_trains(200), -35.41)
    f = fit_offset(tdu, [r / 1000 for r in ref])
    assert f["fitted_ms"] == pytest.approx(-35.41, abs=0.6) and f["mode_fraction"] > 0.8
    numi = [T0 + 1.0667 * i for i in range(300)]
    f2 = fit_offset(numi, [r / 1000 for r in ifb_clocks(numi, 0.0)])
    assert abs(f2["fitted_ms"]) <= 0.5 and f2["mode_fraction"] == 1.0
    assert fit_offset([], [1.0])["fitted_ms"] is None


def test_capture_gaps_conflicts_and_unmatched():
    tdu = bnb_trains(20)
    ref = ifb_clocks(tdu, -35.41)
    kept = [t for i, t in enumerate(tdu) if i % 10]          # TDU misses every 10th pulse
    events = [ev(t, i) for i, t in enumerate(kept)]
    events.append(ev(T0 + 5000, 999))                          # nothing in IFBeam
    ms, unpaired = match_times(events, ref, -35.41, 5.0)
    st = {m.status for m in ms}
    # 8 pulses missing; the first lies before the TDU span, so 7 count as unpaired
    assert ms[-1].status == "unmatched" and len(unpaired) == 7 and st == {"matched", "unmatched"}
    dup = [ev(tdu[0], 1), ev(tdu[0] + 0.0012, 2)]              # two TDU records, one IFBeam event
    ms, _ = match_times(dup, ref, -35.41, 5.0)
    assert sorted(m.status for m in ms) == ["conflict", "matched"]
    assert next(m for m in ms if m.status == "matched").spill.event_number == 1


def test_config_and_records(tmp_path):
    cfg = tmp_path / "s.yaml"
    cfg.write_text("spillmatch:\n  drift_warn_ms: 2\n  rules:\n    NUMI: {event: 'e,a9', offset_ms: 0.5, "
                   "tolerance_ms: 3, reference_device: 'E:TOR101', default_devices: ['E:TOR101']}\n")
    c = load_spill_config(str(cfg))
    assert list(c.rules) == ["NUMI"] and c.rules["NUMI"].offset_ms == 0.5 and c.drift_warn_ms == 2
    assert set(load_spill_config(environ={}).rules) >= {"NUMI", "BNB_TCLK", "ACCEL_ONE_HZ_TCLK"}
    with pytest.raises(SpillError):
        load_spill_config(str(tmp_path / "missing.yaml"))
    ms, _ = match_times([ev(T0, 1, "NUMI")], [int(T0 * 1000)], 0.0, 2.0, c.rules["NUMI"])
    ms[0].values["E:HP121[]"] = [1.0, 2.0]
    out = tmp_path / "m.csv"
    write_records([m.to_dict("America/Chicago") for m in ms], str(out))
    row = next(csv.DictReader(out.open()))
    assert row["status"] == "matched" and row["ifbeam_event"] == "e,a9" and json.loads(row["E:HP121[]"]) == [1.0, 2.0]
    assert row["tdu_time"].endswith("-06:00")


# ---------------------------------------------------------- dump files
def write_dump(path: Path, events, fmt="csv", marker=None):
    rows = []
    for e in events:
        sec = int(e.time)
        rows.append({c: "" for c in COLUMNS} | {
            "nova_time": e.nova_time, "unix_sec": sec, "unix_nsec": int(round((e.time - sec) * 1e9)),
            "spill_type": e.spill_type, "spill_type_name": e.spill_type_name, "event_number": e.event_number,
            "source": e.source, "route": "spill_history"})
    if fmt == "json":
        meta = {"columns": COLUMNS}
        if marker:
            meta["shift"] = marker
        path.write_text(json.dumps({"meta": meta, "events": rows}))
    else:
        with path.open("w", newline="") as fh:
            fh.write("# darpa-spill-dump test\n")
            if marker:
                fh.write(f"# darpa-spill-shift: dts1 shifted, params={marker['params']}, "
                         f"fingerprint={marker['fingerprint']}\n")
            w = csv.DictWriter(fh, fieldnames=COLUMNS)
            w.writeheader()
            w.writerows(rows)


@pytest.mark.parametrize("fmt", ["csv", "json"])
def test_read_unshifted_and_refuse_shifted(tmp_path, fmt):
    evs = [ev(T0 + i, i, "NUMI") for i in range(5)]
    p = tmp_path / f"d.{fmt}"
    write_dump(p, evs, fmt)
    d = read_spill_dump(str(p))
    assert d.shift_state == "unshifted" and len(d.events) == 5 and d.events[0].time == pytest.approx(T0)
    marker = {"spec": "dts1", "state": "shifted", "params": "dts1:gauss:sigma=3200:cut=9600",
              "fingerprint": "0123456789abcdef"}
    q = tmp_path / f"s.{fmt}"
    write_dump(q, evs, fmt, marker)
    with pytest.raises(SpillError, match="shifted"):
        read_spill_dump(str(q), environ={})
    d = read_spill_dump(str(q), allow_shifted=True, environ={})
    assert d.shift_state == "shifted" and d.max_blur_ms == pytest.approx(0.15) and d.events[0].blurred
    with pytest.raises(SpillError, match="not a darpa-spill-dump"):
        (tmp_path / "x.csv").write_text("a,b\n1,2\n")
        read_spill_dump(str(tmp_path / "x.csv"))


def test_dts1_round_trip_with_generated_token(tmp_path):
    shift = pytest.importorskip("darpa_spillserver.shift")
    tok = shift.Token.generate("gauss", sigma=3200, cut=9600)
    evs = [ev(T0 + 0.25 * i, 1000 + i, "NUMI") for i in range(200)]
    raw = tmp_path / "raw.csv"
    write_dump(raw, evs)
    shifted = tmp_path / "raw.shifted.csv"
    shift.shift_file(str(raw), str(shifted), tok, +1)
    tf = tmp_path / "t.token"
    tf.write_text(str(tok) + "\n")
    tf.chmod(0o600)
    d = read_spill_dump(str(shifted), token_file=str(tf), environ={})
    assert d.shift_state == "restored"
    assert [e.nova_time for e in d.events] == [e.nova_time for e in evs]
    # times must equal the SpillServer's own inverse (it recomputes UNIX from nova_time)
    inv = tmp_path / "raw.restored.csv"
    shift.shift_file(str(shifted), str(inv), tok, -1)
    ref = read_spill_dump(str(inv))
    assert max(abs(a.time - b.time) for a, b in zip(d.events, ref.events)) < 1e-6
    d2 = read_spill_dump(str(shifted), environ={"DARPA_SPILL_SHIFT_TOKEN": str(tok)})
    assert d2.shift_state == "restored"
    other = tmp_path / "o.token"
    other.write_text(str(shift.Token.generate("gauss", sigma=3200, cut=9600)) + "\n")
    with pytest.raises(SpillError, match="fingerprint"):
        read_spill_dump(str(shifted), token_file=str(other), environ={})


def test_matcher_end_to_end_with_fake_client(tmp_path):
    from fermi_ifbeam.models import Measurement
    tdu = bnb_trains(30)
    ref = ifb_clocks(tdu, -35.41)

    class FakeClient:
        def get_variable_series(self, var, event, t0, t1, **kw):
            return [Measurement(var, c, (float(i),), "E12", event) for i, c in enumerate(ref)
                    if t0 * 1000 <= c <= t1 * 1000]

    p = tmp_path / "b.json"
    write_dump(p, [ev(t, i) for i, t in enumerate(tdu)] + [ev(T0 + 0.5, 7, "BNB", "tdu-near-master-ppc-02")], "json")
    sm = spills.SpillMatcher(FakeClient(), load_spill_config(environ={}))
    res = sm.match(read_spill_dump(str(p)), devices=["E:TOR875"], default_devices=True)
    s = res.summary["BNB_TCLK"]
    assert s["matched"] == len(tdu) and s["fitted_ms"] == pytest.approx(-35.41, abs=0.6)
    assert "BNB" not in res.summary                                   # no rule for the 1 Hz type
    m = next(x for x in res.matches if x.status == "matched")
    assert m.values["E:TOR860"] == m.values["E:TOR875"] == float(ref.index(m.ifbeam_clock_ms))
    shifted = sm.match(read_spill_dump(str(p)), offsets={"BNB_TCLK": -40.0}, tolerances={"BNB_TCLK": 2.0})
    assert shifted.summary["BNB_TCLK"]["matched"] == 0


# ------------------------------------------------- real dumps (test-data/)
needs_data = pytest.mark.skipif(not (TESTDATA / "nd-all-2026-12-10T01-0600.json").exists(),
                                reason="test-data/ dumps not present")
needs_token = pytest.mark.skipif(not (TESTDATA / "dts1-2026-12.token").exists(),
                                 reason="test-data token not present")


@needs_data
@needs_token
def test_real_shifted_dump_restores_exactly():
    pytest.importorskip("darpa_spillserver.shift")
    raw = read_spill_dump(str(TESTDATA / "nd-all-2026-12-10T01-0600.json"))
    for name in ("nd-all-2026-12-10T01-0600.shifted.json", "nd-all-2026-12-10T01-0600.shifted.csv"):
        d = read_spill_dump(str(TESTDATA / name), token_file=str(TESTDATA / "dts1-2026-12.token"))
        key = lambda e: (e.source, e.event_number, e.spill_type)
        truth = {key(e): e.nova_time for e in raw.events}
        assert d.shift_state == "restored" and all(truth[key(e)] == e.nova_time for e in d.events)


@live
@needs_data
@pytest.mark.parametrize("name,types", [
    ("nd-all-2026-12-10T01-0600.json", {"NUMI", "BNB_TCLK", "ACCEL_ONE_HZ_TCLK"}),
    ("nd-numi-2026-12-10T01-0600.csv", {"NUMI"}),
    ("nd-booster-2026-12-10T03-0600.json", {"BNB_TCLK"}),
])
def test_real_dumps_match_completely(name, types):
    res = spills.SpillMatcher().match(read_spill_dump(str(TESTDATA / name)))
    assert set(res.summary) == types and not res.warnings
    for t, s in res.summary.items():
        assert s["match_fraction"] == 1.0 and s["conflict"] == 0, (t, s)
        assert abs(s["fitted_ms"] - s["configured_ms"]) < 0.1
        assert s["residual_sd_ms"] < 0.6
