"""A stock spread's leg by id is matched by chain id, on both clients.

With a leg by id, the spread reads the symbol's instrument once, after the legs' lookups and
before the chain step and the account read, and each id leg's ``chain_id`` must equal the instrument's
``tradable_chain_id``, letter case aside. A leg off that chain or without a ``chain_id`` is
refused with no account read and no POST. An instrument with no tradable chain raises
``NoTradableChainError`` for the symbol, before any leg is compared, with no account read and
no POST either. The chain symbol plays no part.
"""

from typing import Any

import pytest

from greenrobin_stocks import Client, NoTradableChainError, OptionOrder, UnknownSymbolError
from tests.conftest import HttpMock, posts
from tests.option_orders.placement.support import without
from tests.option_orders.spreads.support import (
    API,
    CHAIN_ID,
    INSTRUMENT_READ,
    INSTRUMENTS,
    LISTING,
    METHODS,
    OPTION_ID,
    ORDERS_URL,
    SECOND_ID,
    Call,
    account_reads,
    answer_by_id,
    answer_listing,
    answer_post,
    by_id_read,
    chain_record,
    exactly,
    id_legs,
    instrument_page,
    option_record,
    requests,
    second_record,
)

pytestmark = pytest.mark.unit

ID_READS = [by_id_read(OPTION_ID), by_id_read(SECOND_ID)]
OFF_CHAIN = "5a1e0000-0000-4000-8000-00000000c4a1"


def chain_url(chain_id: str) -> str:
    return f"{API}/options/chains/{chain_id}/"


def chain_reads(chain_id: str = CHAIN_ID) -> list[Any]:
    """The chain step's reads: the instrument again, then its tradable chain as it spells it."""
    return [INSTRUMENT_READ, ("GET", chain_url(chain_id), {}, None)]


def place(client: Client, call: Call) -> Any:
    name, leading, keywords = call
    return getattr(client, name)(*leading, spread=id_legs(), **keywords)


def answer(
    http: HttpMock,
    first: dict[str, Any] | None = None,
    second: dict[str, Any] | None = None,
    instrument: dict[str, Any] | None = None,
    *,
    chainless: str | None = None,
) -> None:
    """Answer both by-id reads, the instrument read, its tradable chain, the listing and the POST.

    ``chainless`` (``"null"``, ``"removed"`` or ``"blank"``) answers the instrument with that
    form of no ``tradable_chain_id``.
    """
    answer_by_id(http, OPTION_ID, json=option_record() if first is None else first)
    answer_by_id(http, SECOND_ID, json=second_record() if second is None else second)
    page = instrument_page()
    if instrument is not None:
        page["results"][0].update(instrument)
    if chainless == "removed":
        del page["results"][0]["tradable_chain_id"]
    elif chainless is not None:
        page["results"][0]["tradable_chain_id"] = None if chainless == "null" else ""
    http.get(INSTRUMENTS, query={"symbol": "AAPL"}, json=page)
    tradable = page["results"][0].get("tradable_chain_id")
    if tradable:
        http.get(chain_url(tradable), query={}, json=chain_record())
    answer_listing(http)
    answer_post(http)


def with_chain(record: dict[str, Any], chain_id: object) -> dict[str, Any]:
    return {**record, "chain_id": chain_id}


# Placed


@pytest.mark.parametrize("call", METHODS, ids=[name for name, _, _ in METHODS])
@pytest.mark.parametrize(
    ("option_chain", "tradable_chain"),
    [(CHAIN_ID.upper(), CHAIN_ID), (CHAIN_ID, CHAIN_ID.upper())],
    ids=["option-upper", "instrument-upper"],
)
def test_id_legs_on_the_instruments_tradable_chain_in_another_case_are_placed(
    client: Client, http: HttpMock, call: Call, option_chain: str, tradable_chain: str
):
    answer(
        http,
        with_chain(option_record(), option_chain),
        with_chain(second_record(), option_chain),
        {"tradable_chain_id": tradable_chain},
    )

    result = place(client, call)

    assert isinstance(result, OptionOrder)
    sent = requests(http)
    assert sent[:-1] == [*ID_READS, INSTRUMENT_READ, *chain_reads(tradable_chain), LISTING]
    assert sent[-1][:2] == ("POST", ORDERS_URL)
    assert len(posts(http)) == 1


def test_an_id_leg_of_another_chain_symbol_on_the_tradable_chain_is_placed(
    client: Client, http: HttpMock
):
    answer(http, second={**second_record(), "chain_symbol": "AAPL1"})

    place(client, METHODS[0])

    assert requests(http)[:-1] == [*ID_READS, INSTRUMENT_READ, *chain_reads(), LISTING]
    assert len(posts(http)) == 1


# Refused after the instrument read


def refused_cases() -> list[Any]:
    return [
        pytest.param({"second": with_chain(second_record(), OFF_CHAIN)}, id="other-chain"),
        pytest.param({"second": without(second_record(), "chain_id")}, id="absent-chain-id"),
        pytest.param({"second": with_chain(second_record(), None)}, id="null-chain-id"),
    ]


@pytest.mark.parametrize("call", METHODS, ids=[name for name, _, _ in METHODS])
@pytest.mark.parametrize("replies", refused_cases())
def test_an_id_leg_off_the_tradable_chain_is_refused_with_no_account_read_and_no_post(
    client: Client, http: HttpMock, call: Call, replies: dict[str, Any]
):
    answer(http, **replies)
    first = 1 if "second" in replies else 0

    with pytest.raises(ValueError, match=rf"^spread\[{first}\] ") as raised:
        place(client, call)

    assert type(raised.value) is ValueError
    assert requests(http) == [*ID_READS, INSTRUMENT_READ]
    assert account_reads(http) == []
    assert posts(http) == []


# A symbol with no tradable chain


@pytest.mark.parametrize("call", METHODS, ids=[name for name, _, _ in METHODS])
@pytest.mark.parametrize("chainless", ["null", "removed", "blank"])
def test_id_legs_on_a_symbol_with_no_tradable_chain_raise_no_tradable_chain_error(
    client: Client, http: HttpMock, call: Call, chainless: str
):
    answer(http, chainless=chainless)

    with pytest.raises(NoTradableChainError) as raised:
        place(client, call)

    assert type(raised.value) is NoTradableChainError
    assert raised.value.symbol == "AAPL"
    assert "'AAPL'" in str(raised.value)
    assert requests(http) == [*ID_READS, INSTRUMENT_READ]
    assert account_reads(http) == []
    assert posts(http) == []


@pytest.mark.parametrize("replies", refused_cases())
def test_a_symbol_with_no_tradable_chain_wins_over_a_leg_off_the_chain(
    client: Client, http: HttpMock, replies: dict[str, Any]
):
    answer(http, **replies, chainless="null")

    with pytest.raises(NoTradableChainError) as raised:
        place(client, METHODS[0])

    assert type(raised.value) is NoTradableChainError
    assert raised.value.symbol == "AAPL"
    assert requests(http) == [*ID_READS, INSTRUMENT_READ]
    assert account_reads(http) == []
    assert posts(http) == []


def test_the_refusal_names_the_leg_its_chain_symbol_and_the_spreads_symbol(
    client: Client, http: HttpMock
):
    answer(http, second={**with_chain(second_record(), OFF_CHAIN), "chain_symbol": "MSFT"})

    with pytest.raises(
        ValueError,
        match=exactly(
            "spread[1] names an option of 'MSFT', which is not on 'AAPL''s tradable chain"
        ),
    ):
        place(client, METHODS[0])


def test_the_first_leg_off_the_chain_is_named(client: Client, http: HttpMock):
    answer(http, with_chain(option_record(), OFF_CHAIN), with_chain(second_record(), OFF_CHAIN))

    with pytest.raises(ValueError, match=r"^spread\[0\] "):
        place(client, METHODS[0])


def test_an_unknown_symbol_from_the_instrument_read_passes_with_no_account_read(
    client: Client, http: HttpMock
):
    answer_by_id(http, OPTION_ID)
    answer_by_id(http, SECOND_ID)
    http.get(INSTRUMENTS, query={"symbol": "AAPL"}, json={"next": None, "results": []})
    answer_listing(http)
    answer_post(http)

    with pytest.raises(UnknownSymbolError) as raised:
        place(client, METHODS[0])

    assert raised.value.symbol == "AAPL"
    assert requests(http) == [*ID_READS, INSTRUMENT_READ]
    assert account_reads(http) == []
    assert posts(http) == []
