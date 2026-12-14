"""Official-API placement takes one spec per order kind, and the increment field is a Literal.

Each kind's spec holds exactly its method's arguments, so an argument the kind doesn't take
can't be given to it: no kind string, price pairs or "not taken" sentinel remain. What a
placement checks, sends and raises is pinned by the placement and check suites.
"""

import dataclasses
import inspect
import typing

import pytest

from greenrobin_stocks import AsyncClient, Client, CryptoApiPairUnusableError
from greenrobin_stocks._crypto_trading_api import order_placement
from greenrobin_stocks._crypto_trading_api.order_errors import IncrementField
from greenrobin_stocks._crypto_trading_api.order_placement import (
    LimitSpec,
    MarketSpec,
    OrderSpec,
    StopLimitSpec,
    StopLossSpec,
)

pytestmark = pytest.mark.unit

# Each kind's spec and the placement method that builds it.
SPECS: dict[type, str] = {
    MarketSpec: "order_crypto_api_market",
    LimitSpec: "order_crypto_api_limit",
    StopLossSpec: "order_crypto_api_stop_loss",
    StopLimitSpec: "order_crypto_api_stop_limit",
}
SPEC_IDS = [spec.__name__ for spec in SPECS]
CLIENTS = [Client, AsyncClient]
INCREMENT_FIELDS = ("asset_increment", "quote_increment")


def method_parameters(client: type, method: str) -> list[str]:
    """Return the names of ``client.method``'s parameters after ``self``, in order."""
    return list(inspect.signature(getattr(client, method)).parameters)[1:]


@pytest.mark.parametrize("client", CLIENTS, ids=["sync", "async"])
@pytest.mark.parametrize(("spec", "method"), SPECS.items(), ids=SPEC_IDS)
def test_each_spec_holds_exactly_its_methods_arguments_in_order(
    spec: type, method: str, client: type
):
    fields = [field.name for field in dataclasses.fields(spec)]

    assert fields == method_parameters(client, method)


@pytest.mark.parametrize("spec", SPECS, ids=SPEC_IDS)
def test_each_spec_is_frozen_slotted_and_keyword_only(spec: type):
    fields = dataclasses.fields(spec)
    built = spec(**{field.name: None for field in fields})

    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(built, "symbol", "BTC-USD")  # noqa: B010 -- the frozen check needs a dynamic set
    assert not hasattr(built, "__dict__")
    assert all(field.kw_only for field in fields)


def test_order_spec_is_the_union_of_the_four_specs():
    assert set(typing.get_args(OrderSpec)) == set(SPECS)


@pytest.mark.parametrize(
    ("spec", "untaken"),
    [(MarketSpec, "amount_in"), (MarketSpec, "time_in_force"), (LimitSpec, "time_in_force")],
)
def test_an_argument_the_kind_doesnt_take_cant_be_given_to_its_spec(spec: type, untaken: str):
    # GIVEN the kind's own arguments, all present
    arguments: dict[str, object] = {field.name: None for field in dataclasses.fields(spec)}

    # WHEN one the kind doesn't take is added, THEN the spec refuses it
    with pytest.raises(TypeError, match=untaken):
        spec(**arguments, **{untaken: "quantity"})


def test_placement_takes_the_state_and_one_spec():
    assert list(inspect.signature(order_placement.place).parameters) == ["state", "spec"]


@pytest.mark.parametrize(
    "removed", ["_NOT_TAKEN", "_place", "_market", "_limit", "_stop_loss", "_stop_limit"]
)
def test_the_kind_string_entry_and_its_wrappers_are_gone(removed: str):
    assert not hasattr(order_placement, removed)


def test_increment_field_is_the_literal_of_the_two_increment_names():
    assert typing.get_origin(IncrementField) is typing.Literal
    assert typing.get_args(IncrementField) == INCREMENT_FIELDS


@pytest.mark.parametrize(
    "function",
    [
        CryptoApiPairUnusableError.__init__,
        order_placement._check_increment,  # pyright: ignore[reportPrivateUsage]
    ],
    ids=["error", "check_increment"],
)
def test_the_unusable_pair_field_is_typed_increment_field(function: object):
    assert typing.get_type_hints(function)["field"] == IncrementField
