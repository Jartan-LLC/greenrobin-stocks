"""Aggregate position reads on both clients: ``OptionAggregatePosition``."""

import datetime
from collections.abc import Callable
from decimal import Decimal

import pytest

from greenrobin_stocks import (
    Client,
    OptionAggregatePosition,
    OptionAggregatePositionLeg,
    RequestRefusedError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from tests.conftest import HttpMock
from tests.options.positions.fixtures import (
    ACCOUNTS,
    AGGREGATES,
    CAPTURED,
    LISTING_REQUEST,
    aggregates_page,
    answer_listing,
    load,
    page,
    queries,
    sent,
    urls,
)

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def listed(http: HttpMock) -> None:
    """Answer the account listing, ``CAPTURED`` marked as the default, before each read."""
    answer_listing(http)


PAGE_2 = f"{AGGREGATES}?cursor=a2"
NUMBER_FIELDS = (
    "average_open_price",
    "quantity",
    "intraday_average_open_price",
    "intraday_quantity",
    "trade_value_multiplier",
    "clearing_running_quantity",
    "clearing_cost_basis",
    "clearing_intraday_running_quantity",
    "clearing_intraday_cost_basis",
)
TEXT_FIELDS = (
    "chain",
    "account",
    "account_number",
    "account_number_rhs",
    "symbol",
    "strategy",
    "strategy_code",
    "direction",
    "intraday_direction",
    "clearing_direction",
    "clearing_intraday_direction",
    "underlying_type",
    "detail_display_name",
)
LEG_TEXT_FIELDS = ("position", "position_type", "option", "option_type", "clearing_direction")

READS: dict[str, Callable[[Client], list[OptionAggregatePosition]]] = {
    "get_aggregate_positions": lambda client: client.get_aggregate_positions(),
    "get_aggregate_open_positions": lambda client: client.get_aggregate_open_positions(),
}
OPEN_QUERY = {
    "get_aggregate_positions": {"account_numbers": CAPTURED},
    "get_aggregate_open_positions": {"nonzero": "True", "account_numbers": CAPTURED},
}


def test_all_strategies_are_read_in_order_for_the_default_account(client: Client, http: HttpMock):
    http.get(AGGREGATES, json=aggregates_page())

    found = client.get_aggregate_positions()

    assert sent(http) == [LISTING_REQUEST, ("GET", AGGREGATES, {"account_numbers": CAPTURED})]
    assert [strategy.raw for strategy in found] == aggregates_page()["results"]
    assert all(isinstance(strategy, OptionAggregatePosition) for strategy in found)


def test_a_strategy_and_its_leg_read_every_field_by_its_kind(client: Client, http: HttpMock):
    http.get(AGGREGATES, json=aggregates_page())
    entry = aggregates_page()["results"][0]

    strategy = client.get_aggregate_positions()[0]

    assert strategy.id == entry["id"]
    for name in TEXT_FIELDS:
        assert getattr(strategy, name) == entry[name], name
    for name in NUMBER_FIELDS:
        value = getattr(strategy, name)
        assert isinstance(value, Decimal), name
        assert str(value) == entry[name], name
    utc = datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=datetime.UTC)
    assert (strategy.created_at, strategy.updated_at) == (utc, utc)
    assert strategy.raw == entry
    assert strategy.legs is not None
    assert len(strategy.legs) == 1
    leg = strategy.legs[0]
    leg_entry = entry["legs"][0]
    assert isinstance(leg, OptionAggregatePositionLeg)
    assert (leg.id, leg.option_id) == (leg_entry["id"], leg_entry["option_id"])
    for name in LEG_TEXT_FIELDS:
        assert getattr(leg, name) == leg_entry[name], name
    assert leg.expiration_date == datetime.date(2026, 1, 2)
    assert leg.strike_price == Decimal("178.8085")
    assert leg.clearing_cost_basis_in_strategy == Decimal("0.0000")
    assert leg.settle_on_open is False
    assert leg.ratio_quantity == 1
    assert type(leg.ratio_quantity) is int
    assert leg.raw == leg_entry


def test_open_strategies_send_nonzero_true_and_return_an_empty_list(client: Client, http: HttpMock):
    http.get(AGGREGATES, json=load("get_aggregate_open_positions"))

    assert client.get_aggregate_open_positions() == []
    assert queries(http)[1] == [("nonzero", "True"), ("account_numbers", CAPTURED)]
    assert urls(http) == [ACCOUNTS, AGGREGATES]


@pytest.mark.parametrize("name", READS)
def test_two_pages_return_every_strategy_in_page_order(name: str, client: Client, http: HttpMock):
    first, second = aggregates_page()["results"]
    http.get(AGGREGATES, query=OPEN_QUERY[name], json=page(first, link=PAGE_2))
    http.get(PAGE_2, json=page(second))

    found = READS[name](client)

    assert [strategy.raw for strategy in found] == [first, second]
    assert sent(http) == [
        LISTING_REQUEST,
        ("GET", AGGREGATES, OPEN_QUERY[name]),
        ("GET", AGGREGATES, {"cursor": "a2"}),
    ]


@pytest.mark.parametrize("name", READS)
def test_a_failed_second_page_raises_and_returns_nothing(name: str, client: Client, http: HttpMock):
    first = aggregates_page()["results"][0]
    http.get(AGGREGATES, query=OPEN_QUERY[name], json=page(first, link=PAGE_2))
    http.get(PAGE_2, status=404, json={"detail": "x"})

    with pytest.raises(RequestRefusedError) as raised:
        READS[name](client)

    assert raised.value.status == 404


@pytest.mark.parametrize("name", READS)
def test_a_second_page_without_results_raises(name: str, client: Client, http: HttpMock):
    first = aggregates_page()["results"][0]
    http.get(AGGREGATES, query=OPEN_QUERY[name], json=page(first, link=PAGE_2))
    http.get(PAGE_2, json={"next": None, "results": None})

    with pytest.raises(UnexpectedResponseError):
        READS[name](client)


@pytest.mark.parametrize("name", READS)
def test_a_fractional_leg_ratio_names_the_legs_path(name: str, client: Client, http: HttpMock):
    entry = aggregates_page()["results"][0]
    entry["legs"][0]["ratio_quantity"] = "1.5"
    http.get(AGGREGATES, json=page(entry))

    with pytest.raises(
        UnreadableFieldError, match=r"OptionAggregatePosition\.legs\[0\]\.ratio_quantity"
    ):
        READS[name](client)
