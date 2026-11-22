"""In-process checks of the futures case module against an autospec ``Client``.

Each case runs against a ``create_autospec`` stand-in for ``Client``, which records the
calls and checks their arguments against the real signatures. Sources are models built
from synthetic payloads, so every expected argument below is a value planted here. The
assertions name this module's cases only.
"""

import datetime
from pathlib import Path
from typing import Any, cast
from unittest.mock import call, create_autospec

import pytest

from greenrobin_stocks import Client, EventContractQuote, FuturesContract
from greenrobin_stocks._models.base import build
from tests.integration import registry
from tests.integration.cases import futures
from tests.integration.registry import CaseContext, ReadCase

pytestmark = pytest.mark.unit

_ID_1 = "0e6f6f4a-0000-4000-8000-0000000000f1"
_ID_2 = "0e6f6f4a-0000-4000-8000-0000000000f2"
_PRODUCT = "0e6f6f4a-0000-4000-8000-0000000000fa"
_EVENT_ID = "0e6f6f4a-0000-4000-8000-0000000000e1"

_CONTRACT = build(FuturesContract, {"id": _ID_1, "productId": _PRODUCT})
_CONTRACTS = [_CONTRACT, build(FuturesContract, {"id": _ID_2, "productId": _PRODUCT})]
_EVENT_QUOTES = [build(EventContractQuote, {"instrument_id": _EVENT_ID})]

# method -> (source value, expected call). Written out by hand, so no expectation
# is derived from the module under test.
EXPECTED: dict[str, tuple[object, Any]] = {
    "get_futures_contract": (None, call.get_futures_contract("ESZ26")),
    "get_futures_quote": (None, call.get_futures_quote("ESZ26")),
    "get_futures_contract_by_id": (_CONTRACT, call.get_futures_contract_by_id(_ID_1)),
    "get_futures_contracts": (_CONTRACT, call.get_futures_contracts(product_ids=_PRODUCT)),
    "get_futures_quote_by_id": (_CONTRACTS, call.get_futures_quote_by_id(_ID_1)),
    "get_futures_quotes_by_id": (_CONTRACTS, call.get_futures_quotes_by_id([_ID_1, _ID_2])),
    "get_event_contract_quotes_by_id": (None, call.get_event_contract_quotes_by_id(())),
    "get_event_contract_quote_by_id": (
        _EVENT_QUOTES,
        call.get_event_contract_quote_by_id(_EVENT_ID),
    ),
    # The account reads take no input and no source.
    "load_futures_profile": (None, call.load_futures_profile()),
    "get_open_futures_positions": (None, call.get_open_futures_positions()),
    "get_all_futures_orders": (None, call.get_all_futures_orders()),
    "get_futures_pnl": (None, call.get_futures_pnl()),
    "load_event_contract_profile": (None, call.load_event_contract_profile()),
    "get_open_event_contract_positions": (None, call.get_open_event_contract_positions()),
    "get_all_event_contract_orders": (None, call.get_all_event_contract_orders()),
}
SOURCES = {
    "get_futures_contract_by_id": "get_futures_contract",
    "get_futures_contracts": "get_futures_contract",
    "get_futures_quote_by_id": "get_futures_contracts",
    "get_futures_quotes_by_id": "get_futures_contracts",
    "get_event_contract_quote_by_id": "get_event_contract_quotes_by_id",
}
BUILT_READS = tuple(EXPECTED)
# The reads' cases; the cancel is a never-call entry, not a case.
OWN_CASES = [c for c in futures.CASES if c.method in EXPECTED]


def _case_id(case: ReadCase) -> str:
    return case.method


@pytest.mark.parametrize("case", OWN_CASES, ids=_case_id)
def test_case_calls_exactly_its_method_once_with_the_planned_arguments(
    case: ReadCase, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # GIVEN the case's planned source value, a recording stand-in and a day ESZ26 is front
    source_value, expected = EXPECTED[case.method]
    monkeypatch.setattr(futures, "local_today", lambda: datetime.date(2026, 11, 21))
    stand_in = create_autospec(Client, instance=True)

    # WHEN
    value = case.call(CaseContext(stand_in, source_value, tmp_path))

    # THEN one call, to its own method, with the planned arguments
    assert stand_in.method_calls == [expected]
    assert value is getattr(stand_in, case.method).return_value


# 2026-12-18, 2027-03-19 and 2027-06-18 are the third Fridays of their quarterly months.
@pytest.mark.parametrize(
    ("today", "symbol"),
    [
        (datetime.date(2026, 11, 21), "ESZ26"),
        (datetime.date(2026, 12, 10), "ESZ26"),
        (datetime.date(2026, 12, 11), "ESH27"),
        (datetime.date(2026, 12, 19), "ESH27"),
        (datetime.date(2027, 3, 12), "ESM27"),
        (datetime.date(2027, 4, 1), "ESM27"),
        (datetime.date(2027, 9, 30), "ESZ27"),
    ],
    ids=str,
)
def test_the_futures_symbol_is_the_front_quarterly_contract_a_week_before_expiry(
    today: datetime.date, symbol: str
) -> None:
    assert futures.futures_symbol(today) == symbol


@pytest.mark.parametrize("case", OWN_CASES, ids=_case_id)
def test_case_takes_its_planned_source(case: ReadCase) -> None:
    assert case.source == SOURCES.get(case.method)
    assert case.skip_on == ()


@pytest.mark.parametrize("case", [c for c in OWN_CASES if c.source], ids=_case_id)
@pytest.mark.parametrize(
    ("source", "message"),
    [
        ([], r"^the source holds no \w+$"),
        (["planted"], r"^the source holds an item that isn't a \w+$"),
    ],
    ids=["empty", "another-shape"],
)
def test_sourced_case_refuses_a_source_of_another_shape(
    case: ReadCase, source: list[object], message: str, tmp_path: Path
) -> None:
    stand_in = create_autospec(Client, instance=True)

    with pytest.raises(TypeError, match=message):
        case.call(CaseContext(stand_in, source, tmp_path))
    assert stand_in.method_calls == []


@pytest.mark.parametrize("case", [c for c in OWN_CASES if c.source], ids=_case_id)
def test_sourced_case_refuses_a_source_with_one_stray_item(case: ReadCase, tmp_path: Path) -> None:
    # GIVEN the case's planned source, with an item of another shape after it
    planned = EXPECTED[case.method][0]
    items = cast("list[object]", planned) if isinstance(planned, list) else [planned]
    source = [*items, "planted"]
    stand_in = create_autospec(Client, instance=True)

    with pytest.raises(TypeError, match=r"^the source holds an item that isn't a \w+$"):
        case.call(CaseContext(stand_in, source, tmp_path))
    assert stand_in.method_calls == []


def test_each_built_read_has_exactly_one_case_and_no_never_call_entry() -> None:
    methods = [c.method for c in futures.CASES]

    assert {method: methods.count(method) for method in BUILT_READS} == dict.fromkeys(
        BUILT_READS, 1
    )
    assert set(BUILT_READS).isdisjoint(e.method for e in futures.NEVER_CALL)


def test_the_registry_holds_the_cases_and_leaves_no_own_read_uncovered() -> None:
    collected = registry.collect()

    assert set(BUILT_READS) <= {c.method for c in collected.cases}
    assert set(BUILT_READS).isdisjoint(registry.uncovered(Client, collected))
