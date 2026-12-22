"""Each argument value an option order checks is checked once, and no order searches twice.

A counting wrapper of ``check_day``, ``check_number`` and ``check_instrument_id`` replaces every
binding of that function in a loaded ``greenrobin_stocks`` module, so a check counts whichever
module's name runs it: the order stages', the option lookups' (``_options._lookups.checks``,
``_options._lookups.by_id``) or another. A value is counted by its text, so a date checked once
as given and again as ``YYYY-MM-DD`` text, or a strike checked once as given and again as its
``Decimal``, counts twice. Every order runs through a public method on both clients.
"""

import sys
from collections import Counter
from collections.abc import Callable
from typing import Any

import pytest

from greenrobin_stocks import _options
from greenrobin_stocks._inputs.numeric_input import check_number
from greenrobin_stocks._inputs.time_input import check_day
from greenrobin_stocks._market_data import check_instrument_id
from tests.conftest import HttpMock
from tests.option_orders.placement import support as single
from tests.option_orders.spreads import support as spreads

pytestmark = pytest.mark.unit

CHECKS: tuple[Callable[..., Any], ...] = (check_day, check_number, check_instrument_id)


def bind_everywhere(
    monkeypatch: pytest.MonkeyPatch, function: object, replacement: Callable[..., Any]
) -> None:
    """Replace every binding of ``function`` in a loaded ``greenrobin_stocks`` module."""
    for name, module in list(sys.modules.items()):
        if name != "greenrobin_stocks" and not name.startswith("greenrobin_stocks."):
            continue
        for attribute, value in list(vars(module).items()):
            if value is function:
                monkeypatch.setattr(module, attribute, replacement)


@pytest.fixture
def checked(monkeypatch: pytest.MonkeyPatch) -> Counter[tuple[str, str]]:
    """Count each check's calls by the check's name and the checked value's text."""
    counts: Counter[tuple[str, str]] = Counter()

    def counting(function: Callable[..., Any]) -> Callable[..., Any]:
        def wrapper(value: object, *args: Any, **kwargs: Any) -> Any:
            counts[function.__name__, str(value)] += 1
            return function(value, *args, **kwargs)

        return wrapper

    for function in CHECKS:
        bind_everywhere(monkeypatch, function, counting(function))
    return counts


def answer_mixed_spread(http: HttpMock) -> None:
    """Answer the mixed spread: the legs' lookups, the chain, the listing and the POST.

    The chain step reads each of the chain's ``expiration_dates`` by ``check_day``; its record
    lists another day than the leg's, so the count of the leg's date is the caller's checks alone.
    """
    chain = spreads.chain_record()
    chain["expiration_dates"] = ["2026-01-09"]
    http.get(spreads.CHAIN_URL, query={}, json=chain)
    spreads.answer_instrument(http)
    spreads.answer_search(http, spreads.STRIKE)
    spreads.answer_by_id(http, spreads.SECOND_ID)
    spreads.answer_listing(http)
    spreads.answer_post(http)


def place_mixed_spread(client: Any) -> None:
    client.order_option_spread("aapl", 2, "debit", "0.35", spread=spreads.mixed_legs())


def counts(checked: Counter[tuple[str, str]], *keys: tuple[str, str]) -> list[int]:
    """How many times each check ran on each value, in the order of ``keys``."""
    return [checked[key] for key in keys]


# Each value checked once


@pytest.mark.parametrize("name", single.CONTRACT_METHODS)
def test_a_single_leg_contracts_date_and_strike_are_each_checked_once(
    client: Any, http: HttpMock, checked: Counter[tuple[str, str]], name: str
):
    single.answer_placement(http, name)

    single.call(client, name)

    assert counts(checked, ("check_day", single.EXPIRATION), ("check_number", single.STRIKE)) == [
        1,
        1,
    ]
    assert single.posted(http) == 1


@pytest.mark.parametrize("name", single.ID_METHODS)
def test_a_single_legs_option_id_is_checked_once(
    client: Any, http: HttpMock, checked: Counter[tuple[str, str]], name: str
):
    single.answer_placement(http, name)

    single.call(client, name)

    assert counts(checked, ("check_instrument_id", single.OPTION_ID)) == [1]
    assert single.posted(http) == 1


def test_a_spread_contract_legs_date_and_strike_and_an_id_legs_id_are_each_checked_once(
    client: Any, http: HttpMock, checked: Counter[tuple[str, str]]
):
    answer_mixed_spread(http)

    place_mixed_spread(client)

    assert counts(
        checked,
        ("check_day", spreads.EXPIRATION),
        ("check_number", spreads.STRIKE),
        ("check_instrument_id", spreads.SECOND_ID),
    ) == [1, 1, 1]
    assert single.posted(http) == 1


# No order reaches the lookups' own contract check or search entry


@pytest.fixture
def lookup_entries_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make ``option_for_contract`` and ``check_contract`` raise wherever they are bound."""

    def refused(*args: object, **kwargs: object) -> Any:
        msg = "an order reached a lookup entry that checks its arguments again"
        raise AssertionError(msg)

    for function in (_options.option_for_contract, _options.check_contract):
        bind_everywhere(monkeypatch, function, refused)


@pytest.mark.usefixtures("lookup_entries_refused")
@pytest.mark.parametrize("name", single.METHODS)
def test_each_single_leg_order_posts_without_the_lookups_contract_check(
    client: Any, http: HttpMock, name: str
):
    single.answer_placement(http, name)

    single.call(client, name)

    assert single.posted(http) == 1


@pytest.mark.usefixtures("lookup_entries_refused")
@pytest.mark.parametrize(
    "legs", [spreads.contract_legs, spreads.id_legs, spreads.mixed_legs], ids=lambda f: f.__name__
)
def test_each_spread_posts_without_the_lookups_contract_check(
    client: Any, http: HttpMock, legs: Callable[[], list[dict[str, object]]]
):
    spreads.answer_contract_lookups(http)
    spreads.answer_by_id(http, spreads.OPTION_ID)
    spreads.answer_by_id(http, spreads.SECOND_ID)
    spreads.answer_listing(http)
    spreads.answer_post(http)

    client.order_option_spread("aapl", 2, "debit", "0.35", spread=legs())

    assert single.posted(http) == 1
