"""The single-leg order signatures and the convention.

The table below holds the expected signatures, written out. The convention checker runs on each
method; the whole-surface test checks every client method unedited. Placement's own
mixins define exactly the table's ``order_*`` methods (the check is on
placement's members, never on a client's whole list).
"""

import datetime
import inspect
import typing
from decimal import Decimal

import pytest

from greenrobin_stocks import AsyncClient, Client, OptionOrder
from greenrobin_stocks._option_orders._placement import methods
from tests.conftest import HttpMock
from tests.convention import assert_follows_convention
from tests.option_orders.placement.support import (
    CALL_BY_NAME,
    CONTRACT_METHODS,
    EXPIRATION,
    METHODS,
    STRIKE,
    SYMBOL,
)

pytestmark = pytest.mark.unit

POSITIONAL = inspect.Parameter.POSITIONAL_OR_KEYWORD
KEYWORD = inspect.Parameter.KEYWORD_ONLY
EMPTY = inspect.Parameter.empty

Row = tuple[str, object, object]


def leading(*names: str) -> list[Row]:
    return [(name, POSITIONAL, EMPTY) for name in names]


def contract() -> list[Row]:
    return [
        ("expiration_date", KEYWORD, EMPTY),
        ("strike", KEYWORD, EMPTY),
        ("option_type", KEYWORD, EMPTY),
    ]


def tail(time_in_force: str) -> list[Row]:
    return [
        ("account_number", KEYWORD, None),
        ("time_in_force", KEYWORD, time_in_force),
        ("ref_id", KEYWORD, None),
    ]


CHOICES = ("quantity", "position_effect")
LIMIT = [*leading("symbol", *CHOICES, "price"), *contract(), *tail("gfd")]
STOP_LIMIT = [
    *leading("symbol", *CHOICES, "limit_price", "stop_price"),
    *contract(),
    *tail("gfd"),
]
MARKET = [*leading("symbol", *CHOICES), *contract(), *tail("gfd")]
LIMIT_BY_ID = [*leading("option_id", *CHOICES, "price"), *tail("gfd")]
STOP_LIMIT_BY_ID = [*leading("option_id", *CHOICES, "limit_price", "stop_price"), *tail("gfd")]
MARKET_BY_ID = [*leading("option_id", *CHOICES), *tail("gfd")]

SIGNATURES: dict[str, list[Row]] = {
    "order_buy_option_limit": LIMIT,
    "order_sell_option_limit": LIMIT,
    "order_buy_option_stop_limit": STOP_LIMIT,
    "order_sell_option_stop_limit": STOP_LIMIT,
    "order_buy_option_market": MARKET,
    "order_sell_option_market": MARKET,
    "order_buy_option_limit_by_id": LIMIT_BY_ID,
    "order_sell_option_limit_by_id": LIMIT_BY_ID,
    "order_buy_option_stop_limit_by_id": STOP_LIMIT_BY_ID,
    "order_sell_option_stop_limit_by_id": STOP_LIMIT_BY_ID,
    "order_buy_option_market_by_id": MARKET_BY_ID,
    "order_sell_option_market_by_id": MARKET_BY_ID,
}

NUMBER = Decimal | str | int
NUMBER_PARAMETERS = {"quantity", "price", "limit_price", "stop_price", "strike"}
DAY = str | datetime.date
STR_PARAMETERS = {
    "symbol",
    "option_id",
    "position_effect",
    "option_type",
    "time_in_force",
}
CLIENTS = [pytest.param(Client, id="Client"), pytest.param(AsyncClient, id="AsyncClient")]
MIXINS = [
    pytest.param(methods.SyncMethods, id="SyncMethods"),
    pytest.param(methods.AsyncMethods, id="AsyncMethods"),
]


def described(method: object) -> list[Row]:
    parameters = list(inspect.signature(method).parameters.values())[1:]  # pyright: ignore[reportArgumentType]
    return [(p.name, p.kind, p.default) for p in parameters]


def test_the_table_covers_the_twelve_methods_of_the_calls():
    assert sorted(SIGNATURES) == sorted(METHODS)
    assert len(SIGNATURES) == 12


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", sorted(SIGNATURES))
def test_each_method_has_the_signature_of_the_table_on_both_clients(cls: type, name: str):
    assert described(getattr(cls, name)) == SIGNATURES[name]


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", sorted(SIGNATURES))
def test_each_methods_annotations_are_the_contracts_types(cls: type, name: str):
    hints = typing.get_type_hints(getattr(cls, name))

    assert hints.pop("return") is OptionOrder
    assert hints.pop("account_number") == (str | None)
    assert hints.pop("ref_id") == (str | None)
    for parameter, hint in hints.items():
        if parameter in NUMBER_PARAMETERS:
            assert hint == NUMBER, parameter
        elif parameter == "expiration_date":
            assert hint == DAY, parameter
        else:
            assert parameter in STR_PARAMETERS, parameter
            assert hint is str, parameter


@pytest.mark.parametrize("name", sorted(SIGNATURES))
def test_each_async_twin_is_a_coroutine_and_the_sync_one_isnt(name: str):
    assert inspect.iscoroutinefunction(getattr(AsyncClient, name))
    assert not inspect.iscoroutinefunction(getattr(Client, name))


@pytest.mark.parametrize("mixin", MIXINS)
def test_placements_own_order_methods_are_exactly_the_twelve(mixin: type):
    own = {
        name for name, value in vars(mixin).items() if name.startswith("order_") and callable(value)
    }

    assert own == set(SIGNATURES)


@pytest.mark.parametrize(
    ("cls", "mixin"),
    [
        pytest.param(Client, methods.SyncMethods, id="Client"),
        pytest.param(AsyncClient, methods.AsyncMethods, id="AsyncClient"),
    ],
)
@pytest.mark.parametrize("name", sorted(SIGNATURES))
def test_each_client_method_is_placements(cls: type, mixin: type, name: str):
    assert getattr(cls, name) is vars(mixin)[name]


@pytest.mark.parametrize("mixin", MIXINS)
@pytest.mark.parametrize("name", sorted(SIGNATURES))
def test_each_method_follows_the_convention(mixin: type, name: str):
    assert_follows_convention(getattr(mixin, name))


# The 3.4.16 call shapes fail before any request


@pytest.mark.parametrize("name", CONTRACT_METHODS)
def test_leaving_out_option_type_raises_type_error_and_sends_nothing(
    client: Client, http: HttpMock, name: str
):
    _, leading_arguments, _ = CALL_BY_NAME[name]

    with pytest.raises(TypeError, match="option_type"):
        getattr(client, name)(*leading_arguments, expiration_date=EXPIRATION, strike=STRIKE)

    assert http.calls == []


@pytest.mark.parametrize("name", METHODS)
def test_jsonify_raises_type_error_and_sends_nothing(client: Client, http: HttpMock, name: str):
    _, leading_arguments, keywords = CALL_BY_NAME[name]

    with pytest.raises(TypeError, match="jsonify"):
        getattr(client, name)(*leading_arguments, **keywords, jsonify=True)

    assert http.calls == []


@pytest.mark.parametrize("name", METHODS)
def test_each_option_passed_by_position_raises_type_error_and_sends_nothing(
    client: Client, http: HttpMock, name: str
):
    _, leading_arguments, keywords = CALL_BY_NAME[name]
    options = [*keywords.values(), None, "gtc"]

    for count in range(1, len(options) + 1):
        with pytest.raises(TypeError, match="positional argument"):
            getattr(client, name)(*leading_arguments, *options[:count])

    assert http.calls == []


def test_the_3_4_16_limit_shape_is_refused_and_sends_nothing(client: Client, http: HttpMock):
    # 3.4.16: (position_effect, credit_or_debit, price, symbol, *, quantity, ...).
    with pytest.raises(TypeError, match="positional argument"):
        client.order_buy_option_limit(
            "open",
            "debit",
            "0.35",
            SYMBOL,
            "0.35",  # pyright: ignore[reportCallIssue] -- the refused 3.4.16 shape
            expiration_date=EXPIRATION,
            strike=STRIKE,
            option_type="call",
        )

    assert http.calls == []


def test_quantity_left_to_a_keyword_as_in_3_4_16_raises_type_error_and_sends_nothing(
    client: Client, http: HttpMock
):
    with pytest.raises(TypeError, match="quantity"):
        client.order_buy_option_limit(  # pyright: ignore[reportCallIssue]
            SYMBOL,
            position_effect="open",
            price="0.35",
            expiration_date=EXPIRATION,
            strike=STRIKE,
            option_type="call",
        )

    assert http.calls == []
