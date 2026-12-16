"""A single-leg order's direction follows its side, on both clients.

No single-leg method takes ``credit_or_debit``: a buy is sent as a ``"debit"`` and a sell as a
``"credit"``, whatever the position effect. Passing the argument, by keyword or in its old
position, raises ``TypeError`` before any request. Spreads keep ``direction``, a real choice
there.
"""

import inspect
from typing import Any

import pytest

from greenrobin_stocks import AsyncClient, Client
from tests.conftest import HttpMock
from tests.option_orders.placement.support import (
    CALL_BY_NAME,
    LISTING,
    METHODS,
    answer_placement,
    lookup_requests,
    order_post,
    place,
    requests,
)

pytestmark = pytest.mark.unit

CLIENTS = [pytest.param(Client, id="Client"), pytest.param(AsyncClient, id="AsyncClient")]
SPREAD_METHODS = ("order_option_spread",)
FIXED_DIRECTION_SPREADS = ("order_option_credit_spread", "order_option_debit_spread")


def sent_direction(name: str) -> str:
    """The direction a single-leg method's side sends: a buy pays, a sell receives."""
    return "debit" if name.startswith("order_buy_") else "credit"


def parameters(cls: type, name: str) -> list[str]:
    return list(inspect.signature(getattr(cls, name)).parameters)


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", METHODS)
def test_no_single_leg_method_takes_credit_or_debit(cls: type, name: str):
    assert "credit_or_debit" not in parameters(cls, name)


@pytest.mark.parametrize("name", METHODS)
@pytest.mark.parametrize("word", ["debit", "credit"])
def test_credit_or_debit_by_keyword_raises_type_error_and_sends_nothing(
    client: Client, http: HttpMock, name: str, word: str
):
    _, leading, contract = CALL_BY_NAME[name]

    with pytest.raises(TypeError, match=r"unexpected keyword argument 'credit_or_debit'"):
        getattr(client, name)(*leading, **contract, credit_or_debit=word)

    assert http.calls == []


@pytest.mark.parametrize("name", METHODS)
def test_the_word_in_its_old_position_raises_type_error_and_sends_nothing(
    client: Client, http: HttpMock, name: str
):
    # The call as it was written while the method took the word after position_effect.
    _, (first, quantity, position_effect, *prices), contract = CALL_BY_NAME[name]
    old = (first, quantity, position_effect, sent_direction(name), *prices)

    with pytest.raises(TypeError, match=r"positional argument"):
        getattr(client, name)(*old, **contract)

    assert http.calls == []


@pytest.mark.parametrize("name", METHODS)
@pytest.mark.parametrize("position_effect", ["open", "close"])
def test_the_post_sends_the_direction_of_the_side_whatever_the_effect(
    client: Client, http: HttpMock, name: str, position_effect: str
):
    answer_placement(http, name)

    place(client, name, position_effect=position_effect)

    sent = requests(http)
    body: dict[str, Any] = sent[-1][3]
    assert sent == [*lookup_requests(name), LISTING, order_post(body)]
    assert body["direction"] == sent_direction(name)
    assert body["legs"][0]["side"] == name.split("_")[1]
    assert body["legs"][0]["position_effect"] == position_effect


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", SPREAD_METHODS)
def test_the_spread_method_keeps_its_direction_argument(cls: type, name: str):
    assert parameters(cls, name)[:5] == ["self", "symbol", "quantity", "direction", "price"]


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", FIXED_DIRECTION_SPREADS)
def test_the_named_direction_spreads_take_neither_argument(cls: type, name: str):
    assert {"direction", "credit_or_debit"}.isdisjoint(parameters(cls, name))
