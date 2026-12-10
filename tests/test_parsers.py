import math

import pytest

from conftest import fixture_text
from fermi_ifbeam import parsers


def test_var_interval_csv():
    rows = parsers.parse_csv(fixture_text("var_interval.csv"))
    assert rows and all(r.name == "E:TOR101" and r.event == "e,a9" and r.units == "E12" for r in rows)
    assert rows[0].clock_ms > 1.7e12 and len(rows[0].values) == 1
    assert [r.clock_ms for r in rows] == sorted(r.clock_ms for r in rows)


def test_vector_csv_and_xml_agree():
    c = parsers.parse_csv(fixture_text("vec_interval.csv"))
    x = parsers.parse_xml(fixture_text("vec_interval.xml"))
    assert len(c) == len(x) > 0
    for a, b in zip(c, x):
        assert a.clock_ms == b.clock_ms and a.values == b.values and len(a.values) == 7
        assert a.is_vector and a.name == "E:HIBTGT[]"


def test_single_xml_and_json_agree():
    x = parsers.parse_xml(fixture_text("var_single.xml"))
    j = parsers.parse_json(fixture_text("var_single.json"))
    assert len(x) == len(j) == 1
    assert x[0].clock_ms == j[0].clock_ms and x[0].value == pytest.approx(j[0].value)


def test_interval_xml_json_csv_agree():
    c = parsers.parse_csv(fixture_text("var_interval.csv"))
    x = parsers.parse_xml(fixture_text("var_interval.xml"))
    j = parsers.parse_json(fixture_text("var_interval.json"))
    assert {r.clock_ms for r in x} == {r.clock_ms for r in j}
    assert {r.clock_ms for r in c} <= {r.clock_ms for r in x}


def test_vector_json_all_elements():
    j = parsers.parse_json(fixture_text("vec_single.json"))
    assert len(j[0].values) == 7 and j[0].units == "sum"


def test_binned_json_clock_seconds_normalised():
    j = parsers.parse_json(fixture_text("var_interval_binned.json"))
    assert j and all(r.clock_ms > 1.7e12 for r in j)
    assert j[0].clock_ms % 1000 == 100      # fraction recovered from 'time'


def test_bundle_snapshot_and_interval():
    s = parsers.parse_csv(fixture_text("bundle_snapshot.csv"))
    i = parsers.parse_csv(fixture_text("bundle_interval.csv"), event="e,a9")
    assert s and i and all(r.event == "" for r in s) and all(r.event == "e,a9" for r in i)
    assert {r.name for r in s} == {r.name for r in i}


def test_event_snapshot():
    rows = parsers.parse_csv(fixture_text("event_snapshot.csv"), event="e,a9")
    assert len(rows) > 500
    assert any(r.is_vector for r in rows)


def test_empty_and_errors():
    assert parsers.parse_csv(fixture_text("empty_interval.csv")) == []
    assert parsers.parse_csv("") == []
    with pytest.raises(ValueError):
        parsers.parse_csv("<!doctype html><title>500</title>")
    with pytest.raises(ValueError):
        parsers.parse_csv("foo,bar\n1,2\n")


def test_nan_and_hex_values():
    rows = parsers.parse_csv("name,clock,units,value(s)\nX:A,1000,,\nX:B,1000,u,0x1f,1.5\n")
    assert math.isnan(rows[0].value)
    assert rows[1].values == (31.0, 1.5)


def test_last_event():
    le = parsers.parse_last_event(fixture_text("last_event_time.json"))
    assert le.event == "e,a9" and le.clock_ms > 1.7e12


def test_vector_index():
    assert parsers.split_vector_index("E:HIBTGT[2]") == ("E:HIBTGT[]", 2)
    assert parsers.split_vector_index("E:HIBTGT[]") == ("E:HIBTGT[]", None)
    assert parsers.split_vector_index("E:TOR101") == ("E:TOR101", None)
    rows = parsers.parse_csv(fixture_text("vec_interval.csv"))
    sel = parsers.select_element(rows, 2, "E:HIBTGT[2]")
    assert sel[0].values == (rows[0].values[2],) and sel[0].name == "E:HIBTGT[2]"
    out = parsers.select_element(rows, 99, "E:HIBTGT[99]")
    assert math.isnan(out[0].value)


def test_measurement_to_dict():
    r = parsers.parse_csv(fixture_text("vec_interval.csv"))[0]
    d = r.to_dict("America/Chicago")
    assert d["time"].endswith("-06:00") and len(d["values"]) == 7
    s = parsers.parse_csv(fixture_text("var_interval.csv"))[0].to_dict()
    assert s["values"] is None and s["value"] == s["value"]
