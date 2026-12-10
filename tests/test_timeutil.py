from datetime import datetime, timezone

import pytest

from fermi_ifbeam.timeutil import format_time, parse_duration, parse_time, split_interval

NOW = 1796934686.0  # 2026-12-10T20:31:26Z


@pytest.mark.parametrize("text,expected", [
    (None, NOW), ("now", NOW), ("", NOW),
    (1796934686, 1796934686.0), (1796934686151, 1796934686.151),
    ("1796934686.5", 1796934686.5),
    ("-30s", NOW - 30), ("-5m", NOW - 300), ("-2h", NOW - 7200), ("-1d", NOW - 86400),
    ("-1w", NOW - 604800), ("-1h30m", NOW - 5400), ("now-10m", NOW - 600), ("+5m", NOW + 300),
    ("2026-12-10T20:31:26Z", NOW), ("2026-12-10T20:31:26+00:00", NOW),
    ("2026-12-10T14:31:26-06:00", NOW),
    ("2026-12-10T14:31:26", NOW),            # naive -> America/Chicago (CST)
    ("2026-12-10 14:31:26.000", NOW),
    ("2026-12-10 14:31:26.123456789", NOW + 0.123456),
])
def test_parse_time(text, expected):
    assert parse_time(text, now=NOW) == pytest.approx(expected, abs=1e-6)


def test_naive_utc_and_dst():
    assert parse_time("2026-12-10T20:31:26", naive_tz="UTC") == NOW
    # CDT in July: -05:00
    assert parse_time("2026-07-01T12:00:00") == datetime(2026, 7, 1, 17, tzinfo=timezone.utc).timestamp()
    # spring-forward boundary
    assert parse_time("2026-03-08T01:59:59") == datetime(2026, 3, 8, 7, 59, 59, tzinfo=timezone.utc).timestamp()
    assert parse_time("2026-03-08T03:00:00") == datetime(2026, 3, 8, 8, 0, 0, tzinfo=timezone.utc).timestamp()


def test_datetime_inputs():
    assert parse_time(datetime(2026, 12, 10, 20, 31, 26, tzinfo=timezone.utc)) == NOW
    assert parse_time(datetime(2026, 12, 10, 14, 31, 26)) == NOW


def test_today_yesterday():
    t = parse_time("today", now=NOW)
    assert format_time(t, "America/Chicago").startswith("2026-12-10T00:00:00")
    assert parse_time("yesterday", now=NOW) == t - 86400


def test_bad_inputs():
    for bad in ("garbage", "-5x", "2026-13-01"):
        with pytest.raises(ValueError):
            parse_time(bad, now=NOW)
    with pytest.raises(TypeError):
        parse_time(True)


def test_duration_and_split():
    assert parse_duration("1h30m") == 5400
    assert parse_duration("90") == 90
    chunks = list(split_interval(0, 10, 3))
    assert chunks == [(0, 3), (3, 6), (6, 9), (9, 10)]
    assert list(split_interval(0, 10, 0)) == [(0, 10)]


def test_format_time():
    assert format_time(NOW, "UTC") == "2026-12-10T20:31:26.000+00:00"
    assert format_time(NOW, "America/Chicago") == "2026-12-10T14:31:26.000-06:00"
