import asyncio
import json
import sys

import pytest

from conftest import fixture_text
from fermi_ifbeam import parsers
from fermi_ifbeam.mcp_server import IFBeamTools


class FakeClient:
    def __init__(self):
        self.series = parsers.parse_csv(fixture_text("var_interval.csv"))
        self.bundle = parsers.parse_csv(fixture_text("bundle_interval.csv"))

    def get_variable(self, v, e, t=None):
        return parsers.parse_xml(fixture_text("var_single.xml"))[0] if v != "E:NOPE" else None

    def get_variable_series(self, v, e, a, b, bin_seconds=None):
        return list(self.series)

    def get_bundle_series(self, b, t0, t1, devices=None):
        return list(self.bundle)

    def get_event_snapshot(self, e, t=None, devices=None):
        return parsers.parse_csv(fixture_text("event_snapshot.csv"), event=e)

    def list_event_devices(self, e, pattern=None):
        return [{"name": "E:TOR101", "units": "E12", "length": 1}]


@pytest.fixture
def tools(settings):
    settings.mcp_max_rows = 3
    return IFBeamTools(settings, client=FakeClient())


def test_variable_found_and_missing(tools):
    assert tools.get_variable("E:TOR101", "e,a9")["found"] is True
    assert tools.get_variable("E:NOPE", "e,a9")["found"] is False


def test_series_thinning_and_stats(tools):
    r = tools.get_series("E:TOR101", "e,a9", "-1h")
    assert r["total_rows"] > 3 and len(r["rows"]) == 3 and "note" in r
    assert r["stats"]["count"] == r["total_rows"]


def test_output_file(tools, tmp_path):
    out = tmp_path / "s.csv"
    r = tools.get_series("E:TOR101", "e,a9", "-1h", output_file=str(out))
    assert "rows" not in r and out.read_text().count("\n") == r["total_rows"] + 1
    j = tmp_path / "b.jsonl"
    tools.get_bundle_series("NuMI_Muon", "-10m", output_file=str(j))
    assert all(json.loads(l)["name"] for l in j.read_text().splitlines())


def test_bundle_series_guard_and_stats(tools):
    assert "error" in tools.get_bundle_series("NuMI_Muon", "-1d")
    r = tools.get_bundle_series("NuMI_Muon", "-10m", max_rows=1000)
    assert r["per_device"] and "E:TRTGTD" in r["per_device"]


def test_parse_time_tool(tools):
    r = tools.parse_time("2026-12-10T14:31:26")
    assert r["epoch"] == 1796934686.0 and r["utc"].startswith("2026-12-10T20:31:26")


def test_list_events_fallback(tools):
    from fermi_ifbeam.errors import SSOError

    class NoSSO:
        def list_events(self):
            raise SSOError("no jar")
    tools._catalog = NoSSO()
    r = tools.list_events()
    assert r["source"].startswith("static") and any(e["event"] == "e,a9" for e in r["events"])


@pytest.mark.skipif(sys.version_info < (3, 10), reason="mcp needs Python >= 3.10")
def test_server_registers_read_only_tools(tools):
    pytest.importorskip("mcp")
    from fermi_ifbeam.mcp_server import build_server
    server = build_server(tools)
    listed = asyncio.run(server.list_tools())
    names = {t.name for t in listed}
    assert {"ifbeam_get_series", "ifbeam_collector_status", "ifbeam_list_bundles"} <= names
    assert len(names) == 17
    for t in listed:
        ann = t.annotations
        ro = getattr(ann, "read_only_hint", None)
        if ro is None:
            ro = getattr(ann, "readOnlyHint", None)
        assert ro is True, t.name
