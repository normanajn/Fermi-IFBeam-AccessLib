"""Parity of the optional C++ parser with the Python parser."""
import pytest

from conftest import fixture_text
from fermi_ifbeam import parsers

native = pytest.importorskip("fermi_ifbeam._native", reason="C++ module not built")


@pytest.mark.parametrize("name", ["var_interval.csv", "vec_interval.csv", "bundle_snapshot.csv",
                                  "bundle_interval.csv", "event_snapshot.csv", "empty_interval.csv"])
def test_csv_parity(name):
    text = fixture_text(name)
    py = parsers.parse_csv(text)
    nat = native.parse_csv(text)
    assert len(py) == len(nat)
    for p, (e, n, c, u, v) in zip(py, nat):
        assert (p.event, p.name, p.clock_ms, p.units) == (e, n, c, u)
        assert list(p.values) == pytest.approx(list(v), nan_ok=True)


def test_xml_parity():
    text = fixture_text("vec_interval.xml")
    assert [tuple(m.values) for m in parsers.parse_xml(text)] == \
        [tuple(r[4]) for r in native.parse_xml(text)]


def test_time_parity():
    from fermi_ifbeam.timeutil import parse_time
    for t in ("2026-12-10T14:31:26", "2026-07-01T12:00:00", "2026-12-10T20:31:26Z", "-5m", "today"):
        assert native.parse_time(t, 1796934686.0) == pytest.approx(parse_time(t, now=1796934686.0))
