import pytest
import requests

from conftest import fixture_text
from fermi_ifbeam.errors import BadRequest, ConnectionFailed, NotFound, ServerError


def data_route(path_prefix="data/data"):
    return lambda base, path, params: path.startswith(path_prefix)


def test_get_variable_uses_xml_and_epoch(client, fake):
    fake.add(data_route(), 200, fixture_text("var_single.xml"))
    m = client.get_variable("E:TOR101", "e,a9", "2026-12-10T14:31:26")
    url, params = fake.calls[-1]
    assert params["f"] == "xml" and params["t"] == "1796934686.000"
    assert m.name == "E:TOR101" and m.units == "E12"


def test_get_variable_latest_has_no_t(client, fake):
    fake.add(data_route(), 200, fixture_text("var_single.xml"))
    client.get_variable("E:TOR101", "e,a9")
    assert "t" not in fake.calls[-1][1]


def test_vector_element_requests_brackets(client, fake):
    fake.add(data_route(), 200, fixture_text("vec_interval.xml"))
    m = client.get_variable("E:HIBTGT[3]", "e,a9", 1796934686)
    assert fake.calls[-1][1]["v"] == "E:HIBTGT[]"
    assert m.name == "E:HIBTGT[3]" and len(m.values) == 1


def test_series_chunking_and_dedupe(client, fake):
    body = fixture_text("var_interval.csv")
    fake.add(data_route(), 200, body)       # every chunk returns the same rows
    rows = client.get_variable_series("E:TOR101", "e,a9", 1796934686, 1796934686 + 10,
                                      chunk_seconds=3)
    assert len(fake.calls) == 4
    assert len(rows) == len({r.clock_ms for r in rows}) == body.count("\n") - 1
    assert all(c[1]["f"] == "csv" for c in fake.calls)


def test_binned_series_uses_json(client, fake):
    fake.add(data_route(), 200, fixture_text("var_interval_binned.json"))
    rows = client.get_variable_series("E:TOR101", "e,a9", "-1h", bin_seconds=600)
    assert fake.calls[-1][1]["bin"] == "600" and fake.calls[-1][1]["f"] == "json"
    assert len(rows) == 6


def test_bundle_snapshot_default_lag(client, fake):
    import time
    fake.add(data_route(), 200, fixture_text("bundle_snapshot.csv"))
    rows = client.get_bundle("NuMI_Muon")
    t = float(fake.calls[-1][1]["t"])
    assert abs((time.time() - t) - 120) < 5 and rows


def test_bundle_series_device_filter(client, fake):
    fake.add(data_route(), 200, fixture_text("bundle_interval.csv"))
    rows = client.get_bundle_series("NuMI_Muon", 1796934686, 1796934689, devices=["E:MM*", "E:TRTGTD"])
    names = {r.name for r in rows}
    assert names and all(n.startswith("E:MM") or n == "E:TRTGTD" for n in names)
    rows = client.get_bundle_series("NuMI_Muon", 1796934686, 1796934689, devices=["E:HP*[]"])
    assert {r.name for r in rows} == {"E:HP121[]", "E:HPTGT[]"}


def test_event_snapshot_and_devices(client, fake):
    fake.add(lambda b, p, q: p == "data/last_event_time", 200, fixture_text("last_event_time.json"))
    fake.add(data_route(), 200, fixture_text("event_snapshot.csv"))
    devs = client.list_event_devices("e,a9", "E:TOR1*")
    assert devs and all(d["name"].startswith("E:TOR1") for d in devs)
    assert all(r.event == "e,a9" for r in client.get_event_snapshot("e,a9"))


def test_failover_on_connection_error(client, fake):
    fake.add(lambda b, p, q: b == "https://a.test", requests.ConnectionError("down"), "")
    fake.add(data_route(), 200, fixture_text("var_single.xml"))
    assert client.get_variable("E:TOR101", "e,a9") is not None
    hosts = [c[0].split("/ifbeam")[0] for c in fake.calls]
    assert hosts == ["https://a.test", "https://a.test", "https://b.test"]   # retries=1
    fake.calls.clear()
    client.get_variable("E:TOR101", "e,a9")
    assert fake.calls[0][0].startswith("https://b.test")    # remembers the good host


def test_502_fails_over_immediately_and_is_remembered(client, fake):
    fake.add(lambda b, p, q: b == "https://s1.test", 502, "<html>502 Bad Gateway</html>")
    fake.add(lambda b, p, q: p.startswith("memdb"), 200, fixture_text("memdb_ping.json"))
    beats = client.collector_heartbeats()
    assert beats and [c[0].split("/ifbeam")[0] for c in fake.calls] == ["https://s1.test", "https://s2.test"]
    fake.calls.clear()
    client.collector_heartbeats()
    assert len(fake.calls) == 1 and fake.calls[0][0].startswith("https://s2.test")


def test_status_routes_use_status_urls(client, fake):
    fake.add(lambda b, p, q: True, 200, fixture_text("spill_time.json"))
    client.spill_time(1796934686)
    assert fake.calls[0][0].startswith("https://s1.test/ifbeam/bmon/numimon/get_spill_time")


def test_retry_on_503_then_fail(client, fake):
    fake.add(lambda b, p, q: True, 503, "busy")
    with pytest.raises(ConnectionFailed):
        client.get_variable("E:TOR101", "e,a9")
    assert len(fake.calls) == 4    # 2 hosts x (1 + 1 retry)


def test_error_mapping(client, fake):
    fake.add(lambda b, p, q: q.get("b") == "NOPE", 400, "Bundle not found")
    fake.add(lambda b, p, q: "e" not in q and "v" in q, 400, "Event must be specified")
    fake.add(lambda b, p, q: True, 500, "<!doctype html><title>500 Internal Server Error</title>")
    with pytest.raises(NotFound):
        client.get_bundle("NOPE", 1)
    with pytest.raises(BadRequest) as e:
        client.raw_get("data/data", {"v": "E:TOR101"})
    assert not isinstance(e.value, NotFound)
    with pytest.raises(ServerError) as e:
        client.get_variable("E:TOR101", "e,a9")
    assert "server error page" in str(e.value)
    assert len([c for c in fake.calls if "v" in c[1] and "e" in c[1]]) == 1    # 500 is not retried


def test_status_helpers(client, fake):
    files = {"memdb/get/Collector/status/ping/*": "memdb_ping.json",
             "memdb/get/Collector/status/file/*": "memdb_file.json",
             "memdb/get/Collector/status/invoker/*": "memdb_invoker.json",
             "memdb/get/Collector/event/*": "memdb_event.json"}
    fake.add(lambda b, p, q: p in files, 200, lambda b, p, q: fixture_text(files[p]))
    assert client.collector_files() and client.collector_processes()
    ev = client.collector_events()
    assert "e,a9" in ev and ev["e,a9"]["clock_ms"] > 1.7e12
    h = client.health(stale_after=1e12)
    assert h["heartbeats"] > 10 and h["stale_heartbeats"] == [] and "e,a9" in h["event_age_seconds"]


def test_quality_helpers(client, fake):
    fake.add(lambda b, p, q: p == "data/out_of_time_data", 200, fixture_text("out_of_time_data.json"))
    fake.add(lambda b, p, q: p == "data/counts_db_data_logger", 200, fixture_text("counts_db_data_logger.json"))
    fake.add(lambda b, p, q: p == "data/last_event_time", 200, fixture_text("last_event_time.json"))
    oot = client.out_of_time_data(3600, "e,1d")
    assert "__origin__" not in oot and fake.calls[0][1] == {"window": "3600", "event": "e,1d"}
    assert client.logger_crosscheck()["event"] == "e,a9"
    assert client.last_event_time("e,a9").clock_ms > 0


def test_cache_roundtrip(fake, settings, tmp_path):
    from fermi_ifbeam.client import IFBeamClient
    settings.cache_enabled = True
    settings.cache_url = f"sqlite:///{tmp_path}/c.sqlite"
    c = IFBeamClient(settings, session=fake)
    fake.add(data_route(), 200, fixture_text("var_interval.csv"))
    a = c.get_variable_series("E:TOR101", "e,a9", 1796934686, 1796934696)
    b = c.get_variable_series("E:TOR101", "e,a9", 1796934686, 1796934696)
    assert a == b and len(fake.calls) == 1
    st = c.cache.stats()
    assert st["entries"] == 1 and st["session_hits"] == 1
    import time
    c.get_variable_series("E:TOR101", "e,a9", time.time() - 60, time.time())   # too recent
    assert c.cache.stats()["entries"] == 1
    assert c.cache.clear() == 1


def test_event_snapshot_dedupes(client, fake):
    body = fixture_text("event_snapshot.csv")
    lines = body.splitlines()
    fake.add(data_route(), 200, "\n".join(lines + lines[1:3]) + "\n")
    rows = client.get_event_snapshot("e,a9")
    assert len(rows) == len({(r.name, r.clock_ms) for r in rows})


def test_last_event_keeps_milliseconds():
    from fermi_ifbeam.parsers import parse_last_event
    le = parse_last_event('{"event":"e,a9","clock":1796940696000,"time":"2026-12-10 16:11:36.174000-06:00"}')
    assert le.clock_ms == 1796940696174


def test_event_snapshot_anchored_to_last_event(client, fake):
    fake.add(lambda b, p, q: p == "data/last_event_time", 200, fixture_text("last_event_time.json"))
    fake.add(data_route(), 200, fixture_text("event_snapshot.csv"))
    client.get_event_snapshot("e,a9")
    snap = [c for c in fake.calls if "e" in c[1] and "t" in c[1]][-1]
    assert float(snap[1]["t"]) == pytest.approx(1796938418.478 - 120, abs=1e-3)


def test_bundle_default_snapshot_backs_off(client, fake):
    import time
    state = {"n": 0}

    def body(b, p, q):
        state["n"] += 1
        return fixture_text("empty_interval.csv").replace(
            "Event,Variable,Clock,Units,Value(s)", "Name,Time,Clock,Units,Value(s)") \
            if state["n"] < 3 else fixture_text("bundle_snapshot.csv")
    fake.add(data_route(), 200, body)
    rows = client.get_bundle("NuMI_Muon")
    ages = [time.time() - float(c[1]["t"]) for c in fake.calls]
    assert rows and len(fake.calls) == 3
    assert ages[0] == pytest.approx(120, abs=5) and ages[1] == pytest.approx(600, abs=5)
    fake.calls.clear()
    state["n"] = 0
    assert client.get_bundle("NuMI_Muon", 1796934686) == []      # explicit t: no back-off
    assert len(fake.calls) == 1
