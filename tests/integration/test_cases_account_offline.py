"""In-process checks of the accounts, stock-order and option-order case modules.

Each case runs on an autospec stand-in for ``Client``, which records its calls and checks
their arguments against the real signatures, so nothing is sent and nothing is logged in.
The checks name only these modules' cases and entries.
"""

from types import ModuleType
from typing import Any
from unittest.mock import call, create_autospec

import pytest

from greenrobin_stocks import (
    Client,
    Dividend,
    OptionOrder,
    PortfolioHistoricalSeries,
    StockHolding,
    StockOrder,
)
from greenrobin_stocks._accounts._history.models import series_from_answer
from greenrobin_stocks._models.model import build
from tests.integration.cases import accounts, option_orders, stock_orders
from tests.integration.registry import CaseContext, Kind, NeverCall, Noted, ReadCase, Registry

pytestmark = pytest.mark.unit

_MODULES = (accounts, stock_orders, option_orders)

_OWN_CASES = [(module, case) for module in _MODULES for case in module.CASES]
_OWN_ENTRIES = [(module, entry) for module in _MODULES for entry in module.NEVER_CALL]

_ORDER_A = "0a1b2c3d-0000-4000-8000-00000000000a"
_ORDER_B = "0a1b2c3d-0000-4000-8000-00000000000b"
_INSTRUMENT_A = "https://api.robinhood.com/instruments/aaaa0000-0000-4000-8000-000000000001/"
_INSTRUMENT_B = "https://api.robinhood.com/instruments/bbbb0000-0000-4000-8000-000000000002/"

# Two items each, so a case that took any item but the first would fail.
_DIVIDENDS = [
    build(Dividend, {"instrument": _INSTRUMENT_A}),
    build(Dividend, {"instrument": _INSTRUMENT_B}),
]
_STOCK_ORDERS = [build(StockOrder, {"id": _ORDER_A}), build(StockOrder, {"id": _ORDER_B})]
_ORDER_C = "0a1b2c3d-0000-4000-8000-00000000000c"
_ORDER_D = "0a1b2c3d-0000-4000-8000-00000000000d"
_ACCOUNT_C = "900000003"


def _sell(order_id: str, account: str = "900000001", **selection: str | None) -> StockOrder:
    """A filled sell's record: its id, its account's URL, and its lot selection if given."""
    account_url = f"https://api.robinhood.com/accounts/{account}/"
    return build(StockOrder, {"id": order_id, "account": account_url, **selection})


# A first-in-first-out sell, one with no selection, one without the key, then two whose lots
# were chosen: the cases must take the first of those two, in its own account.
_SELLS = [
    _sell(_ORDER_A, tax_lot_selection_type="fifo"),
    _sell(_ORDER_B, tax_lot_selection_type=None),
    _sell(_ORDER_D),
    _sell(_ORDER_C, _ACCOUNT_C, tax_lot_selection_type="custom"),
    _sell(_ORDER_A, tax_lot_selection_type="custom"),
]


_HOLDING_ID = "aaaa0000-0000-4000-8000-000000000001"


def _holding(symbol: str | None, state: str, price: str | None, account: str) -> StockHolding:
    """A holding's record, keyed as ``build_holdings`` keys it."""
    record = {"instrument_state": state, "account_number": account, "id": _HOLDING_ID}
    if symbol is not None:
        record["symbol"] = symbol
    if price is not None:
        record["price"] = price
    return build(StockHolding, record)


# An inactive holding, an unpriced one and one without a symbol, then two the case may read:
# it must take the first of those two, in its own account.
_HOLDINGS = {
    "ZZQI": _holding("ZZQI", "inactive", "1.00", "900000001"),
    "ZZQU": _holding("ZZQU", "active", None, "900000001"),
    _HOLDING_ID: _holding(None, "active", "1.00", "900000001"),
    "ZZQA": _holding("ZZQA", "active", "2.00", "900000002"),
    "ZZQB": _holding("ZZQB", "active", "3.00", "900000001"),
}
_OPTION_ORDERS = [build(OptionOrder, {"id": _ORDER_A}), build(OptionOrder, {"id": _ORDER_B})]

# method -> (its source, the source's value, the one call the case must make)
_SOURCED: dict[str, tuple[str, object, Any]] = {
    "get_tax_lots": (
        "build_holdings",
        _HOLDINGS,
        call.get_tax_lots("ZZQA", account_number="900000002"),
    ),
    "get_dividends_by_instrument": (
        "get_dividends",
        _DIVIDENDS,
        call.get_dividends_by_instrument(_INSTRUMENT_A, _DIVIDENDS),
    ),
    "get_closed_tax_lots": (
        "find_stock_orders",
        _SELLS,
        call.get_closed_tax_lots(_ORDER_C, account_number=_ACCOUNT_C),
    ),
    "get_selected_tax_lots": (
        "find_stock_orders",
        _SELLS,
        call.get_selected_tax_lots(_ORDER_C, account_number=_ACCOUNT_C),
    ),
    "get_stock_order_info": (
        "get_all_stock_orders",
        _STOCK_ORDERS,
        call.get_stock_order_info(_ORDER_A),
    ),
    "get_option_order_info": (
        "get_all_option_orders",
        _OPTION_ORDERS,
        call.get_option_order_info(_ORDER_A),
    ),
}

# The unsourced cases whose call passes arguments; every other one passes none.
_ARGUMENTS: dict[str, Any] = {
    "find_stock_orders": call.find_stock_orders(side="sell", state="filled"),
}

# The one source that crosses modules: the tax-lot reads of a filled sell order.
_CROSS_MODULE = {
    ("get_closed_tax_lots", "find_stock_orders"),
    ("get_selected_tax_lots", "find_stock_orders"),
}

_AMOUNTS = ("dollar_value", "dollar_value_for_return", "dollar_value_for_rate_of_return")
_POINT_FIELDS = ("timestamp", "x", "y", *_AMOUNTS)
# Planted in every synthetic point, so a counts line holding a value would show it.
_PLANTED_AMOUNT = "98765.4321"
_FIRST_SECONDS = 1764000000


def _point(seconds: int) -> dict[str, Any]:
    """A synthetic chart point at ``seconds``, every point field holding a value."""
    money = {
        "amount": _PLANTED_AMOUNT,
        "currency_code": "USD",
        "currency_id": "0a1b2c3d-0000-4000-8000-0000000000ac",
    }
    return {
        "timestamp": seconds,
        "x": 0.5,
        "y": 0.5,
        "cursor_data": {"price_chart_data": {name: dict(money) for name in _AMOUNTS}},
    }


def _series(
    points: list[Any] | None = None, spans: tuple[str, ...] = ("day", "week")
) -> PortfolioHistoricalSeries:
    """A synthetic history: three hourly points unless ``points`` is given, listing ``spans``."""
    if points is None:
        points = [_point(_FIRST_SECONDS + 3600 * hour) for hour in range(3)]
    answer: dict[str, Any] = {
        "spans": {"available_spans": [{"query_value": span} for span in spans]}
    }
    return series_from_answer(answer, points)


_MONEY = {
    "deposit_funds_to_robinhood_account",
    "withdraw_funds_to_bank_account",
    "transfer_funds_between_accounts",
}
_ACCOUNT_EDITS = {
    "unlink_bank_account",
    "create_watchlist",
    "rename_watchlist",
    "delete_watchlist",
    "post_symbols_to_watchlist",
    "delete_symbols_from_watchlist",
}
_SESSION = {"login", "login_with_tokens", "logout", "refresh_token", "close"}


def _kind_by_name(method: str) -> Kind | None:
    """The kind ``method``'s name gives it, or ``None`` for a read."""
    if method == "order" or method.startswith(("order_", "cancel_")):
        return Kind.ORDER
    if method in _MONEY:
        return Kind.MONEY
    if method in _ACCOUNT_EDITS:
        return Kind.ACCOUNT_EDIT
    if method in _SESSION:
        return Kind.SESSION
    return None


def _ids(
    pairs: list[tuple[ModuleType, ReadCase]] | list[tuple[ModuleType, NeverCall]],
) -> list[str]:
    return [item.method for _, item in pairs]


def _run(case: ReadCase, source_value: object, tmp_path: Any) -> tuple[Any, object]:
    client = create_autospec(Client, instance=True)
    # The history case checks its points, which a stand-in's return value doesn't hold.
    client.get_historical_portfolio.return_value = _series()
    value = case.call(CaseContext(client, source_value, tmp_path))
    return client, value


@pytest.mark.parametrize(("module", "case"), _OWN_CASES, ids=_ids(_OWN_CASES))
def test_each_case_calls_exactly_its_method_once(
    module: ModuleType, case: ReadCase, tmp_path: Any
) -> None:
    # GIVEN the case's source value, when the table gives it one
    sourced = _SOURCED.get(case.method)
    source_value = sourced[1] if sourced else None

    # WHEN the case runs on the stand-in
    client, value = _run(case, source_value, tmp_path)

    # THEN it called its own method once, with the table's arguments, and returns its value
    if sourced:
        assert case.source == sourced[0]
        expected = sourced[2]
    else:
        assert case.source is None
        expected = _ARGUMENTS.get(case.method, getattr(call, case.method)())
    assert client.method_calls == [expected]
    returned = value.value if isinstance(value, Noted) else value
    assert returned is getattr(client, case.method).return_value


@pytest.mark.parametrize("method", sorted(_SOURCED))
def test_each_sourced_case_is_declared_with_its_source(method: str) -> None:
    # GIVEN these modules' cases
    cases = {case.method: case for _, case in _OWN_CASES}

    # THEN the table's sourced read is a case taking its input from the table's source
    assert cases[method].source == _SOURCED[method][0]


@pytest.mark.parametrize("method", sorted(_SOURCED))
@pytest.mark.parametrize(
    "source_value", [[object()], {"id": _ORDER_A}], ids=["other-model", "not-a-list"]
)
def test_a_sourced_case_refuses_a_source_of_another_shape(
    method: str, source_value: object, tmp_path: Any
) -> None:
    # GIVEN a sourced case and a source value that isn't a list of its model
    case = next(case for _, case in _OWN_CASES if case.method == method)
    client = create_autospec(Client, instance=True)

    # WHEN it runs, THEN it raises TypeError before calling anything
    with pytest.raises(TypeError, match="the source holds no"):
        case.call(CaseContext(client, source_value, tmp_path))
    assert client.method_calls == []


@pytest.mark.parametrize(("module", "case"), _OWN_CASES, ids=_ids(_OWN_CASES))
def test_each_case_names_a_public_client_read_and_a_source_in_reach(
    module: ModuleType, case: ReadCase
) -> None:
    # THEN the case is a ReadCase on a public Client method that reads
    assert isinstance(case, ReadCase)
    assert not case.method.startswith("_")
    assert callable(getattr(Client, case.method, None))
    assert _kind_by_name(case.method) is None

    # AND its source is a case of its own module, or the documented cross-module pair
    if case.source is not None:
        own = {c.method for c in module.CASES}
        crossing = (case.method, case.source) in _CROSS_MODULE
        assert case.source in own or (
            crossing and case.source in {c.method for c in stock_orders.CASES}
        )


@pytest.mark.parametrize(("module", "entry"), _OWN_ENTRIES, ids=_ids(_OWN_ENTRIES))
def test_each_entry_names_a_public_client_method_with_the_kind_its_name_gives(
    module: ModuleType, entry: NeverCall
) -> None:
    # THEN the entry is a NeverCall on a public Client method of its name's kind
    assert isinstance(entry, NeverCall)
    assert not entry.method.startswith("_")
    assert callable(getattr(Client, entry.method, None))
    assert entry.kind is not None
    assert entry.kind == _kind_by_name(entry.method)


def test_these_modules_form_a_registry() -> None:
    # WHEN these modules' declarations are built into one registry
    built = Registry(
        tuple(case for _, case in _OWN_CASES),
        tuple(entry for _, entry in _OWN_ENTRIES),
    )

    # THEN no method is declared twice and every source resolves inside them
    assert {c.method for c in built.cases} >= set(_SOURCED)


# The tax-lot cases: what each passes over, and when it skips or fails

_ORDER_LOT_CASES = ["get_selected_tax_lots", "get_closed_tax_lots"]


def _case(method: str) -> ReadCase:
    return next(case for case in accounts.CASES if case.method == method)


@pytest.mark.parametrize("method", _ORDER_LOT_CASES)
@pytest.mark.parametrize("sells", [_SELLS[:3], []], ids=["no-sell-with-chosen-lots", "no-sell"])
def test_an_order_lot_case_skips_when_no_sell_had_its_lots_chosen(
    method: str, sells: list[StockOrder], tmp_path: Any
) -> None:
    # GIVEN filled sells none of whose lots were chosen
    case = _case(method)
    client = create_autospec(Client, instance=True)

    # THEN the case skips on its own exception, calling nothing
    assert case.skip_on == (accounts.NoChosenLotSell,)
    with pytest.raises(accounts.NoChosenLotSell):
        case.call(CaseContext(client, sells, tmp_path))
    assert client.method_calls == []


@pytest.mark.parametrize("method", _ORDER_LOT_CASES)
def test_an_order_lot_case_fails_on_a_chosen_lot_sell_without_an_account(
    method: str, tmp_path: Any
) -> None:
    # GIVEN a chosen-lot sell whose record names no account
    case = _case(method)
    client = create_autospec(Client, instance=True)
    sell = build(StockOrder, {"id": _ORDER_C, "tax_lot_selection_type": "custom"})

    # THEN the case fails, calling nothing
    with pytest.raises(TypeError, match=r"^the source's sell names no account$"):
        case.call(CaseContext(client, [sell], tmp_path))
    assert client.method_calls == []


def test_the_open_lot_case_fails_when_no_holding_is_active_and_priced(tmp_path: Any) -> None:
    # GIVEN only holdings the case passes over
    case = _case("get_tax_lots")
    client = create_autospec(Client, instance=True)
    passed_over = {key: _HOLDINGS[key] for key in ("ZZQI", "ZZQU", _HOLDING_ID)}

    # THEN the case fails, calling nothing: it has no skip
    assert case.skip_on == ()
    with pytest.raises(TypeError, match=r"^the source holds no active, priced holding$"):
        case.call(CaseContext(client, passed_over, tmp_path))
    assert client.method_calls == []


# The portfolio history's counts line and its checks


def _history_case() -> ReadCase:
    return next(case for case in accounts.CASES if case.method == "get_historical_portfolio")


def _run_history(series: PortfolioHistoricalSeries, tmp_path: Any) -> object:
    client = create_autospec(Client, instance=True)
    client.get_historical_portfolio.return_value = series
    return _history_case().call(CaseContext(client, None, tmp_path))


def test_the_history_case_notes_how_many_points_hold_each_field(tmp_path: Any) -> None:
    # GIVEN a history whose three points hold every field
    series = _series()

    # WHEN its case runs
    noted = _run_history(series, tmp_path)

    # THEN it returns the series with one counts line holding no value read
    assert isinstance(noted, Noted)
    assert noted.value is series
    assert noted.lines == (
        "get_historical_portfolio: points 3; timestamp 3, x 3, y 3, dollar_value 3, "
        "dollar_value_for_return 3, dollar_value_for_rate_of_return 3",
    )
    assert _PLANTED_AMOUNT not in noted.lines[0]
    assert str(_FIRST_SECONDS)[:4] not in noted.lines[0]


@pytest.mark.parametrize("name", _POINT_FIELDS)
def test_a_point_field_fewer_points_hold_fails_the_history_case_naming_it(
    name: str, tmp_path: Any
) -> None:
    # GIVEN a history whose last point lacks one field
    points = [_point(_FIRST_SECONDS + 3600 * hour) for hour in range(3)]
    if name in _AMOUNTS:
        points[2]["cursor_data"]["price_chart_data"][name]["amount"] = None
    else:
        del points[2][name]

    # THEN its case raises, naming that field only
    with pytest.raises(accounts.PointFieldMissingError) as raised:
        _run_history(_series(points), tmp_path)
    assert str(raised.value) == name


@pytest.mark.parametrize("spans", [("day", "month"), ()], ids=["without-week", "empty"])
def test_a_span_list_without_week_fails_the_history_case_apart_from_the_point_fields(
    spans: tuple[str, ...], tmp_path: Any
) -> None:
    # GIVEN a history whose points hold every field but whose span list lacks week
    series = _series(spans=spans)

    # THEN its case raises the span-list error, not the point-field one
    with pytest.raises(accounts.SpanNotListedError) as raised:
        _run_history(series, tmp_path)
    assert not isinstance(raised.value, accounts.PointFieldMissingError)


def test_a_history_without_points_fails_its_case(tmp_path: Any) -> None:
    with pytest.raises(accounts.NoPointsError):
        _run_history(_series([]), tmp_path)


@pytest.mark.parametrize("step", [0, -3600], ids=["repeated", "earlier"])
def test_timestamps_that_dont_strictly_increase_fail_the_history_case(
    step: int, tmp_path: Any
) -> None:
    # GIVEN a history whose last point is at or before the one it follows
    points = [_point(_FIRST_SECONDS), _point(_FIRST_SECONDS + 3600)]
    points.append(_point(_FIRST_SECONDS + 3600 + step))

    with pytest.raises(accounts.PointOrderError):
        _run_history(_series(points), tmp_path)
