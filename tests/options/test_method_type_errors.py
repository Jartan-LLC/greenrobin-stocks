"""Every argument refusal of the option methods that run the lookups' checks names the method.

The public methods in ``METHODS`` run their argument checks through one boundary: each
refusal, of a symbol, a day, a strike, an option type, a required filter, a profit keyword or a
historicals argument, raises the class its rule raises alone, with the rule's own message led
by the method, as ``name(): ``, and before any request. Each case's expected class and message
come from calling that rule with the same value, so the test holds the lead, not the rules'
wording. Methods outside ``METHODS``, and Python's own unknown-keyword message, keep their
messages unled.
"""

import datetime
import re
from collections.abc import Callable
from typing import Any

import pytest

from greenrobin_stocks import Client
from greenrobin_stocks._inputs.numeric_input import check_number
from greenrobin_stocks._inputs.time_input import check_day
from greenrobin_stocks._market_data import (
    check_historicals_arguments,
    normalize_symbol,
    normalize_symbols,
)
from greenrobin_stocks._options._lookups import check_filters, refuse_none
from greenrobin_stocks._options._positions.history import HISTORICALS_RULE
from greenrobin_stocks._options._quotes.profitability import check_profitability
from tests.conftest import HttpMock

pytestmark = pytest.mark.unit

DATE = "2026-01-02"
STRIKE = "122.5555"
A_DATETIME = datetime.datetime(2026, 1, 2, tzinfo=datetime.UTC)
HISTORICALS = {"interval": "hour", "span": "week", "bounds": "regular"}

# Each method's valid call: its symbol argument, then the arguments every other case keeps.
VALID: dict[str, dict[str, Any]] = {
    "find_tradable_options": {"symbol": "AAPL"},
    "get_option_instrument_data": {
        "symbol": "AAPL",
        "expiration_date": DATE,
        "strike_price": STRIKE,
        "option_type": "call",
    },
    "get_option_market_data": {
        "input_symbols": "AAPL",
        "expiration_date": DATE,
        "strike_price": STRIKE,
        "option_type": "call",
    },
    "get_option_historicals": {
        "symbol": "AAPL",
        "expiration_date": DATE,
        "strike_price": STRIKE,
        "option_type": "call",
    },
    "find_options_by_expiration": {"input_symbols": "AAPL", "expiration_date": DATE},
    "find_options_by_strike": {"input_symbols": "AAPL", "strike_price": STRIKE},
    "find_options_by_expiration_and_strike": {
        "input_symbols": "AAPL",
        "expiration_date": DATE,
        "strike_price": STRIKE,
    },
    "find_options_by_specific_profitability": {"input_symbols": "AAPL"},
}
METHODS = tuple(VALID)
TAKES_A_DAY = tuple(m for m in METHODS if m != "find_options_by_strike")
TAKES_A_STRIKE = tuple(m for m in METHODS if m != "find_options_by_expiration")
PROFITABILITY = "find_options_by_specific_profitability"
HISTORY = "get_option_historicals"


def _symbol_rule(method: str) -> Callable[[object], object]:
    return normalize_symbol if "symbol" in VALID[method] else normalize_symbols


def _symbol_name(method: str) -> str:
    return "symbol" if "symbol" in VALID[method] else "input_symbols"


def _case(method: str, changed: dict[str, Any], rule: Callable[[], object], case: str) -> Any:
    return pytest.param(method, changed, rule, id=f"{method}-{case}")


def _cases() -> list[Any]:
    cases: list[Any] = []
    for method in METHODS:
        name = _symbol_name(method)
        for case, value in (("blank", "  "), ("comma", "A,B"), ("int", 5)):
            rule = _symbol_rule(method)
            cases.append(
                _case(method, {name: value}, lambda r=rule, v=value: r(v), f"symbol-{case}")
            )
        for case, value in (("int", 5), ("both", "both")):
            cases.append(
                _case(
                    method,
                    {"option_type": value},
                    lambda v=value: check_filters(option_type=v),
                    f"option-type-{case}",
                )
            )
    for method in TAKES_A_DAY:
        for case, value in (("malformed", "x"), ("datetime", A_DATETIME)):
            cases.append(
                _case(
                    method,
                    {"expiration_date": value},
                    lambda v=value: check_day(v, "expiration_date"),
                    f"day-{case}",
                )
            )
    for method in TAKES_A_STRIKE:
        for case, value in (("float", 1.5), ("not-a-number", "abc")):
            cases.append(
                _case(
                    method,
                    {"strike_price": value},
                    lambda v=value: check_number(v, "strike_price"),
                    f"strike-{case}",
                )
            )
    for method, argument in (
        ("find_options_by_expiration", "expiration_date"),
        ("find_options_by_strike", "strike_price"),
        ("find_options_by_expiration_and_strike", "expiration_date"),
        ("find_options_by_expiration_and_strike", "strike_price"),
    ):
        cases.append(
            _case(
                method,
                {argument: None},
                lambda a=argument: refuse_none(None, a),
                f"{argument}-none",
            )
        )
    for case, keywords in (
        ("type-profit-int", {"type_profit": 5}),
        ("type-profit-other", {"type_profit": "chance_of_loss"}),
        ("floor-above-ceiling", {"profit_floor": "0.9", "profit_ceiling": "0.1"}),
        ("float-bound", {"profit_floor": 0.5}),
    ):
        cases.append(
            _case(PROFITABILITY, keywords, lambda k=keywords: check_profitability(k), case)
        )
    for case, changed in (
        ("interval-int", {"interval": 5}),
        ("interval-other", {"interval": "fortnight"}),
        ("span-int", {"span": 5}),
        ("span-other", {"span": "decade"}),
        ("bounds-int", {"bounds": 5}),
        ("bounds-other", {"bounds": "overnight"}),
        ("trading-beyond-a-day", {"bounds": "trading", "span": "week"}),
    ):
        arguments = {**HISTORICALS, **changed}
        cases.append(
            _case(
                HISTORY,
                changed,
                lambda a=arguments: check_historicals_arguments(
                    a["interval"], a["span"], a["bounds"], HISTORICALS_RULE
                ),
                case,
            )
        )
    return cases


def _refusal(rule: Callable[[], object]) -> TypeError | ValueError:
    try:
        rule()
    except (TypeError, ValueError) as error:
        return error
    raise AssertionError("the rule accepted the value")


def _call(client: Client, method: str, changed: dict[str, Any]) -> None:
    arguments = {**VALID[method], **changed}
    name = _symbol_name(method)
    getattr(client, method)(arguments.pop(name), **arguments)


@pytest.mark.parametrize(("method", "changed", "rule"), _cases())
def test_each_argument_refusal_leads_with_the_method(
    client: Client,
    http: HttpMock,
    method: str,
    changed: dict[str, Any],
    rule: Callable[[], object],
):
    expected = _refusal(rule)

    with pytest.raises((TypeError, ValueError)) as raised:
        _call(client, method, changed)

    assert type(raised.value) is type(expected)
    assert str(raised.value) == f"{method}(): {expected}"
    assert http.calls == []


def test_get_chains_keeps_its_symbol_refusal_unled(client: Client, http: HttpMock):
    expected = _refusal(lambda: normalize_symbol("  "))

    with pytest.raises(ValueError, match=f"^{re.escape(str(expected))}$"):
        client.get_chains("  ")
    assert http.calls == []


def test_an_unknown_profitability_keyword_keeps_pythons_message(client: Client, http: HttpMock):
    with pytest.raises(TypeError) as raised:
        getattr(client, PROFITABILITY)("AAPL", bogus=1)

    assert str(raised.value) == f"{PROFITABILITY}() got an unexpected keyword argument 'bogus'"
    assert http.calls == []
