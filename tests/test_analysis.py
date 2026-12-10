import math

import pytest

from conftest import fixture_text
from fermi_ifbeam import analysis, parsers

SERIES = parsers.parse_csv(fixture_text("var_interval.csv"))
BUNDLE = parsers.parse_csv(fixture_text("bundle_interval.csv"))


def test_summarize():
    s = analysis.summarize(SERIES, threshold=40)
    vals = [r.value for r in SERIES]
    assert s["count"] == len(vals) and s["mean"] == pytest.approx(sum(vals) / len(vals))
    assert s["min"] == min(vals) and s["fraction_above"] == pytest.approx(
        sum(v > 40 for v in vals) / len(vals))
    assert analysis.summarize([]) == {"count": 0, "valid": 0}


def test_downsample():
    d = analysis.downsample(BUNDLE, 10)
    assert len(d) <= 10 and d[-1] is BUNDLE[-1] and d[0] is BUNDLE[0]
    assert analysis.downsample(SERIES, 0) == SERIES


def test_dataframes():
    pytest.importorskip("pandas")
    df = analysis.to_dataframe(BUNDLE, tz="America/Chicago", expand_vectors=True)
    assert len(df) == len(BUNDLE) and "v0" in df and str(df["time"].dt.tz) == "America/Chicago"
    wide = analysis.to_wide(BUNDLE)
    assert "E:TRTGTD" in wide.columns and len(wide) >= 3
    # each event is one row: no device has missing values from ms jitter
    assert wide["E:TRTGTD"].notna().all() and wide["E:MM1GPR"].notna().all()
    exact = analysis.to_wide(BUNDLE, tolerance_ms=None)
    assert len(exact) >= len(wide)


def test_group_events():
    ids = analysis.group_events(BUNDLE)
    assert len(set(ids)) == len(analysis.to_wide(BUNDLE)) and len(ids) == len(BUNDLE)
