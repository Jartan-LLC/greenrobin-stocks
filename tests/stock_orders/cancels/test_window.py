"""The open-order window: 365 Eastern days back, from the client clock; cancel-all reads without it.

The bound is checked as a pure function on instants on both sides of each daylight-saving
change, against Eastern instants written with fixed offsets (no time-zone database), and
through the harness with the client's fake clock pinned.
"""

import datetime
import re
from typing import Any

import pytest

from greenrobin_stocks import Client
from greenrobin_stocks._orders.window import open_window_start
from tests.conftest import HttpMock
from tests.harness import FakeClock, HarnessRun
from tests.shared_fixtures import shared_paths
from tests.stock_orders.cancels.support import (
    ACCOUNT,
    BOUND,
    BOUNDED_QUERY,
    COPIES,
    FIXTURES,
    FULL_QUERY,
    LISTING_READ,
    ORDERS_URL,
    bounded_read,
    cancel,
    cancel_answer,
    cancel_url,
    full_read,
    made_open,
    orders,
    page,
    requests,
)
from tests.stock_orders.history.fixtures import answer_listing

pytestmark = pytest.mark.unit

EDT = datetime.timezone(datetime.timedelta(hours=-4))
EST = datetime.timezone(datetime.timedelta(hours=-5))


def at(text: str) -> datetime.datetime:
    return datetime.datetime.fromisoformat(text)


# Now, the bound, and the instants 365 and 366 Eastern calendar days back.
DST_ROWS = [
    pytest.param(
        "2026-03-08T03:30:00-04:00",
        "2025-03-07T19:30:00Z",
        "2025-03-08T03:30:00-05:00",
        "2025-03-07T03:30:00-05:00",
        id="just-after-the-march-change",
    ),
    pytest.param(
        "2026-03-08T01:30:00-05:00",
        "2025-03-07T18:30:00Z",
        "2025-03-08T01:30:00-05:00",
        "2025-03-07T01:30:00-05:00",
        id="just-before-the-march-change",
    ),
    pytest.param(
        "2026-03-09T12:00:00-04:00",
        "2025-03-09T04:00:00Z",
        "2025-03-09T12:00:00-04:00",
        "2025-03-08T12:00:00-05:00",
        id="the-day-after-the-march-change",
    ),
    pytest.param(
        "2026-11-01T01:30:00-04:00",
        "2025-10-31T17:30:00Z",
        "2025-11-01T01:30:00-04:00",
        "2025-10-31T01:30:00-04:00",
        id="the-first-0130-of-the-november-change",
    ),
    pytest.param(
        "2026-11-01T01:30:00-05:00",
        "2025-10-31T18:30:00Z",
        "2025-11-01T01:30:00-04:00",
        "2025-10-31T01:30:00-04:00",
        id="the-second-0130-of-the-november-change",
    ),
    pytest.param(
        "2026-11-02T12:00:00-05:00",
        "2025-11-02T05:00:00Z",
        "2025-11-02T12:00:00-05:00",
        "2025-11-01T12:00:00-04:00",
        id="the-day-after-the-november-change",
    ),
    pytest.param(
        "2026-07-01T12:00:00-04:00",
        "2025-07-01T04:00:00Z",
        "2025-07-01T12:00:00-04:00",
        "2025-06-30T12:00:00-04:00",
        id="summer",
    ),
    pytest.param(
        "2026-01-15T12:00:00-05:00",
        "2025-01-15T05:00:00Z",
        "2025-01-15T12:00:00-05:00",
        "2025-01-14T12:00:00-05:00",
        id="winter",
    ),
]


@pytest.mark.parametrize(("now", "bound", "back_365", "back_366"), DST_ROWS)
def test_the_bound_lies_between_366_and_365_eastern_days_back(
    now: str, bound: str, back_365: str, back_366: str
):
    written = open_window_start(at(now).timestamp())

    assert written == bound
    assert at(back_366) <= at(written) <= at(back_365)


def test_the_rows_offsets_are_eastern_ones():
    for row in DST_ROWS:
        now, _, back_365, back_366 = row.values
        for text in (now, back_365, back_366):
            assert at(str(text)).tzinfo in (EDT, EST), text


def test_the_default_fake_clocks_bound_is_the_documented_one():
    assert open_window_start(1_700_000_000.0) == BOUND


def test_the_fraction_of_now_is_dropped():
    assert open_window_start(1_700_000_000.9) == BOUND


def test_the_bound_is_utc_with_whole_seconds_and_a_z():
    assert re.fullmatch(
        r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", open_window_start(1_700_000_000.25)
    )


# The window through the harness


def test_the_open_orders_read_sends_the_bound_from_the_default_clock(
    client: Client, http: HttpMock
):
    answer_listing(http)
    http.get(ORDERS_URL, query=BOUNDED_QUERY, json=page())

    assert client.get_all_open_stock_orders() == []

    assert requests(http) == [LISTING_READ, bounded_read()]


def test_the_bound_follows_the_clients_clock(
    client: Client, http: HttpMock, harness_run: HarnessRun
):
    harness_run.client._state.set_clock(FakeClock(1_750_000_000.5))
    query = {"account_numbers": ACCOUNT, "updated_at[gte]": "2024-06-15T03:06:40Z"}
    answer_listing(http)
    http.get(ORDERS_URL, query=query, json=page())

    client.get_all_open_stock_orders()

    assert requests(http) == [LISTING_READ, bounded_read(query)]


def test_cancel_all_reads_with_no_bound(client: Client, http: HttpMock):
    answer_listing(http)
    http.get(ORDERS_URL, query=FULL_QUERY, json=page())

    assert client.cancel_all_stock_orders() == []

    assert requests(http) == [LISTING_READ, full_read()]


def old_open_stop() -> dict[str, Any]:
    """A recorded order made an open good-til-canceled stop, last updated 2021-06-01."""
    order = made_open(orders(1)[0])
    order.update(
        type="market",
        trigger="stop",
        stop_price="10.00",
        time_in_force="gtc",
        state="confirmed",
        updated_at="2021-06-01T14:30:00.000000Z",
    )
    return order


def test_an_open_stop_older_than_the_window_is_cancelled_by_cancel_all_and_not_listed(
    client: Client, http: HttpMock
):
    # Robinhood answers the bounded read without the stop last updated before the window, and
    # the full read with it.
    stop = old_open_stop()
    assert stop["updated_at"] < BOUND
    answer_listing(http)
    http.get(ORDERS_URL, query=BOUNDED_QUERY, json=page())
    http.get(ORDERS_URL, query=FULL_QUERY, json=page(stop))
    http.post(cancel_url(stop["id"]), json=cancel_answer())

    listed = client.get_all_open_stock_orders()
    cancelled = client.cancel_all_stock_orders()

    assert listed == []
    assert [order.raw for order in cancelled] == [stop]
    assert requests(http) == [
        LISTING_READ,
        bounded_read(),
        LISTING_READ,
        full_read(),
        cancel(stop["id"]),
    ]


# The copied fixtures


def test_the_tree_and_the_shared_fixtures_hold_only_the_copies():
    found = {p.relative_to(FIXTURES).as_posix() for p in FIXTURES.rglob("*") if p.is_file()}

    assert found | shared_paths(FIXTURES) == COPIES
