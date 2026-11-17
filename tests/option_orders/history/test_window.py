"""The open-order window's bound: 365 days and 12 hours before the clock's now (ruling R-32).

Each case is ``(now, bound, earliest, latest)``: ``earliest`` and ``latest`` are 366 and
365 calendar days before ``now`` in US Eastern Time, measured with a time-zone database
once and written here, so the test needs none. The instants straddle both daylight-saving
changes of 2023 and a leap day; the last is the harness clock's default.
"""

import pytest

from greenrobin_stocks._option_orders._history.window import WINDOW_DAYS, open_window_start

pytestmark = pytest.mark.unit

WINDOW_CASES = [
    (1678602600, "2022-03-11T18:30:00Z", "2022-03-11T06:30:00Z", "2022-03-12T06:30:00Z"),
    (1678606200, "2022-03-11T19:30:00Z", "2022-03-11T08:30:00Z", "2022-03-12T08:30:00Z"),
    (1699162200, "2022-11-04T17:30:00Z", "2022-11-04T05:30:00Z", "2022-11-05T05:30:00Z"),
    (1699165800, "2022-11-04T18:30:00Z", "2022-11-04T05:30:00Z", "2022-11-05T05:30:00Z"),
    (1678708800, "2022-03-13T00:00:00Z", "2022-03-12T13:00:00Z", "2022-03-13T12:00:00Z"),
    (1699272000, "2022-11-06T00:00:00Z", "2022-11-05T11:00:00Z", "2022-11-06T12:00:00Z"),
    (1709294400, "2023-03-02T00:00:00Z", "2023-03-01T12:00:00Z", "2023-03-02T12:00:00Z"),
    (1700000000, "2022-11-14T10:13:20Z", "2022-11-13T22:13:20Z", "2022-11-14T22:13:20Z"),
]


def test_the_window_is_365_days():
    assert WINDOW_DAYS == 365


@pytest.mark.parametrize(("now", "bound", "earliest", "latest"), WINDOW_CASES)
def test_the_bound_is_exact_and_inside_the_eastern_band(
    now: int, bound: str, earliest: str, latest: str
):
    assert open_window_start(float(now)) == bound
    # Same-format UTC timestamps compare as text in time order.
    assert earliest <= bound <= latest


def test_a_fractional_now_gives_the_bound_of_its_second():
    assert open_window_start(1_700_000_000.999) == open_window_start(1_700_000_000.0)
