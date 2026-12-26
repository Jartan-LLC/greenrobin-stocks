"""The markets list on both clients: every page as ``Market`` models, nothing remembered.

Every case runs on ``Client`` and ``AsyncClient`` through the harness, on the copied
fixture and synthetic variants of it, and asserts the exact requests sent.
"""

import re
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    Client,
    Market,
    RequestRefusedError,
    RequestTimeoutError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from tests.conftest import HttpMock
from tests.market_data.markets.fixtures import (
    CURSOR,
    MARKETS,
    MARKETS_PAGE_2,
    MICS,
    Request,
    market,
    markets_page,
    page,
    sent,
)
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

FIELDS = (
    "url",
    "todays_hours",
    "mic",
    "operating_mic",
    "acronym",
    "name",
    "city",
    "country",
    "timezone",
    "website",
)
FIRST_PAGE: Request = ("GET", MARKETS, {})
SECOND_PAGE: Request = ("GET", MARKETS, CURSOR)


def two_pages(http: HttpMock, **second: Any) -> None:
    """Answer the list with XNYS and XNAS on page 1 and, unless replaced, XASE on page 2."""
    http.get(MARKETS, query={}, json=page(market("XNYS"), market("XNAS"), link=MARKETS_PAGE_2))
    http.get(MARKETS_PAGE_2, **(second or {"json": page(market("XASE"))}))


# The copied fixture read as models, in Robinhood's order


def test_the_markets_list_reads_each_market_as_a_model_in_order(client: Client, http: HttpMock):
    fixture = markets_page()
    http.get(MARKETS, query={}, json=fixture)

    markets = client.get_markets()

    assert all(type(entry) is Market for entry in markets)
    assert [entry.mic for entry in markets] == list(MICS)
    for entry, record in zip(markets, fixture["results"], strict=True):
        assert entry.raw == record
        assert {field: getattr(entry, field) for field in FIELDS} == {f: record[f] for f in FIELDS}
    assert markets[0].todays_hours == f"{MARKETS}XNYS/hours/2026-01-02/"
    assert sent(http) == [FIRST_PAGE]


# Every page; a failing later page raises


def test_the_markets_list_reads_every_page(client: Client, http: HttpMock):
    two_pages(http)

    markets = client.get_markets()

    assert [entry.mic for entry in markets] == ["XNYS", "XNAS", "XASE"]
    assert sent(http) == [FIRST_PAGE, SECOND_PAGE]


@pytest.mark.parametrize(
    ("reply", "error"),
    [
        ({"status": 500, "json": {"detail": "synthetic"}}, RequestRefusedError),
        ({"status": 404, "json": {"detail": "Not found."}}, RequestRefusedError),
        ({"body": httpx2.ReadTimeout("synthetic")}, RequestTimeoutError),
        ({"body": "<html>not json</html>"}, UnexpectedResponseError),
    ],
    ids=["500", "404", "timeout", "not-json"],
)
@pytest.mark.parametrize("position", ["first-page", "later-page"])
def test_a_failing_page_raises_for_the_whole_list(
    client: Client, http: HttpMock, position: str, reply: dict[str, Any], error: type[Exception]
):
    if position == "first-page":
        http.get(MARKETS, query={}, **reply)
    else:
        two_pages(http, **reply)

    with pytest.raises(error) as raised:
        client.get_markets()

    assert type(raised.value) is error
    expected = [FIRST_PAGE] if position == "first-page" else [FIRST_PAGE, SECOND_PAGE]
    assert sent(http) == expected


# A record the model can't read raises for the whole list


def test_a_market_that_cant_be_read_raises_for_the_whole_list(client: Client, http: HttpMock):
    unreadable = market("XNAS")
    unreadable["name"] = 5
    http.get(MARKETS, query={}, json=page(market("XNYS"), unreadable))

    with pytest.raises(
        UnreadableFieldError,
        match=rf"^Market\.name: expected a string; {re.escape(ANSWER_CLAUSE)}$",
    ):
        client.get_markets()
    assert sent(http) == [FIRST_PAGE]


# No results


def test_no_markets_give_an_empty_list(client: Client, http: HttpMock):
    http.get(MARKETS, query={}, json=page())

    assert client.get_markets() == []
    assert sent(http) == [FIRST_PAGE]


# Nothing remembered


def test_the_list_is_read_again_after_a_success_and_after_a_refusal(client: Client, http: HttpMock):
    http.get(MARKETS, query={}, json=markets_page())
    http.get(MARKETS, query={}, status=500, json={"detail": "synthetic"})
    http.get(MARKETS, query={}, json=markets_page())

    first = client.get_markets()
    with pytest.raises(RequestRefusedError):
        client.get_markets()
    again = client.get_markets()

    assert [entry.mic for entry in again] == [entry.mic for entry in first]
    assert first[0] is not again[0]
    assert sent(http) == [FIRST_PAGE] * 3
