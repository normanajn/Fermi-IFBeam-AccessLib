"""Tests against the real server. Run: IFBEAM_LIVE=1 pytest -m live
SSO catalogue tests additionally need IFBEAM_SSO=1 and a valid cookie jar."""
import time

import pytest

from conftest import live, sso

pytestmark = pytest.mark.live


@pytest.fixture(scope="module")
def c():
    from fermi_ifbeam import IFBeamClient
    return IFBeamClient()


@live
def test_latest_tor101(c):
    m = c.get_variable("E:TOR101", "e,a9")
    assert m is not None and m.units == "E12"


@live
def test_series_and_bin(c):
    rows = c.get_variable_series("E:TOR101", "e,a9", "-70m", "-60m")
    assert len(rows) > 100 and len({r.clock_ms for r in rows}) == len(rows)
    b = c.get_variable_series("E:TOR101", "e,a9", "-3h", "-1h", bin_seconds=3600)
    assert 1 <= len(b) <= 3


@live
def test_chunk_boundaries_lossless(c):
    t1 = time.time() - 3600
    one = c.get_variable_series("E:TOR101", "e,a9", t1 - 600, t1, chunk_seconds=0)
    many = c.get_variable_series("E:TOR101", "e,a9", t1 - 600, t1, chunk_seconds=37)
    assert [r.clock_ms for r in one] == [r.clock_ms for r in many]


@live
def test_vector_element(c):
    t = time.time() - 3600          # one instant, so both calls pick the same spill
    m = c.get_variable("E:HIBTGT[2]", "e,a9", t)
    full = c.get_variable("E:HIBTGT[]", "e,a9", t)
    assert m.clock_ms == full.clock_ms
    assert m.values[0] == full.values[2]


@live
def test_bundle_and_event(c):
    assert len(c.get_bundle("NuMI_Muon")) > 5
    assert len(c.get_bundle_series("NuMI_Muon", "-10m", "-9m")) > 100
    assert any(d["name"] == "E:TOR101" for d in c.list_event_devices("e,a9", "E:TOR*"))


@live
def test_status_routes(c):
    h = c.health()
    assert h["heartbeats"] > 0 and all(a > -30 for a in h["event_age_seconds"].values())
    assert "loss" in c.data_loss()
    assert c.replication_status()


@live
def test_errors(c):
    from fermi_ifbeam.errors import NotFound
    with pytest.raises(NotFound):
        c.get_bundle("NO_SUCH_BUNDLE_XYZ", "-1h")
    assert c.get_variable_series("E:NO_SUCH", "e,a9", "-5m") == []


@live
@sso
def test_catalog():
    from fermi_ifbeam import IFBeamCatalog
    cat = IFBeamCatalog()
    assert cat.whoami()
    b = {x.name: x for x in cat.list_bundles()}
    assert "NuMI_Muon" in b
    d = cat.get_bundle_definition("NuMI_Muon")
    assert d.event == "e,a9" and len(d.devices) == b["NuMI_Muon"].device_count
    assert "e,a9" in cat.list_events()
