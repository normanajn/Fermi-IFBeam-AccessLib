import json

import pytest

from conftest import FakeSession, fixture_text
from fermi_ifbeam import cli


@pytest.fixture
def patched(monkeypatch, tmp_path):
    fake = FakeSession()
    files = {"memdb/get/Collector/status/ping/*": "memdb_ping.json",
             "memdb/get/Collector/status/invoker/*": "memdb_invoker.json",
             "memdb/get/Collector/event/*": "memdb_event.json"}
    fake.add(lambda b, p, q: p in files, 200, lambda b, p, q: fixture_text(files[p]))
    fake.add(lambda b, p, q: q.get("b") == "NOPE", 400, "Bundle not found")
    fake.add(lambda b, p, q: q.get("b"), 200, fixture_text("bundle_interval.csv"))
    fake.add(lambda b, p, q: q.get("v") == "E:NOPE", 200, fixture_text("empty_interval.csv"))
    fake.add(lambda b, p, q: q.get("f") == "xml", 200, fixture_text("var_single.xml"))
    fake.add(lambda b, p, q: q.get("v"), 200, fixture_text("var_interval.csv"))
    fake.add(lambda b, p, q: q.get("e"), 200, fixture_text("event_snapshot.csv"))
    import requests
    monkeypatch.setattr(requests, "Session", lambda: fake)
    cfg = tmp_path / "c.yaml"
    cfg.write_text("{}\n")
    monkeypatch.setenv("IFBEAM_CONFIG", str(cfg))
    for k in ("IFBEAM_URLS", "IFBEAM_TZ", "IFBEAM_CACHE"):
        monkeypatch.delenv(k, raising=False)
    return fake


def test_var_latest_json(patched, capsys):
    rc = cli.run(["var", "E:TOR101", "-e", "e,a9", "-f", "json", "--no-env-file", "--no-native"])
    out = json.loads(capsys.readouterr().out)
    assert rc == 0 and out[0]["name"] == "E:TOR101" and out[0]["time"].endswith("+00:00")


def test_var_interval_csv_tz(patched, capsys):
    rc = cli.run(["var", "E:TOR101", "-e", "e,a9", "--t0", "1796934686", "--t1", "1796934696",
                  "-f", "csv", "--tz", "America/Chicago", "--no-env-file"])
    lines = capsys.readouterr().out.splitlines()
    assert rc == 0 and lines[0].startswith("event,name,time") and "-06:00" in lines[1]


def test_var_stats_and_nodata(patched, capsys):
    rc = cli.run(["var", "E:TOR101", "-e", "e,a9", "--last", "10s", "--stats", "--threshold", "1",
                  "-f", "json", "--no-env-file"])
    s = json.loads(capsys.readouterr().out)[0]
    assert rc == 0 and s["fraction_above"] == 1.0 and s["count"] > 0
    rc = cli.run(["var", "E:NOPE", "-e", "e,a9", "--last", "1m", "--no-env-file"])
    assert rc == cli.EXIT_NODATA


def test_standalone_bundle_and_errors(patched, capsys):
    rc = cli.run(["NuMI_Muon", "--t0", "1796934686", "--t1", "1796934689", "--device", "E:MM*",
                  "-f", "jsonl", "--no-env-file"], only="bundle")
    lines = capsys.readouterr().out.splitlines()
    assert rc == 0 and all(json.loads(l)["name"].startswith("E:MM") for l in lines)
    assert cli.run(["NOPE", "--no-env-file"], only="bundle") == cli.EXIT_SERVER
    assert cli.run(["var", "E:TOR101", "-e", "e,a9", "-t", "garbage", "--no-env-file"]) == cli.EXIT_USAGE


def test_event_list_and_table(patched, capsys):
    rc = cli.run(["event", "e,a9", "--list", "--device", "E:TOR*", "-f", "csv", "--no-env-file"])
    out = capsys.readouterr().out.splitlines()
    assert rc == 0 and out[0] == "name,units,length" and all(l.startswith("E:TOR") for l in out[1:])
    rc = cli.run(["event", "e,a9", "-f", "table", "--max-rows", "5", "--no-env-file"])
    out = capsys.readouterr().out.splitlines()
    assert rc == 0 and out[0].startswith("TIME") and len(out) == 6


def test_status_summary(patched, capsys):
    rc = cli.run(["status", "--stale-after", "1e12", "-f", "json", "--no-env-file"])
    d = json.loads(capsys.readouterr().out)
    assert rc == 0 and d["ok"] is True and d["heartbeats"] > 10


def test_diag_offline(patched, capsys):
    rc = cli.run(["--offline", "--parse-time", "2026-12-10T14:31:26", "--no-env-file"], only="diag")
    d = json.loads(capsys.readouterr().out)
    assert rc == 0 and d["parse_time"]["2026-12-10T14:31:26"]["epoch"] == 1796934686.0
    assert d["settings"]["urls"]["source"] == "default"


def test_parsers_build_for_every_entry_point():
    for only in (None, "var", "bundle", "event", "status", "catalog", "diag"):
        assert cli.build_parser(only).format_help()


def test_relative_time_values_accepted(patched, capsys):
    assert cli._join_time_values(["-t", "-1h", "--t0", "-2h", "--threshold", "-1"]) == \
        ["-t=-1h", "--t0=-2h", "--threshold", "-1"]
    rc = cli.run(["var", "E:TOR101", "-e", "e,a9", "--t0", "-2h", "--t1", "-1h", "-f", "csv",
                  "--no-env-file"])
    assert rc == 0
