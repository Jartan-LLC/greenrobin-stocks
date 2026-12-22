"""The spread tests' fixtures, synthetic variants, legs, replies and request records.

``fixtures/`` holds copies of scrubbed captures of Robinhood's answers:
the option lookup's instrument and search pages, its by-id record, an order answer, and the
account listing with the scrubbed account number replaced by a distinct synthetic number
per account, in every string it appears in. Beside them, synthetic variants in the same
shapes: a second AAPL option (strike ``127.5``) with its search page, and an option of
another chain symbol (``MSFT``). Each loader parses its file afresh, so a case that edits its
copy never changes another case's. URLs are written here as literals, not read from the
code under test.
"""

import json
import re
from pathlib import Path
from typing import Any, TypeAlias

from greenrobin_stocks import OptionInstrument
from greenrobin_stocks._accounts._selection.operations import LISTING_PARAMS
from greenrobin_stocks._models.base import build
from greenrobin_stocks._options import FoundOption
from tests.conftest import HttpMock
from tests.shared_fixtures import read_fixture, shared_fixture

FIXTURES = Path(__file__).parent / "fixtures"

API = "https://api.robinhood.com"
INSTRUMENTS = f"{API}/instruments/"
OPTION_INSTRUMENTS = f"{API}/options/instruments/"
ORDERS_URL = "https://api.robinhood.com/options/orders/"
ACCOUNTS_URL = f"{API}/accounts/"

# The listed accounts' numbers, in listed order; the first is the marked default.
DEFAULT, SECOND, THIRD = NUMBERS = ("900000001", "900000002", "900000003")
ACCOUNT_URLS = tuple(f"{ACCOUNTS_URL}{number}/" for number in NUMBERS)

CHAIN_ID = "a50bba50-4c31-5da0-93db-f4b4d3781d5c"
CHAIN_URL = f"{API}/options/chains/{CHAIN_ID}/"
EXPIRATION = "2026-01-02"
# The captured option: AAPL, 2026-01-02, strike 122.5555, a call.
OPTION_ID = "58ed3651-0ef6-5622-97ba-9152a88f9150"
OPTION_URL = f"{OPTION_INSTRUMENTS}{OPTION_ID}/"
STRIKE = "122.5555"
# The synthetic second option: the same chain, date and type, strike 127.5.
SECOND_ID = "5a1e0000-0000-4000-8000-000000000127"
SECOND_URL = f"{OPTION_INSTRUMENTS}{SECOND_ID}/"
SECOND_STRIKE = "127.5"
# The synthetic option of another chain symbol.
FOREIGN_ID = "5a1e0000-0000-4000-8000-0000000000f0"


def exactly(text: str) -> str:
    """A ``pytest.raises`` pattern matching exactly ``text``."""
    return f"^{re.escape(text)}$"


def _read(relative: str) -> Any:
    return read_fixture(FIXTURES / relative)


def instrument_page() -> dict[str, Any]:
    """The captured ``instruments/?symbol=AAPL`` page, with the AAPL chain id."""
    return _read("get_option_instrument_data/001.json")


def option_page() -> dict[str, Any]:
    """The captured one-result search page, holding the captured option."""
    return _read("get_option_instrument_data/002.json")


def second_page() -> dict[str, Any]:
    """The synthetic one-result search page, holding the second option."""
    return _read("second_search.json")


def option_record() -> dict[str, Any]:
    """The captured option record, read by id."""
    return _read("get_option_instrument_data_by_id/001.json")


def second_record() -> dict[str, Any]:
    """The second option's record, read by id."""
    return _read("second_option.json")


def found_option(record: dict[str, Any]) -> FoundOption:
    """``record`` as a lookup returns the option it found, with its ``id`` and ``url``."""
    return FoundOption(build(OptionInstrument, record), record["id"], record["url"])


def foreign_record() -> dict[str, Any]:
    """The record of an option whose chain symbol is ``MSFT``."""
    return _read("foreign_option.json")


def order_answer() -> dict[str, Any]:
    """The captured order record, the answer to a placement."""
    return _read("get_option_order_info/001.json")


# The account listing and its variants


def entries() -> list[dict[str, Any]]:
    """The copied listing's three entries, the first marked as the default."""
    return _read("accounts.json")["results"]


def default_last() -> list[dict[str, Any]]:
    """The three entries reordered so the marked default is listed last."""
    first, *rest = entries()
    return [*rest, first]


def marked(*markers: bool) -> list[dict[str, Any]]:
    """The three entries with ``is_default`` set to ``markers``, in listed order."""
    listed = entries()
    for entry, marker in zip(listed, markers, strict=True):
        entry["is_default"] = marker
    return listed


# Legs


def contract_leg(strike: object = STRIKE, **keys: object) -> dict[str, object]:
    """A leg naming its option by contract: by default the captured call, open, buy."""
    return {
        "expiration_date": EXPIRATION,
        "strike": strike,
        "option_type": "call",
        "effect": "open",
        "action": "buy",
        "ratio_quantity": 1,
        **keys,
    }


def id_leg(option_id: object = OPTION_ID, **keys: object) -> dict[str, object]:
    """A leg naming its option by id: by default the captured option, open, buy."""
    return {"option_id": option_id, "effect": "open", "action": "buy", "ratio_quantity": 1, **keys}


def contract_legs() -> list[dict[str, object]]:
    """The base spread's legs: buy the captured call, sell the second, both by contract."""
    return [contract_leg(), contract_leg(SECOND_STRIKE, action="sell")]


def id_legs() -> list[dict[str, object]]:
    """The same two options, both by id."""
    return [id_leg(), id_leg(SECOND_ID, action="sell")]


def mixed_legs() -> list[dict[str, object]]:
    """The same two options, the first by contract, the second by id."""
    return [contract_leg(), id_leg(SECOND_ID, action="sell")]


# Replies


def contract_query(strike: str) -> dict[str, str]:
    """The query the lookup's search sends for the AAPL call of ``strike``."""
    return {
        "chain_id": CHAIN_ID,
        "chain_symbol": "AAPL",
        "state": "active",
        "expiration_dates": EXPIRATION,
        "strike_price": strike,
        "type": "call",
    }


def chain_record() -> dict[str, Any]:
    """The captured AAPL chain record, its ``min_ticks_multileg`` 0.05 at every price."""
    return shared_fixture("option_chain_aapl.json")


def answer_instrument(http: HttpMock) -> None:
    """Answer the AAPL instrument read and its chain's read.

    One registration serves every contract leg and the spread's chain step, which reads the
    instrument again, then the chain.
    """
    http.get(INSTRUMENTS, query={"symbol": "AAPL"}, json=instrument_page())
    http.get(CHAIN_URL, query={}, json=chain_record())


def answer_search(http: HttpMock, strike: str, **reply: Any) -> None:
    """Answer one contract leg's search, by default with that strike's option page."""
    page = option_page() if strike == STRIKE else second_page()
    http.get(OPTION_INSTRUMENTS, query=contract_query(strike), **(reply or {"json": page}))


def answer_contract_lookups(http: HttpMock) -> None:
    """Answer both of the base spread's contract legs' lookups."""
    answer_instrument(http)
    answer_search(http, STRIKE)
    answer_search(http, SECOND_STRIKE)


def answer_by_id(http: HttpMock, option_id: str, **reply: Any) -> None:
    """Answer one by-id read, by default with the record of that id."""
    records = {OPTION_ID: option_record, SECOND_ID: second_record, FOREIGN_ID: foreign_record}
    url = f"{OPTION_INSTRUMENTS}{option_id}/"
    http.get(url, query={}, **(reply or {"json": records[option_id]()}))


def answer_listing(http: HttpMock, listed: list[dict[str, Any]] | None = None) -> None:
    """Answer the account listing, by default with the default account listed last."""
    page = {"next": None, "previous": None, "results": default_last() if listed is None else listed}
    http.get(ACCOUNTS_URL, query=LISTING_PARAMS, json=page)


def answer_post(http: HttpMock, number: str | None = None, **reply: Any) -> None:
    """Answer the order POST, by default with the captured order record."""
    query = {} if number is None else {"account_numbers": number}
    http.post(ORDERS_URL, query=query, **(reply or {"json": order_answer()}))


def answer_spread(http: HttpMock, number: str | None = None) -> None:
    """Answer the whole base spread: both contract lookups, the chain, the listing, the POST.

    Without ``number`` the listing has the default listed last; with it, the copied order,
    where the second account is neither the first listed nor the default.
    """
    answer_contract_lookups(http)
    answer_listing(http, None if number is None else entries())
    answer_post(http, number)


# Request records

# One request as (method, URL without its query, query parameters, decoded JSON body or None).
Sent: TypeAlias = tuple[str, str, dict[str, str], Any]


def requests(http: HttpMock) -> list[Sent]:
    """Every request the mock received, in order."""
    return [
        (
            call.request.method,
            str(call.request.url.copy_with(query=None)),
            dict(call.request.url.params),
            json.loads(call.request.content) if call.request.content else None,
        )
        for call in http.calls
    ]


INSTRUMENT_READ: Sent = ("GET", INSTRUMENTS, {"symbol": "AAPL"}, None)
LISTING: Sent = ("GET", ACCOUNTS_URL, dict(LISTING_PARAMS), None)
# A stock spread's chain step, after the legs' lookups: the instrument again, then its chain.
CHAIN_READS: list[Sent] = [INSTRUMENT_READ, ("GET", CHAIN_URL, {}, None)]


def search(strike: str) -> Sent:
    """One contract leg's search."""
    return ("GET", OPTION_INSTRUMENTS, contract_query(strike), None)


def by_id_read(option_id: str) -> Sent:
    """One by-id read."""
    return ("GET", f"{OPTION_INSTRUMENTS}{option_id}/", {}, None)


def order_post(body: Any, number: str | None = None) -> Sent:
    """The order POST with ``body``."""
    return ("POST", ORDERS_URL, {} if number is None else {"account_numbers": number}, body)


CONTRACT_LOOKUPS: list[Sent] = [
    INSTRUMENT_READ,
    search(STRIKE),
    INSTRUMENT_READ,
    search(SECOND_STRIKE),
]


def account_reads(http: HttpMock) -> list[Sent]:
    """Every request to the accounts URL or under it."""
    return [sent for sent in requests(http) if sent[1].startswith(ACCOUNTS_URL)]


def expected_body(
    *,
    direction: str = "debit",
    account: str = ACCOUNT_URLS[0],
    time_in_force: str = "gfd",
    price: str = "0.35",
    ratios: tuple[int, int] = (1, 1),
) -> dict[str, Any]:
    """The base spread's body, ``ref_id`` left out for the caller to compare apart."""
    return {
        "account": account,
        "direction": direction,
        "time_in_force": time_in_force,
        "legs": [
            {
                "position_effect": "open",
                "side": "buy",
                "ratio_quantity": ratios[0],
                "option": OPTION_URL,
            },
            {
                "position_effect": "open",
                "side": "sell",
                "ratio_quantity": ratios[1],
                "option": SECOND_URL,
            },
        ],
        "type": "limit",
        "trigger": "immediate",
        "price": price,
        "quantity": "2",
        "override_day_trade_checks": False,
        "override_dtbp_checks": False,
    }


# One valid sub-$1 call per method: (name, positional arguments, keywords). The legs are
# the base spread's, built afresh by the caller.

Call: TypeAlias = tuple[str, tuple[object, ...], dict[str, object]]

METHODS: list[Call] = [
    ("order_option_spread", ("aapl", 2, "debit", "0.35"), {}),
    ("order_option_credit_spread", ("aapl", 2, "0.35"), {}),
    ("order_option_debit_spread", ("aapl", 2, "0.35"), {}),
]
METHOD_NAMES = [name for name, _, _ in METHODS]
