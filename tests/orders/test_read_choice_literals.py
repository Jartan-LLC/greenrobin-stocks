"""Every public read's choice argument is a ``Literal`` of the values its check accepts (A-8).

A type checker reads the annotation and the check reads its tuple, so the two must hold the
same values in the same order, on both clients: a value only one of them takes is a typo the
checker misses or a call it refuses. ``get_crypto_historicals`` names its values as
``get_stock_historicals`` does. ``sign_crypto_api_request``'s ``method`` is no read choice:
it keeps ``str``, so an HTTP library's ``request.method`` passes without a cast.
"""

import inspect
import types
import typing
from collections.abc import Callable
from typing import Literal, Unpack

import pytest

from greenrobin_stocks import AsyncClient, Client
from greenrobin_stocks._accounts._history import arguments as portfolio_arguments
from greenrobin_stocks._crypto import reads as crypto_reads
from greenrobin_stocks._crypto_trading_api import order_vocabulary, reads as crypto_api_reads
from greenrobin_stocks._market_data._company import arguments as stock_arguments
from greenrobin_stocks._market_data._lookups import quotes
from greenrobin_stocks._market_data._markets import arguments as market_arguments
from greenrobin_stocks._options._lookups import checks as option_checks
from greenrobin_stocks._options._positions import history as option_history
from greenrobin_stocks._options._quotes import profitability

pytestmark = pytest.mark.unit

CLIENTS = [pytest.param(Client, id="Client"), pytest.param(AsyncClient, id="AsyncClient")]
ClientClass = type[Client] | type[AsyncClient]

STOCK = stock_arguments.HISTORICALS_RULE
CRYPTO = crypto_reads.HISTORICALS_RULE
OPTION = option_history.HISTORICALS_RULE
OPTION_TYPES = option_checks._OPTION_TYPES
OPTION_TYPE_READS = (
    "find_tradable_options",
    "find_options_by_expiration",
    "find_options_by_expiration_and_strike",
    "find_options_by_strike",
    "get_option_instrument_data",
    "get_option_market_data",
    "get_option_historicals",
)

# (method, argument, the values its check accepts, whether None is its default)
CHOICES: list[tuple[str, str, tuple[str, ...], bool]] = [
    ("get_stock_historicals", "interval", STOCK.intervals, False),
    ("get_stock_historicals", "span", STOCK.spans, False),
    ("get_stock_historicals", "bounds", STOCK.bounds, False),
    ("get_crypto_historicals", "interval", CRYPTO.intervals, False),
    ("get_crypto_historicals", "span", CRYPTO.spans, False),
    ("get_crypto_historicals", "bounds", CRYPTO.bounds, False),
    ("get_option_historicals", "interval", OPTION.intervals, False),
    ("get_option_historicals", "span", OPTION.spans, False),
    ("get_option_historicals", "bounds", OPTION.bounds, False),
    ("get_historical_portfolio", "span", portfolio_arguments.SPANS, False),
    ("get_bank_transfers", "direction", ("received",), True),
    ("get_latest_price", "price_type", quotes.PRICE_TYPES, True),
    *((name, "option_type", OPTION_TYPES, name.startswith("find_")) for name in OPTION_TYPE_READS),
    ("get_top_movers_sp500", "direction", market_arguments._DIRECTIONS, False),
    ("get_all_crypto_api_orders", "side", order_vocabulary.SIDES, True),
    ("get_all_crypto_api_orders", "order_type", order_vocabulary.ORDER_TYPES, True),
    ("get_all_crypto_api_orders", "state", order_vocabulary.ORDER_STATES, True),
    ("get_crypto_api_estimated_price", "side", crypto_api_reads.ESTIMATE_SIDES, False),
]
# The profitability finder's choices, keys of the TypedDict its **options unpacks.
KEYWORD_CHOICES: list[tuple[str, tuple[str, ...], bool]] = [
    ("type_profit", tuple(profitability._CHANCES), False),
    ("option_type", OPTION_TYPES, True),
]


def _literal_values(annotation: object, *, optional: bool) -> tuple[object, ...]:
    """The values of the one ``Literal`` ``annotation`` is, ``| None`` exactly when ``optional``."""
    is_union = typing.get_origin(annotation) in (typing.Union, types.UnionType)
    members = typing.get_args(annotation) if is_union else (annotation,)
    choices = [member for member in members if member is not types.NoneType]
    assert (len(choices) < len(members)) == optional, annotation
    assert len(choices) == 1, annotation
    assert typing.get_origin(choices[0]) is Literal, annotation
    return typing.get_args(choices[0])


@pytest.mark.parametrize("client", CLIENTS)
@pytest.mark.parametrize(
    ("method", "argument", "accepted", "optional"),
    [
        pytest.param(method, argument, accepted, optional, id=f"{method}-{argument}")
        for method, argument, accepted, optional in CHOICES
    ],
)
def test_each_read_choice_is_a_literal_of_the_values_its_check_accepts(
    client: ClientClass, method: str, argument: str, accepted: tuple[str, ...], optional: bool
):
    read: Callable[..., object] = getattr(client, method)
    default = inspect.signature(read).parameters[argument].default

    annotation = typing.get_type_hints(read)[argument]

    assert _literal_values(annotation, optional=optional) == accepted
    assert (default is None) == optional


@pytest.mark.parametrize("client", CLIENTS)
@pytest.mark.parametrize(
    ("key", "accepted", "optional"),
    [pytest.param(key, accepted, optional, id=key) for key, accepted, optional in KEYWORD_CHOICES],
)
def test_each_profitability_choice_key_is_a_literal_of_the_values_its_check_accepts(
    client: ClientClass, key: str, accepted: tuple[str, ...], optional: bool
):
    unpacked = typing.get_type_hints(client.find_options_by_specific_profitability)["options"]
    assert typing.get_origin(unpacked) is Unpack

    annotation = typing.get_type_hints(typing.get_args(unpacked)[0])[key]

    assert _literal_values(annotation, optional=optional) == accepted


@pytest.mark.parametrize("client", CLIENTS)
def test_crypto_historicals_take_literals_as_the_stock_historicals_do(client: ClientClass):
    stock = typing.get_type_hints(client.get_stock_historicals)
    crypto = typing.get_type_hints(client.get_crypto_historicals)

    for argument in ("interval", "span", "bounds"):
        assert typing.get_origin(stock[argument]) is Literal
        assert typing.get_origin(crypto[argument]) is Literal
    assert typing.get_args(crypto["interval"]) == (
        "minute",
        "15second",
        "5minute",
        "10minute",
        "hour",
        "day",
        "week",
    )


@pytest.mark.parametrize("client", CLIENTS)
def test_sign_crypto_api_request_method_stays_str(client: ClientClass):
    assert typing.get_type_hints(client.sign_crypto_api_request)["method"] is str
