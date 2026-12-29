from datetime import date, timedelta

import pytest

from cartera import technical as ta

END = date(2026, 12, 24)


def _sessions(values, end=END):
    """Un precio por día laborable, el último en `end`."""
    out, day = [], end
    for value in reversed(values):
        while day.weekday() > 4:
            day -= timedelta(days=1)
        out.append((day, float(value)))
        day -= timedelta(days=1)
    return out[::-1]


def test_rising_series():
    r = ta.read(_sessions(range(1, 301)))
    assert (r.short, r.long) == (275.5, 200.5)
    assert r.trend == ta.UP and r.rsi == 100
    assert r.gap == pytest.approx(300 / 200.5 - 1)
    assert (r.high, r.from_high, r.place) == (300, 0, 1)
    # Hace 91 días naturales hubo 65 sesiones menos.
    assert r.changes["3M"] == pytest.approx(300 / 235 - 1)


def test_falling_and_undecided_series():
    assert ta.read(_sessions(range(300, 0, -1))).trend == ta.DOWN
    r = ta.read(_sessions([100] * 240 + [120] * 40 + [90]))
    assert r.trend == ta.FLAT and r.short > r.long > r.last


def test_cross_gives_the_day_the_short_average_passed_the_long_one():
    points = _sessions([100] * 250 + [90] * 5 + [130] * 30)
    day, up = ta.read(points).cross
    # Cinco sesiones a 90 pesan 50; dos a 130 ya suman 60.
    assert up and day == points[256][0]


@pytest.mark.parametrize("missing", [slice(-100, -90), slice(-201, None, 2)])
def test_gaps_leave_the_average_empty(missing):
    points = _sessions(range(1, 301))
    del points[missing]
    r = ta.read(points)
    assert r.long is None and r.trend is None and r.high is None


def test_weekly_prices_are_not_sessions():
    points = [(END - timedelta(days=7 * i), 10.0 + i) for i in range(300)][::-1]
    r = ta.read(points)
    assert (r.short, r.long, r.rsi, r.count) == (None, None, None, 1)
    assert r.changes["1A"] < 0


def test_monthly_series_use_their_own_averages():
    points = [(date(2024 + m // 12, m % 12 + 1, 1), float(m + 1)) for m in range(36)]
    r = ta.read(points, ta.MONTHLY)
    assert (r.short, r.long, r.trend, r.rsi) == (35, 31.5, ta.UP, None)
    assert r.changes["1A"] == pytest.approx(36 / 24 - 1)
    assert (r.high, r.low) == (36, 24)


def test_one_month_back_is_the_previous_month():
    """De marzo a febrero hay menos de 30 días: contar días saltaría a enero."""
    points = [(date(2026, m, 1), float(m)) for m in (1, 2, 3)]
    assert ta.read(points, ta.MONTHLY).changes == {"1M": 0.5}


def test_interest_rates_are_compared_in_points():
    r = ta.read(_sessions([-0.5] * 250 + [1.5] * 50), in_points=True)
    assert r.changes["1A"] == 2 and r.gap == pytest.approx(1.5) and r.from_high == 0


def test_rsi_known_values():
    # Subidas de 2 y bajadas de 1 alternas: la fuerza ronda dos tercios.
    values = [100.0]
    for i in range(200):
        values.append(values[-1] + (2 if i % 2 else -1))
    assert ta.rsi(values) == pytest.approx(66.7, abs=2.5)
    assert ta.rsi([5.0] * 100) is None
    assert ta.rsi(values[:30]) is None


def test_empty_and_single():
    assert ta.read([]) is None
    r = ta.read([(END, 5.0)])
    assert (r.last, r.trend, r.changes) == (5, None, {})
