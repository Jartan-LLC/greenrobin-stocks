"""The S&P 500 movers on both clients: every page as ``Mover`` models with exact figures.

Every case runs on ``Client`` and ``AsyncClient`` through the harness, on the copied
fixture and synthetic variants of it, and asserts the exact requests sent.
"""

import datetime
from decimal import Decimal
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    Client,
    Mover,
    MoverPriceMovement,
    RequestRefusedError,
    RequestTimeoutError,
    UnexpectedResponseError,
)
from tests.conftest import HttpMock
from tests.market_data.markets.fixtures import MOVERS, MOVERS_PAGE_2, movers_page, page, sent

pytestmark = pytest.mark.unit

UP = ("GET", MOVERS, {"direction": "up"})
UP_PAGE_2 = ("GET", MOVERS, {"cursor": "synthetic", "direction": "up"})


def answer_up(http: HttpMock, **reply: Any) -> None:
    http.get(MOVERS, query={"direction": "up"}, **reply)


def two_pages(http: HttpMock, **second: Any) -> list[dict[str, Any]]:
    """Answer ``direction=up`` in two pages of the copied movers; return the records."""
    records = movers_page()["results"]
    answer_up(http, json=page(*records[:3], link=MOVERS_PAGE_2))
    http.get(MOVERS_PAGE_2, **(second or {"json": page(*records[3:])}))
    return records


# The copied fixture read as models with their kinds


def test_the_movers_read_each_result_as_a_model_with_its_kinds(client: Client, http: HttpMock):
    fixture = movers_page()
    answer_up(http, json=fixture)

    movers = client.get_top_movers_sp500("up")

    assert len(movers) == len(fixture["results"])
    for mover, record in zip(movers, fixture["results"], strict=True):
        assert type(mover) is Mover
        assert mover.raw == record
        assert mover.instrument_url == record["instrument_url"]
        assert mover.symbol == record["symbol"]
        assert mover.description == record["description"]
        assert mover.updated_at == datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=datetime.UTC)
        movement = mover.price_movement
        assert type(movement) is MoverPriceMovement
        assert movement.raw == record["price_movement"]
        assert movement.market_hours_last_movement_pct == Decimal("1.55")
        figures = record["price_movement"]
        assert movement.market_hours_last_price == Decimal(figures["market_hours_last_price"])
        assert str(movement.market_hours_last_price) == figures["market_hours_last_price"]
    assert sent(http) == [UP]


# A down mover's movement is negative


def test_a_negative_movement_reads_as_a_negative_decimal(client: Client, http: HttpMock):
    record = movers_page()["results"][0]
    record["price_movement"]["market_hours_last_movement_pct"] = "-1.55"
    http.get(MOVERS, query={"direction": "down"}, json=page(record))

    [mover] = client.get_top_movers_sp500("down")

    assert mover.price_movement is not None
    assert mover.price_movement.market_hours_last_movement_pct == Decimal("-1.55")


def test_the_direction_is_sent_trimmed_and_lower_cased(client: Client, http: HttpMock):
    http.get(MOVERS, query={"direction": "down"}, json=page())

    # Off the annotation on purpose: the run time trims and lower-cases the direction.
    client.get_top_movers_sp500(" Down ")  # pyright: ignore[reportArgumentType]

    assert sent(http) == [("GET", MOVERS, {"direction": "down"})]


# Every page, a failing later page, no results


def test_the_movers_of_every_page(client: Client, http: HttpMock):
    records = two_pages(http)

    movers = client.get_top_movers_sp500("up")

    assert [mover.symbol for mover in movers] == [record["symbol"] for record in records]
    assert sent(http) == [UP, UP_PAGE_2]


def test_a_failing_later_page_raises(client: Client, http: HttpMock):
    two_pages(http, status=500, json={"detail": "synthetic"})

    with pytest.raises(RequestRefusedError):
        client.get_top_movers_sp500("up")
    assert sent(http) == [UP, UP_PAGE_2]


def test_no_movers_give_an_empty_list(client: Client, http: HttpMock):
    answer_up(http, json=page())

    assert client.get_top_movers_sp500("up") == []
    assert sent(http) == [UP]


# A failed request reaches the caller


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
def test_a_failed_movers_request_raises_the_request_paths_error(
    client: Client, http: HttpMock, reply: dict[str, Any], error: type[Exception]
):
    answer_up(http, **reply)

    with pytest.raises(error) as raised:
        client.get_top_movers_sp500("up")

    assert type(raised.value) is error
    assert sent(http) == [UP]
