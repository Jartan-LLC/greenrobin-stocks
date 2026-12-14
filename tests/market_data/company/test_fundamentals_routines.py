"""The package-private fundamentals routines other areas call, on both drivers.

Each case runs the routine through the harness's ``run_routine``, so ``Client`` and
``AsyncClient`` both drive it, and asserts the exact requests sent.
"""

from decimal import Decimal
from typing import Any

import pytest

import greenrobin_stocks
from greenrobin_stocks import (
    Client,
    Fundamentals,
    UnexpectedResponseError,
    UnknownSymbol,
    _market_data,
)
from greenrobin_stocks._market_data import _company
from greenrobin_stocks._market_data._company import (
    fundamentals_for_refs,
    fundamentals_for_symbols,
)
from greenrobin_stocks._market_data._company.fundamentals import FUNDAMENTALS_BATCH
from greenrobin_stocks._market_data._shared import InstrumentRef
from tests.conftest import HttpMock
from tests.harness import run_routine
from tests.market_data.company.fixtures import (
    AAPL_ID,
    AAPL_URL,
    FUNDAMENTALS,
    INSTRUMENTS,
    MSFT_ID,
    MSFT_URL,
    TSLA_ID,
    TSLA_URL,
    fundamentals,
    fundamentals_request,
    quote,
    results,
)
from tests.market_data.lookups.fixtures import answer_quotes, quotes_request, sent

pytestmark = pytest.mark.unit

AAPL = InstrumentRef(symbol="AAPL", id=AAPL_ID, url=AAPL_URL)
MSFT = InstrumentRef(symbol="MSFT", id=MSFT_ID, url=MSFT_URL)
TSLA = InstrumentRef(symbol="TSLA", id=TSLA_ID, url=TSLA_URL)


def answer_fundamentals(http: HttpMock, symbols: str, **reply: Any) -> None:
    http.get(FUNDAMENTALS, query={"symbols": symbols}, **reply)


def test_refs_are_read_with_one_request_and_matched_by_instrument_id(
    client: Client, http: HttpMock
):
    answer_fundamentals(
        http,
        "AAPL,MSFT,TSLA",
        json=results(
            fundamentals("TSLA", pe_ratio="3.5"),
            fundamentals("AAPL", pe_ratio="1.5"),
            fundamentals("MSFT", pe_ratio="2.5"),
        ),
    )

    entries = run_routine(client, fundamentals_for_refs(client._state, [AAPL, MSFT, TSLA]))

    records = [entry for entry in entries if isinstance(entry, Fundamentals)]
    assert len(records) == len(entries)
    assert [(record.symbol, record.pe_ratio) for record in records] == [
        ("AAPL", Decimal("1.5")),
        ("MSFT", Decimal("2.5")),
        ("TSLA", Decimal("3.5")),
    ]
    assert sent(http) == [fundamentals_request("AAPL,MSFT,TSLA")]


@pytest.mark.parametrize(
    "instrument",
    [f"https://api.robinhood.com/instruments/{AAPL_ID.upper()}/", AAPL_URL[:-1]],
    ids=["upper-case-id", "no-trailing-slash"],
)
def test_the_instrument_id_matches_in_either_case_and_without_a_trailing_slash(
    client: Client, http: HttpMock, instrument: str
):
    answer_fundamentals(http, "AAPL", json=results(fundamentals(instrument=instrument)))

    [entry] = run_routine(client, fundamentals_for_refs(client._state, [AAPL]))

    assert isinstance(entry, Fundamentals)
    assert entry.symbol == "AAPL"


def test_a_ref_whose_id_is_upper_case_matches_a_lower_case_record(client: Client, http: HttpMock):
    upper = InstrumentRef(symbol="AAPL", id=AAPL_ID.upper(), url=AAPL_URL)
    answer_fundamentals(http, "AAPL", json=results(fundamentals()))

    [entry] = run_routine(client, fundamentals_for_refs(client._state, [upper]))

    assert isinstance(entry, Fundamentals)


def test_a_repeated_symbol_keeps_its_first_ref_and_is_sent_once(client: Client, http: HttpMock):
    other = InstrumentRef(symbol="AAPL", id=MSFT_ID, url=MSFT_URL)
    answer_fundamentals(http, "AAPL,MSFT", json=results(fundamentals("AAPL"), fundamentals("MSFT")))

    entries = run_routine(client, fundamentals_for_refs(client._state, [AAPL, other, MSFT]))

    assert [entry.symbol for entry in entries] == ["AAPL", "MSFT"]
    assert sent(http) == [fundamentals_request("AAPL,MSFT")]


@pytest.mark.parametrize("shared_id", [AAPL_ID, AAPL_ID.upper()], ids=["same-case", "upper-case"])
def test_refs_sharing_an_instrument_send_it_once_and_each_get_its_record(
    client: Client, http: HttpMock, shared_id: str
):
    other = InstrumentRef(symbol="AAPL2", id=shared_id, url=AAPL_URL)
    answer_fundamentals(
        http, "AAPL,MSFT", json=results(fundamentals("MSFT"), fundamentals("AAPL", pe_ratio="1.5"))
    )

    entries = run_routine(client, fundamentals_for_refs(client._state, [AAPL, other, MSFT]))

    records = [entry for entry in entries if isinstance(entry, Fundamentals)]
    assert [(record.symbol, record.pe_ratio) for record in records] == [
        ("AAPL", Decimal("1.5")),
        ("AAPL2", Decimal("1.5")),
        ("MSFT", Decimal("12.555555")),
    ]
    assert sent(http) == [fundamentals_request("AAPL,MSFT")]


def test_a_null_for_a_shared_instrument_marks_each_of_its_symbols_unknown(
    client: Client, http: HttpMock
):
    other = InstrumentRef(symbol="AAPL2", id=AAPL_ID, url=AAPL_URL)
    answer_fundamentals(http, "AAPL,MSFT", json=results(None, fundamentals("MSFT")))

    entries = run_routine(client, fundamentals_for_refs(client._state, [AAPL, other, MSFT]))

    assert entries[:2] == [UnknownSymbol("AAPL"), UnknownSymbol("AAPL2")]
    assert isinstance(entries[2], Fundamentals)


def synthetic_ref(n: int, *, id_of: int | None = None) -> InstrumentRef:
    """Ref ``S<n>``, on synthetic instrument ``id_of`` (its own, ``n``, by default)."""
    instrument_id = f"facade08-0000-4000-8000-{n if id_of is None else id_of:012}"
    return InstrumentRef(symbol=f"S{n:04}", id=instrument_id, url=f"{INSTRUMENTS}{instrument_id}/")


def test_a_shared_instrument_counts_once_toward_the_batch(client: Client, http: HttpMock):
    # 101 refs on 100 instruments: one request, though the refs alone would split 100 and 1.
    refs = [*(synthetic_ref(n) for n in range(FUNDAMENTALS_BATCH)), synthetic_ref(100, id_of=0)]
    unique = refs[:FUNDAMENTALS_BATCH]
    answer_fundamentals(
        http,
        ",".join(ref.symbol for ref in unique),
        json=results(*(fundamentals(instrument=ref.url) for ref in reversed(unique))),
    )

    entries = run_routine(client, fundamentals_for_refs(client._state, refs))

    assert [entry.symbol for entry in entries if isinstance(entry, Fundamentals)] == [
        ref.symbol for ref in refs
    ]
    first, last = entries[0], entries[-1]
    assert isinstance(first, Fundamentals)
    assert isinstance(last, Fundamentals)
    assert last.raw == first.raw
    assert len(http.calls) == 1


def test_a_record_naming_no_ref_raises_on_its_instrument(client: Client, http: HttpMock):
    answer_fundamentals(http, "AAPL,MSFT", json=results(fundamentals("AAPL"), fundamentals("TSLA")))

    with pytest.raises(
        UnexpectedResponseError, match=r": a result's instrument matches no value sent$"
    ):
        run_routine(client, fundamentals_for_refs(client._state, [AAPL, MSFT]))


def test_a_null_item_and_the_inactive_report_give_markers(client: Client, http: HttpMock):
    answer_fundamentals(http, "AAPL,MSFT", json=results(None, fundamentals("MSFT")))
    answer_fundamentals(http, "AAPL", status=400, json={"inactive_instruments": [AAPL_ID]})

    first = run_routine(client, fundamentals_for_refs(client._state, [AAPL, MSFT]))
    second = run_routine(client, fundamentals_for_refs(client._state, [AAPL]))

    assert first[0] == UnknownSymbol("AAPL")
    assert isinstance(first[1], Fundamentals)
    assert second == [UnknownSymbol("AAPL")]


def test_no_refs_send_nothing(client: Client, http: HttpMock):
    assert run_routine(client, fundamentals_for_refs(client._state, [])) == []
    assert http.calls == []


@pytest.mark.parametrize(
    ("refs", "message"),
    [
        ("AAPL", "refs must be a sequence of InstrumentRef, not str"),
        ({AAPL}, "refs must be a sequence of InstrumentRef, not set"),
        ([AAPL, {"symbol": "MSFT"}], "refs[1] must be an InstrumentRef, not dict"),
    ],
)
def test_bad_refs_raise_before_any_request(client: Client, http: HttpMock, refs: Any, message: str):
    with pytest.raises(TypeError) as raised:
        run_routine(client, fundamentals_for_refs(client._state, refs))

    assert str(raised.value) == message
    assert http.calls == []


def test_symbols_are_read_through_quotes_then_fundamentals(client: Client, http: HttpMock):
    answer_quotes(http, "AAPL,ZZZZ,MSFT", json=results(quote("AAPL"), None, quote("MSFT")))
    answer_fundamentals(http, "AAPL,MSFT", json=results(fundamentals("MSFT"), fundamentals("AAPL")))

    entries = run_routine(
        client, fundamentals_for_symbols(client._state, [" aapl", "ZZZZ", "MSFT"])
    )

    assert [entry.symbol for entry in entries] == ["AAPL", "ZZZZ", "MSFT"]
    assert entries[1] == UnknownSymbol("ZZZZ")
    assert sent(http) == [quotes_request("AAPL,ZZZZ,MSFT"), fundamentals_request("AAPL,MSFT")]


def test_symbols_take_a_single_string_and_an_empty_list(client: Client, http: HttpMock):
    answer_quotes(http, "AAPL", json=results(quote()))
    answer_fundamentals(http, "AAPL", json=results(fundamentals()))

    [entry] = run_routine(client, fundamentals_for_symbols(client._state, "aapl"))
    nothing = run_routine(client, fundamentals_for_symbols(client._state, []))

    assert isinstance(entry, Fundamentals)
    assert nothing == []
    assert len(http.calls) == 2


def test_symbols_inactive_on_quotes_send_one_request(client: Client, http: HttpMock):
    answer_quotes(http, "AAPL", status=400, json={"inactive_instruments": [AAPL_ID]})

    assert run_routine(client, fundamentals_for_symbols(client._state, ["AAPL"])) == [
        UnknownSymbol("AAPL")
    ]
    assert len(http.calls) == 1


def test_a_bad_symbol_raises_before_any_request(client: Client, http: HttpMock):
    with pytest.raises(TypeError):
        run_routine(client, fundamentals_for_symbols(client._state, [None]))
    assert http.calls == []


def test_the_routines_are_importable_and_in_no_all():
    for name in ("fundamentals_for_refs", "fundamentals_for_symbols"):
        assert hasattr(_company, name)
        assert name not in _company.__all__
        assert name not in _market_data.__all__
        assert name not in greenrobin_stocks.__all__
