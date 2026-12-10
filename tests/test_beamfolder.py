import pytest

from conftest import fixture_text
from fermi_ifbeam import parsers
from fermi_ifbeam.beamfolder import BeamFolder, BeamFolderError, BeamFolderScanner

ROWS = parsers.parse_csv(fixture_text("bundle_interval.csv"))


class FakeClient:
    def __init__(self, rows):
        self.rows = rows
        self.calls = []

    def get_bundle_series(self, bundle, t0, t1, devices=None, chunk_seconds=None):
        self.calls.append((t0, t1))
        return [r for r in self.rows if t0 * 1000 <= r.clock_ms < t1 * 1000]


def first_time(name):
    return min(r.time for r in ROWS if r.name == name)


def test_window_rounding():
    fc = FakeClient(ROWS)
    bf = BeamFolder("NuMI_Muon", client=fc, time_width=500)
    bf.fill_cache(ROWS[0].time)
    t0, t1 = fc.calls[0]
    assert t0 % 60 == 0 and t1 % 60 == 0 and t0 <= ROWS[0].time < t1
    bf.fill_cache(ROWS[0].time + 1)
    assert len(fc.calls) == 1        # served from the folder cache


def test_named_data_elements_and_times():
    bf = BeamFolder("NuMI_Muon", client=FakeClient(ROWS))
    t = first_time("E:TRTGTD")
    val, at = bf.get_named_data(t, "E:TRTGTD@")[0]
    assert at == pytest.approx(t) and isinstance(val, float)
    hp3 = bf.GetNamedData(t + 0.001, "E:HP121[3]")[0]
    ref = next(r for r in ROWS if r.name == "E:HP121[]" and abs(r.time - t) < 0.125)
    assert hp3 == ref.values[3]


def test_named_vector_and_errors():
    bf = BeamFolder("NuMI_Muon", client=FakeClient(ROWS))
    t = first_time("E:HP121[]")
    vals, at = bf.get_named_vector(t, "E:HP121[]")
    assert len(vals) > 1 and at == pytest.approx(t)
    with pytest.raises(BeamFolderError):
        bf.get_named_data(t, "E:NOSUCH")
    with pytest.raises(BeamFolderError):
        bf.get_named_data(t + 0.5, "E:TRTGTD")      # outside epsilon
    bf.set_epsilon(1.0)
    bf.get_named_data(t + 0.5, "E:TRTGTD")
    assert "E:TRTGTD" in bf.get_device_list() and bf.get_time_list("E:TRTGTD")


def test_empty_raises():
    with pytest.raises(BeamFolderError):
        BeamFolder("X", client=FakeClient([])).fill_cache(1796934686)


def test_scanner_visits_every_row_once():
    t0 = ROWS[0].time
    t1 = ROWS[-1].time
    sc = BeamFolderScanner("NuMI_Muon", t0, end_time=t1, client=FakeClient(ROWS), time_width=1)
    got = list(sc)
    assert len(got) == len({(r.clock_ms, r.name) for r in ROWS})
    assert [g[0] for g in got] == sorted(g[0] for g in got)
