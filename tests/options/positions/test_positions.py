"""Option position reads on both clients: ``OptionPosition``.

Every case runs on ``Client`` and ``AsyncClient`` through the harness, on the copied
fixtures and synthetic variants of them, and asserts the exact requests sent.
"""

import datetime
from collections.abc import Callable
from decimal import Decimal

import pytest

from greenrobin_stocks import (
    Client,
    OptionPosition,
    RequestRefusedError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from tests.conftest import HttpMock
from tests.options.positions.fixtures import (
    ACCOUNTS,
    CAPTURED,
    LISTING_REQUEST,
    POSITIONS,
    answer_listing,
    empty_page,
    nonzero_position,
    page,
    positions_page,
    queries,
    sent,
    urls,
)

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def listed(http: HttpMock) -> None:
    """Answer the account listing, ``CAPTURED`` marked as the default, before each read."""
    answer_listing(http)


PAGE_2 = f"{POSITIONS}?cursor=p2"
NUMBER_FIELDS = (
    "average_price",
    "quantity",
    "intraday_quantity",
    "intraday_average_open_price",
    "trade_value_multiplier",
    "pending_assignment_quantity",
    "pending_buy_quantity",
    "pending_exercise_quantity",
    "pending_expiration_quantity",
    "pending_expired_quantity",
    "pending_sell_quantity",
    "clearing_running_quantity",
    "clearing_cost_basis",
    "clearing_intraday_running_quantity",
    "clearing_intraday_cost_basis",
)
TEXT_FIELDS = (
    "account",
    "account_number",
    "account_number_rhs",
    "option",
    "url",
    "chain_symbol",
    "type",
    "clearing_direction",
    "clearing_intraday_direction",
)

READS: dict[str, Callable[[Client], list[OptionPosition]]] = {
    "get_all_option_positions": lambda client: client.get_all_option_positions(),
    "get_open_option_positions": lambda client: client.get_open_option_positions(),
}
OPEN_QUERY = {
    "get_all_option_positions": {"account_numbers": CAPTURED},
    "get_open_option_positions": {"nonzero": "true", "account_numbers": CAPTURED},
}


def test_all_positions_are_read_in_order_for_the_default_account(client: Client, http: HttpMock):
    http.get(POSITIONS, json=positions_page())

    found = client.get_all_option_positions()

    assert sent(http) == [LISTING_REQUEST, ("GET", POSITIONS, {"account_numbers": CAPTURED})]
    assert [position.id for position in found] == [
        entry["id"] for entry in positions_page()["results"]
    ]
    assert len(found) == 4
    assert all(isinstance(position, OptionPosition) for position in found)
    assert all(position.quantity == Decimal("0.0000") for position in found)


def test_a_position_reads_every_field_by_its_kind(client: Client, http: HttpMock):
    http.get(POSITIONS, json=positions_page())
    entry = positions_page()["results"][0]

    position = client.get_all_option_positions()[0]

    assert (position.id, position.option_id, position.chain_id) == (
        entry["id"],
        entry["option_id"],
        entry["chain_id"],
    )
    for name in TEXT_FIELDS:
        assert getattr(position, name) == entry[name], name
    for name in NUMBER_FIELDS:
        value = getattr(position, name)
        assert isinstance(value, Decimal), name
        assert str(value) == entry[name], name
    assert position.clearing_cost_basis == Decimal(0)
    assert position.expiration_date == datetime.date(2026, 1, 2)
    utc = datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=datetime.UTC)
    assert (position.created_at, position.updated_at) == (utc, utc)
    assert position.opened_at is None
    assert position.last_acquired_at is None
    assert position.raw == entry


def test_an_undeclared_key_is_reachable_through_raw_only(client: Client, http: HttpMock):
    entry = positions_page()["results"][0]
    entry["synthetic_extra"] = "x"
    http.get(POSITIONS, json=page(entry))

    position = client.get_all_option_positions()[0]

    assert position.raw["synthetic_extra"] == "x"
    assert not hasattr(position, "synthetic_extra")


def test_open_positions_send_nonzero_true_and_return_an_empty_list(client: Client, http: HttpMock):
    http.get(POSITIONS, json=empty_page())

    assert client.get_open_option_positions() == []
    assert queries(http)[1] == [("nonzero", "true"), ("account_numbers", CAPTURED)]
    assert urls(http) == [ACCOUNTS, POSITIONS]


def test_an_open_non_zero_position_is_a_model(client: Client, http: HttpMock):
    http.get(POSITIONS, json=page(nonzero_position()))

    found = client.get_open_option_positions()

    assert len(found) == 1
    assert isinstance(found[0], OptionPosition)
    assert found[0].quantity == Decimal("1.0000")
    assert found[0].raw == nonzero_position()


@pytest.mark.parametrize("name", READS)
def test_two_pages_return_every_entry_in_page_order(name: str, client: Client, http: HttpMock):
    first, *rest = positions_page()["results"]
    http.get(POSITIONS, query=OPEN_QUERY[name], json=page(first, link=PAGE_2))
    http.get(PAGE_2, json=page(*rest))

    found = READS[name](client)

    assert [position.raw for position in found] == [first, *rest]
    assert sent(http) == [
        LISTING_REQUEST,
        ("GET", POSITIONS, OPEN_QUERY[name]),
        ("GET", POSITIONS, {"cursor": "p2"}),
    ]


@pytest.mark.parametrize("name", READS)
def test_a_failed_second_page_raises_and_returns_nothing(name: str, client: Client, http: HttpMock):
    http.get(POSITIONS, query=OPEN_QUERY[name], json=page(nonzero_position(), link=PAGE_2))
    http.get(PAGE_2, status=500, json={"detail": "x"})

    with pytest.raises(RequestRefusedError) as raised:
        READS[name](client)

    assert raised.value.status == 500
    assert len(http.calls) == 3


@pytest.mark.parametrize("name", READS)
def test_a_second_page_without_results_raises(name: str, client: Client, http: HttpMock):
    http.get(POSITIONS, query=OPEN_QUERY[name], json=page(nonzero_position(), link=PAGE_2))
    http.get(PAGE_2, json={"next": None})

    with pytest.raises(UnexpectedResponseError):
        READS[name](client)


@pytest.mark.parametrize("name", READS)
def test_an_unreadable_quantity_names_the_model_and_field(
    name: str, client: Client, http: HttpMock
):
    entry = nonzero_position()
    entry["quantity"] = "abc"
    http.get(POSITIONS, json=page(entry))

    with pytest.raises(UnreadableFieldError, match=r"OptionPosition\.quantity"):
        READS[name](client)


def test_a_repeated_read_sends_new_requests(client: Client, http: HttpMock):
    http.get(POSITIONS, json=positions_page())

    client.get_all_option_positions()
    client.get_all_option_positions()

    assert len(http.calls) == 4
