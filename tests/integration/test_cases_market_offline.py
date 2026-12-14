"""In-process checks of the market-data and options case modules, on a stand-in client.

Each case runs against ``create_autospec(Client, instance=True)``, which refuses an
argument the real signature doesn't take, with synthetic source values whose fields
differ from the modules' constants and whose second item differs from the first.
"""

import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from unittest.mock import create_autospec

import pytest

from greenrobin_stocks import Client, OptionChain, OptionInstrument, StockInstrument, UnknownSymbol
from greenrobin_stocks._models.model import build
from tests.integration.cases import given, market_data, options
from tests.integration.registry import CaseContext, ReadCase

pytestmark = pytest.mark.unit

_MODULES = (market_data, options)
_CASES = [case for module in _MODULES for case in module.CASES]

_STOCK_ID = "11111111-1111-4111-8111-111111111111"
_STOCK_URL = f"https://api.robinhood.com/instruments/{_STOCK_ID}/"
_OPTION_ID = "33333333-3333-4333-8333-333333333333"

_INSTRUMENT = build(StockInstrument, {"id": _STOCK_ID, "url": _STOCK_URL})
_OTHER_INSTRUMENT = build(
    StockInstrument,
    {
        "id": "44444444-4444-4444-8444-444444444444",
        "url": "https://api.robinhood.com/instruments/44444444-4444-4444-8444-444444444444/",
    },
)
_CHAIN = build(
    OptionChain,
    {
        "id": "22222222-2222-4222-8222-222222222222",
        "expiration_dates": ["2031-01-17", "2031-02-21"],
    },
)
_OPTION = build(
    OptionInstrument,
    {
        "id": _OPTION_ID,
        "chain_symbol": "XYZQ",
        "expiration_date": "2031-03-21",
        "strike_price": "12.5000",
        "type": "put",
    },
)
_OTHER_OPTION = build(
    OptionInstrument,
    {
        "id": "55555555-5555-4555-8555-555555555555",
        "chain_symbol": "QQQX",
        "expiration_date": "2031-04-18",
        "strike_price": "99.0000",
        "type": "call",
    },
)

_SOURCES: dict[str, object] = {
    "get_instruments_by_symbols": [_INSTRUMENT, _OTHER_INSTRUMENT],
    "get_chains": _CHAIN,
    "find_tradable_options": [_OPTION, _OTHER_OPTION],
}

# A source value of another shape than the one each source returns.
_WRONG_SOURCES: dict[str, object] = {
    "get_instruments_by_symbols": [UnknownSymbol("AAPL")],
    "get_chains": [_CHAIN],
    "find_tradable_options": [_INSTRUMENT],
}

_TODAY = object()
_CONTRACT = ("XYZQ", "2031-03-21", Decimal("12.5000"), "put")

# Each case's expected call, written out by hand: positional arguments, then keywords.
_EXPECTED: dict[str, tuple[tuple[object, ...], dict[str, object]]] = {
    "get_markets": ((), {}),
    "get_market_hours": (("XNYS", _TODAY), {}),
    "get_market_today_hours": (("XNYS",), {}),
    "get_market_next_open_hours": (("XNYS",), {}),
    "get_market_next_open_hours_after_date": (("XNYS", _TODAY), {}),
    "get_top_movers_sp500": (("up",), {}),
    "find_instrument_data": (("Apple",), {}),
    "get_instruments_by_symbols": (("AAPL",), {}),
    "get_instrument_by_url": ((_STOCK_URL,), {}),
    "get_name_by_url": ((_STOCK_URL,), {}),
    "get_symbol_by_url": ((_STOCK_URL,), {}),
    "get_stock_quote_by_id": ((_STOCK_ID,), {}),
    "get_pricebook_by_id": ((_STOCK_ID,), {}),
    "get_quotes": (("AAPL",), {}),
    "get_latest_price": (("AAPL",), {}),
    "get_fundamentals": (("AAPL",), {}),
    "get_stock_historicals": (("AAPL",), {}),
    "get_stock_quote_by_symbol": (("AAPL",), {}),
    "get_pricebook_by_symbol": (("AAPL",), {}),
    "get_name_by_symbol": (("AAPL",), {}),
    "get_earnings": (("AAPL",), {}),
    "get_events": (("AAPL",), {}),
    "get_news": (("AAPL",), {}),
    "get_ratings": (("AAPL",), {}),
    "get_splits": (("AAPL",), {}),
    "get_chains": (("AAPL",), {}),
    "find_tradable_options": (("AAPL",), {"expiration_date": "2031-01-17"}),
    "get_option_instrument_data_by_id": ((_OPTION_ID,), {}),
    "get_option_market_data_by_id": ((_OPTION_ID,), {}),
    "get_option_instrument_data": (_CONTRACT, {}),
    "get_option_market_data": (_CONTRACT, {}),
    "get_option_historicals": (_CONTRACT, {}),
    "find_options_by_expiration": (("XYZQ", "2031-03-21"), {"option_type": "put"}),
    "find_options_by_strike": (("XYZQ", Decimal("12.5000")), {"option_type": "put"}),
    "find_options_by_expiration_and_strike": (
        ("XYZQ", "2031-03-21", Decimal("12.5000")),
        {"option_type": "put"},
    ),
    "find_options_by_specific_profitability": (
        ("XYZQ",),
        {"expiration_date": "2031-03-21", "strike_price": Decimal("12.5000"), "option_type": "put"},
    ),
    "get_aggregate_positions": ((), {}),
    "get_aggregate_open_positions": ((), {}),
    "get_all_option_positions": ((), {}),
    "get_open_option_positions": ((), {}),
}


def _local_today() -> str:
    return datetime.datetime.now(datetime.UTC).astimezone().date().isoformat()


def _stand_in() -> Any:
    return create_autospec(Client, instance=True)


def _method(case: ReadCase) -> str:
    return case.method


def _context(client: Any, source_value: object, tmp_path: Path) -> CaseContext:
    return CaseContext(client=client, source_value=source_value, tmp_dir=tmp_path)


@pytest.mark.parametrize("case", _CASES, ids=_method)
def test_case_calls_exactly_its_method_once_with_the_planned_arguments(
    case: ReadCase, tmp_path: Path
) -> None:
    # GIVEN a stand-in client and, for a sourced case, its source's synthetic value
    client = _stand_in()
    source_value = _SOURCES[case.source] if case.source is not None else None

    # WHEN the case is called
    before = _local_today()
    value = case.call(_context(client, source_value, tmp_path))
    after = _local_today()

    # THEN it called its own method once, with the planned arguments, and returned its value
    args, kwargs = _EXPECTED[case.method]
    allowed = [tuple(day if a is _TODAY else a for a in args) for day in (before, after)]
    assert len(client.method_calls) == 1
    name, sent_args, sent_kwargs = client.method_calls[0]
    assert name == case.method
    assert sent_args in allowed
    assert sent_kwargs == kwargs
    assert value is getattr(client, case.method).return_value


_SOURCED = [case for case in _CASES if case.source is not None]


@pytest.mark.parametrize("case", _SOURCED, ids=_method)
def test_sourced_case_refuses_a_source_value_of_another_shape(
    case: ReadCase, tmp_path: Path
) -> None:
    # GIVEN a source value whose first item isn't the source's model
    client = _stand_in()
    assert case.source is not None
    wrong = _WRONG_SOURCES[case.source]

    # WHEN / THEN the case raises TypeError and sends nothing
    with pytest.raises(TypeError, match="the source"):
        case.call(_context(client, wrong, tmp_path))
    assert client.method_calls == []


def test_tradable_options_refuse_a_chain_without_an_expiration_date(tmp_path: Path) -> None:
    # GIVEN a chain that lists no expiration date, which would widen the search to the chain
    client = _stand_in()
    chain = build(OptionChain, {"id": "22222222-2222-4222-8222-222222222222"})
    case = next(c for c in options.CASES if c.method == "find_tradable_options")

    # WHEN / THEN the case raises TypeError and sends nothing
    with pytest.raises(TypeError, match="no expiration date"):
        case.call(_context(client, chain, tmp_path))
    assert client.method_calls == []


def test_an_absent_field_of_the_source_is_refused_before_the_method(tmp_path: Path) -> None:
    # GIVEN a first option with only its id, so its contract fields are absent
    client = _stand_in()
    bare = build(OptionInstrument, {"id": _OPTION_ID})
    case = next(c for c in options.CASES if c.method == "get_option_historicals")

    # WHEN / THEN the case raises TypeError and sends nothing
    with pytest.raises(TypeError, match="the source"):
        case.call(_context(client, [bare], tmp_path))
    assert client.method_calls == []


def test_profitability_refuses_an_option_without_an_expiration_date(tmp_path: Path) -> None:
    # GIVEN a first option lacking only its expiration date, which as None would drop the
    # method's expiration filter and widen the read to every expiration
    client = _stand_in()
    option = build(
        OptionInstrument,
        {"id": _OPTION_ID, "chain_symbol": "XYZQ", "strike_price": "12.5000", "type": "put"},
    )
    case = next(c for c in options.CASES if c.method == "find_options_by_specific_profitability")

    # WHEN / THEN the case raises TypeError and sends nothing
    with pytest.raises(TypeError, match="the source"):
        case.call(_context(client, [option], tmp_path))
    assert client.method_calls == []


def test_given_refuses_none() -> None:
    with pytest.raises(TypeError, match="the source"):
        given(None)


@pytest.mark.parametrize("value", [0, "", Decimal("12.5000"), "XYZQ", [None]], ids=repr)
def test_given_returns_any_other_value_as_the_same_object(value: object) -> None:
    assert given(value) is value


@pytest.mark.parametrize("module", _MODULES, ids=lambda m: m.__name__)
def test_every_declared_method_is_a_public_client_method(module: Any) -> None:
    declared = [c.method for c in module.CASES] + [e.method for e in module.NEVER_CALL]
    for method in declared:
        assert not method.startswith("_"), method
        assert callable(getattr(Client, method, None)), method


@pytest.mark.parametrize("module", _MODULES, ids=lambda m: m.__name__)
def test_every_source_is_a_case_of_the_same_module(module: Any) -> None:
    own = {c.method for c in module.CASES}
    for case in module.CASES:
        assert case.source is None or case.source in own, case.method
