"""Option position, event and historicals fixtures, copied byte for byte from scrubbed captures.

Each ``load`` parses the file afresh, so a case that edits its copy into a synthetic
variant never changes another case's. The captured positions carry one scrubbed account
number, ``CAPTURED``; ``ACCOUNT_A`` and ``ACCOUNT_B`` are synthetic numbers of the same
nine-digit form. The account listing is the selection tests' copied listing, renumbered to
these three, ``CAPTURED`` marked as the default. ``get_events/001.json`` is the captured
lookup and ``002.json`` the captured empty events page; ``event`` is synthetic.

A fixture ``tests/shared_fixtures.py``'s ``SHARED`` lists is read from its one copy in
``tests/fixtures/``, since other packages answer with the same payload.
"""

from pathlib import Path
from typing import Any, TypeAlias

from tests.accounts.selection.support import edited, entries, renumbered
from tests.conftest import HttpMock
from tests.shared_fixtures import read_fixture

FIXTURES = Path(__file__).parent / "fixtures"

API = "https://api.robinhood.com"
POSITIONS = f"{API}/options/positions/"
AGGREGATES = f"{API}/options/aggregate_positions/"
INSTRUMENTS = f"{API}/instruments/"
OPTION_INSTRUMENTS = f"{API}/options/instruments/"
HISTORICALS = f"{API}/marketdata/options/historicals/"
# The option the captured history fixtures find, and its history URL.
OPTION_ID = "58ed3651-0ef6-5622-97ba-9152a88f9150"
HISTORY_URL = f"{HISTORICALS}{OPTION_ID}/"
CONTRACT = ("2026-01-02", "122.5555", "call")
# Synthetic account numbers, of the captured nine-digit form.
ACCOUNT_A = "511111111"
ACCOUNT_B = "522222222"
# The captured positions' scrubbed account number, the listing's default here.
CAPTURED = "122222222"
# A listed number with letters, for a match ignoring letter case.
LETTERED = "5RX00001"
ACCOUNTS = f"{API}/accounts/"
LISTING_QUERY = {"default_to_all_accounts": "true", "include_multiple_individual": "true"}
EVENTS = f"{API}/options/events/"
# The captured lookup's instrument.
AAPL_ID = "e5d2ebed-896c-53a6-8f94-8f4fa9072255"
DEFAULT_HISTORY_QUERY = {"interval": "hour", "span": "week", "bounds": "regular"}


def load(name: str, n: int = 1) -> Any:
    """Parse fixture ``n`` of ``name``, a new object on every call."""
    return read_fixture(FIXTURES / name / f"{n:03}.json")


def positions_page() -> dict[str, Any]:
    """The captured page of four option positions."""
    return load("get_all_option_positions")


def aggregates_page() -> dict[str, Any]:
    """The captured page of two strategies, one leg each."""
    return load("get_aggregate_positions")


def empty_page() -> dict[str, Any]:
    """The captured empty page of the open positions read."""
    return load("get_open_option_positions")


def history() -> dict[str, Any]:
    """The captured history answer, one data point."""
    return load("get_option_historicals", 3)


def page(*records: Any, link: str | None = None) -> dict[str, Any]:
    """A page of ``records`` in the captured page shape."""
    return {"next": link, "previous": None, "results": list(records)}


def nonzero_position() -> dict[str, Any]:
    """A synthetic copy of the first captured position, with a quantity of one."""
    record = positions_page()["results"][0]
    record.update(quantity="1.0000", intraday_quantity="1.0000")
    return record


def answer_lookup(http: HttpMock) -> None:
    """Answer the lookup by contract with the captured instrument page and option search."""
    http.get(INSTRUMENTS, json=load("get_option_historicals", 1))
    http.get(OPTION_INSTRUMENTS, json=load("get_option_historicals", 2))


def answer_history(http: HttpMock, answer: Any = None, **reply: Any) -> None:
    """Answer the lookup, then the history request, by default with the captured answer."""
    answer_lookup(http)
    if not reply:
        reply = {"json": history() if answer is None else answer}
    http.get(HISTORY_URL, **reply)


# One request as (method, URL without its query, query parameters).
Sent: TypeAlias = tuple[str, str, dict[str, str]]

LISTING_REQUEST: Sent = ("GET", ACCOUNTS, LISTING_QUERY)


def listing(*numbers: str) -> list[dict[str, Any]]:
    """Listed accounts numbered ``numbers``, the first marked as the default.

    With no numbers, ``CAPTURED``, ``ACCOUNT_A`` and ``ACCOUNT_B``.
    """
    numbers = numbers or (CAPTURED, ACCOUNT_A, ACCOUNT_B)
    template = entries()
    return [
        edited(renumbered(template[min(index, 2)], number), is_default=index == 0)
        for index, number in enumerate(numbers)
    ]


def answer_listing(http: HttpMock, listed: list[dict[str, Any]] | None = None) -> None:
    """Answer the account listing, by default with ``listing()``."""
    http.get(ACCOUNTS, query=LISTING_QUERY, json=page(*(listing() if listed is None else listed)))


def of_account(record: dict[str, Any], number: str) -> dict[str, Any]:
    """``record`` with each of its account fields naming the account ``number``."""
    record.update(account=f"{ACCOUNTS}{number}/", account_number=number, account_number_rhs=number)
    return record


def position_read(url: str, number: str, *, open_only: bool = False) -> Sent:
    """The read of one account's positions at ``url``, as the routine sends it."""
    query = {"nonzero": "True"} if open_only else {}
    return ("GET", url, {**query, "account_numbers": number})


def event(number: str = CAPTURED, n: int = 1) -> dict[str, Any]:
    """A synthetic option event of the account ``number``, built from the keys 3.4.16 documents.

    ``n`` makes its id distinct from another event's.
    """
    return {
        "account": f"{ACCOUNTS}{number}/",
        "cash_component": None,
        "chain_id": "a50bba50-4c31-5da0-93db-f4b4d3781d5c",
        "created_at": "2026-01-02T03:04:05.123456Z",
        "direction": "credit",
        "equity_components": [
            {"id": "5a83c71d-242d-5a73-828b-ccd9f17a6bae", "quantity": "100.0000"}
        ],
        "event_date": "2026-01-02",
        "id": f"facade08-0000-4000-8000-{n:012}",
        "option": f"{API}/options/instruments/facade08-0000-4000-8000-000000000004/",
        "position": f"{API}/options/positions/4c111dfe-9516-5710-8183-56076051f705/",
        "quantity": "1.0000",
        "state": "confirmed",
        "total_cash_amount": "12255.5500",
        "type": "assignment",
        "underlying_price": "122.5555",
        "updated_at": "2026-01-02T03:04:05Z",
    }


def answer_lookup_of_aapl(http: HttpMock, **reply: Any) -> None:
    """Answer the ``instruments/?symbol=AAPL`` lookup, by default with the captured page."""
    if not reply:
        reply = {"json": load("get_events", 1)}
    http.get(INSTRUMENTS, query={"symbol": "AAPL"}, **reply)


def answer_events(http: HttpMock, **reply: Any) -> None:
    """Answer the first events page of AAPL's instrument."""
    http.get(EVENTS, query={"equity_instrument_id": AAPL_ID}, **reply)


LOOKUP_REQUEST: Sent = ("GET", INSTRUMENTS, {"symbol": "AAPL"})
EVENTS_REQUEST: Sent = ("GET", EVENTS, {"equity_instrument_id": AAPL_ID})


def sent(http: HttpMock) -> list[Sent]:
    """Each request as (method, URL without its query, query parameters)."""
    return [
        (
            call.request.method,
            str(call.request.url.copy_with(query=None)),
            dict(call.request.url.params),
        )
        for call in http.calls
    ]


def queries(http: HttpMock) -> list[list[tuple[str, str]]]:
    """Each request's query as its ordered list of pairs, a repeated key kept."""
    return [list(call.request.url.params.multi_items()) for call in http.calls]


def urls(http: HttpMock) -> list[str]:
    """Each request's URL without its query."""
    return [str(call.request.url.copy_with(query=None)) for call in http.calls]
