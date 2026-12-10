from conftest import fixture_text
from fermi_ifbeam import html_parsers as hp


def test_bundle_table():
    rows = hp.parse_bundle_table(fixture_text("gui_bundles.html"))
    assert len(rows) >= 80
    m = {b.name: b for b in rows}
    mu = m["NuMI_Muon"]
    assert (mu.event, mu.device_count, mu.group, mu.collectable) == ("e,a9", 20, "NuMI", False)
    w = m["collect.Weather"]
    assert w.collectable is True and w.storage == "short" and w.udp is True
    assert "dbweb1.fnal.gov" in w.hosts


def test_bundle_definition():
    d = hp.parse_bundle_definition(fixture_text("gui_edit_bundle_NuMI_Muon.html"))
    assert d.name == "NuMI_Muon" and d.event == "e,a9" and len(d.devices) == 20
    assert "E:HP121[]" in d.devices and d.collectable is False and d.hosts == []
    w = hp.parse_bundle_definition(fixture_text("gui_edit_bundle_collect_Weather.html"))
    assert w.devices == ["M:BLOW", "M:HUMID", "M:OUTTMP", "M:WATSUN"]
    assert w.collectable is True and w.storage == "short" and len(w.hosts) == 4


def test_history_events_user():
    h = hp.parse_bundle_history(fixture_text("gui_bundle_history_NuMI_Muon.html"))
    assert h and h[0].event == "e,a9" and h[0].group == "NuMI"
    ev = hp.parse_event_list(fixture_text("browser.html"))
    assert "e,a9" in ev and "e,1d" in ev and "None" not in ev and "" not in ev
    assert hp.logged_in_user(fixture_text("browser.html")) == "testuser"


def test_login_detection():
    assert hp.is_login_page('<form><input name="pf.username"></form>')
    assert not hp.is_login_page(fixture_text("gui_bundles.html"))
