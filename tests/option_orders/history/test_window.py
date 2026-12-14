"""The open-order window: its bound, and the figures the option-order docstrings state for it.

Each case is ``(now, bound, earliest, latest)``: ``earliest`` and ``latest`` are 366 and
365 calendar days before ``now`` in US Eastern Time, measured with a time-zone database
once and written here, so the test needs none. The instants straddle both daylight-saving
changes of 2023 and a leap day; the last is the harness clock's default.

A docstring states the window as "the last <days> days", optionally followed by "and <hours>
hours"; each such figure is checked against ``WINDOW_DAYS`` and the margin the bound adds.
"""

import datetime
import inspect
import re

import pytest

from greenrobin_stocks import AsyncClient, Client
from greenrobin_stocks._core import AsyncCore, SyncCore
from greenrobin_stocks._option_orders import CLIENT_DOC, AsyncMethods, SyncMethods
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


@pytest.mark.parametrize(("now", "bound", "earliest", "latest"), WINDOW_CASES)
def test_the_bound_is_exact_and_inside_the_eastern_band(
    now: int, bound: str, earliest: str, latest: str
):
    assert open_window_start(float(now)) == bound
    # Same-format UTC timestamps compare as text in time order.
    assert earliest <= bound <= latest


def test_a_fractional_now_gives_the_bound_of_its_second():
    assert open_window_start(1_700_000_000.999) == open_window_start(1_700_000_000.0)


FIGURE = re.compile(r"\blast (\d+) days(?: and (\d+) hours)?")
WHOLE_NOW = 1_700_000_000


def margin_seconds() -> int:
    """Return how far the bound lies before ``WINDOW_DAYS`` days back, for a whole ``now``."""
    bound = datetime.datetime.fromisoformat(open_window_start(float(WHOLE_NOW)))
    return WHOLE_NOW - int(bound.timestamp()) - WINDOW_DAYS * 86_400


def window_figures(doc: str) -> list[tuple[int, int | None]]:
    """Return each window figure in ``doc`` as ``(days, hours)``, ``hours`` ``None`` if unstated."""
    return [
        (int(days), int(hours) if hours else None)
        for days, hours in FIGURE.findall(" ".join(doc.split()))
    ]


def window_mismatches(doc: str) -> list[str]:
    """Return a description of each window figure in ``doc`` that the code doesn't compute."""
    mismatches: list[str] = []
    for days, hours in window_figures(doc):
        if days != WINDOW_DAYS:
            mismatches.append(f"{days} days stated, WINDOW_DAYS is {WINDOW_DAYS}")
        if hours is not None and hours * 3600 != margin_seconds():
            mismatches.append(f"{hours} hours stated, the bound adds {margin_seconds()} seconds")
    return mismatches


def slot_methods(methods: type, core: type) -> list[str]:
    """Return the public method names the option-order slot adds to a client."""
    return sorted(n for n in set(dir(methods)) - set(dir(core)) if not n.startswith("_"))


SLOT_DOCS = [
    *(
        pytest.param(inspect.getdoc(getattr(client, name)) or "", id=f"{client.__name__}.{name}")
        for client, methods, core in (
            (Client, SyncMethods, SyncCore),
            (AsyncClient, AsyncMethods, AsyncCore),
        )
        for name in slot_methods(methods, core)
    ),
    pytest.param(CLIENT_DOC, id="CLIENT_DOC"),
]


@pytest.mark.parametrize("doc", SLOT_DOCS)
def test_each_window_figure_matches_the_constant_and_the_bound(doc: str):
    assert window_mismatches(doc) == []


@pytest.mark.parametrize("client", [Client, AsyncClient])
def test_the_open_orders_docstring_states_the_window(client: type[Client | AsyncClient]):
    doc = inspect.getdoc(client.get_all_open_option_orders) or ""

    assert window_figures(doc)


def test_a_day_figure_the_constant_doesnt_set_is_reported():
    doc = f"Orders updated in the last {WINDOW_DAYS + 1} days are read."

    assert window_mismatches(doc) == [
        f"{WINDOW_DAYS + 1} days stated, WINDOW_DAYS is {WINDOW_DAYS}"
    ]


def test_an_hour_figure_the_bound_doesnt_add_is_reported():
    hours = margin_seconds() // 3600 + 1
    doc = f"Orders updated in the last {WINDOW_DAYS} days and {hours} hours are read."

    assert window_mismatches(doc) == [
        f"{hours} hours stated, the bound adds {margin_seconds()} seconds"
    ]


def test_a_figure_without_hours_is_read():
    assert window_figures(f"the last {WINDOW_DAYS} days") == [(WINDOW_DAYS, None)]


def test_a_figure_wrapped_across_lines_is_read():
    doc = f"Orders updated in the last\n    {WINDOW_DAYS} days and\n    12 hours are read."

    assert window_figures(doc) == [(WINDOW_DAYS, 12)]
