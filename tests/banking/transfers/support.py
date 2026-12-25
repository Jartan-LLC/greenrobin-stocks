"""Shared values for the transfer and unlink cases: the fixture copy and synthetic replies.

The one linked relationship is read from the bank reads' copy of the captured fixture
(synthetic values), stored there only; every transfer and unlink reply is built here. The
URLs are written out apart from the library's own, so a test pins the URL a call sends to,
and the messages are copied as literals, so a test pins their text.
"""

import asyncio
import json
import logging
from collections.abc import Callable, Coroutine, Mapping
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

import httpx2
import pytest

from greenrobin_stocks import (
    AsyncClient,
    BankTransfer,
    Client,
    ConnectionFailedError,
    RequestRefusedError,
    RequestTimeoutError,
    RetryLaterError,
    UnexpectedResponseError,
)
from greenrobin_stocks._request import request
from tests.banking.bank_reads.support import FIXTURES as BANK_READS_FIXTURES
from tests.banking.support import package_records
from tests.conftest import API, Call, HttpMock, sent
from tests.harness import SYNTHETIC_AUTHORIZATION, run_routine

FIXTURES = Path(__file__).parent / "fixtures"

TRANSFERS_URL = f"{API}/ach/transfers/"

# The outcome a failure's note or message holds once the POST is sent, before the ref_id sent.
MAY_HAVE_BEEN_MADE = "the transfer may have been made: read the bank transfers before trying again"


def made(ref_id: str) -> str:
    """The outcome naming the ``ref_id`` sent, which ends a failure's message."""
    return f"{MAY_HAVE_BEEN_MADE}; its ref_id is {ref_id}"


def made_note(ref_id: str) -> str:
    """The note a failure Robinhood may have acted on carries, naming the ``ref_id`` sent."""
    outcome = made(ref_id)
    return f"{outcome[:1].upper()}{outcome[1:]}."


def another_account(ref_id: str) -> str:
    """The whole message of a 200 reply naming another account, for the ``ref_id`` sent."""
    return (
        f"Unexpected answer: POST {TRANSFERS_URL}, status 200: the reply can't be read as a "
        f"BankTransfer (it names an account other than the one asked for); {made(ref_id)}"
    )


# A synthetic ref_id for transfer replies.
REPLY_REF_ID = "77777777-7777-4777-8777-777777777777"


def relationship_message(ach_relationship: str) -> str:
    """The ``ValueError`` a refused ``ach_relationship`` raises, showing it."""
    return (
        "ach_relationship must be a linked bank account's url (BankAccount.url), "
        f"https://api.robinhood.com/ach/relationships/<id>/, not {ach_relationship!r}"
    )


def bank_id_message(bank_id: str) -> str:
    """The ``ValueError`` a refused ``bank_id`` raises, showing it."""
    return (
        "bank_id must be a linked bank account's id, one or more ASCII letters, digits or '-', "
        f"not {bank_id!r}"
    )


def zero_message(amount: object) -> str:
    """The ``ValueError`` an amount not above zero raises, showing it in plain form."""
    return f"amount must be greater than zero, not {format(Decimal(str(amount)), 'f')}"


def places_message(amount: object) -> str:
    """The ``ValueError`` an amount with more than two places raises, showing it in plain form."""
    return (
        f"amount is {format(Decimal(str(amount)), 'f')}, but a transfer amount takes at most 2 "
        "decimal places as written; the library doesn't round it"
    )


# Each transfer method, with the direction it sends.
TRANSFERS = [
    ("deposit_funds_to_robinhood_account", "deposit"),
    ("withdraw_funds_to_bank_account", "withdraw"),
]
TRANSFER_NAMES = [name for name, _ in TRANSFERS]

# Amounts every transfer accepts, each with the string it is sent as, and amounts it refuses.
ACCEPTED = [
    (Decimal("100.50"), "100.50"),
    ("100.50", "100.50"),
    ("0.01", "0.01"),
    (5, "5"),
    ("1e3", "1000"),
    (Decimal("1E+2"), "100"),
]
NOT_POSITIVE = [0, "0.00", "-0", "-5", Decimal("-0.01")]
TOO_PRECISE = ["0.001", "10.005", "10.500", Decimal("1E-3")]

READ_URL = f"{API}/user/"

# Each failure of a POST: an id, the mock's reply and the exception kind it raises. Robinhood
# may have acted on the ones in SENT_FAILURES, never on the ones in UNNOTED_FAILURES.
SENT_FAILURES = [
    ("500", {"status": 500, "json": {"detail": "synthetic"}}, RequestRefusedError),
    ("502", {"status": 502, "body": "synthetic gateway page"}, RequestRefusedError),
    (
        "503",
        {"status": 503, "json": {"detail": "synthetic"}, "headers": {"Retry-After": "1"}},
        RetryLaterError,
    ),
    ("dropped", {"body": httpx2.RemoteProtocolError("synthetic")}, ConnectionFailedError),
    ("read-error", {"body": httpx2.ReadError("synthetic")}, ConnectionFailedError),
    ("write-timeout", {"body": httpx2.WriteTimeout("synthetic")}, RequestTimeoutError),
    ("not-json-201", {"status": 201, "body": "not json"}, UnexpectedResponseError),
]
UNNOTED_FAILURES = [
    ("400", {"status": 400, "json": {"detail": "synthetic"}}, RequestRefusedError),
    (
        "429",
        {"status": 429, "json": {"detail": "synthetic"}, "headers": {"Retry-After": "1"}},
        RetryLaterError,
    ),
    ("refused", {"body": httpx2.ConnectError("synthetic")}, ConnectionFailedError),
    ("connect-timeout", {"body": httpx2.ConnectTimeout("synthetic")}, RequestTimeoutError),
]


def relationship() -> dict[str, Any]:
    """A fresh copy of the fixture's one linked relationship, so a test may change it."""
    page = json.loads((BANK_READS_FIXTURES / "get_linked_bank_accounts" / "001.json").read_text())
    return page["results"][0]


RELATIONSHIP_ID: str = relationship()["id"]
RELATIONSHIP_URL: str = relationship()["url"]


def unlink_url(bank_id: str) -> str:
    """The unlink URL of one relationship."""
    return f"{API}/ach/relationships/{bank_id}/unlink/"


def transfer_reply(**overrides: Any) -> dict[str, Any]:
    """A synthetic transfer record holding the four fields sent, and one extra field."""
    reply: dict[str, Any] = {
        "id": "TRANSFER1",
        "state": "pending",
        "amount": "100.00",
        "direction": "deposit",
        "ach_relationship": RELATIONSHIP_URL,
        "ref_id": REPLY_REF_ID,
        "extra": "synthetic",
    }
    reply.update(overrides)
    return reply


def transfer(
    client: Client, name: str, ach_relationship: object, amount: object
) -> BankTransfer | None:
    """Call the transfer method ``name`` with the two arguments, unchecked by the annotations."""
    method: Any = getattr(client, name)
    return method(ach_relationship, amount)


def form(call: Call) -> dict[str, str]:
    """The decoded form body a recorded call sent."""
    body = sent(call)[2]
    assert isinstance(body, dict)
    return cast("dict[str, str]", body)


def sent_ref_id(http: HttpMock) -> str:
    """The ``ref_id`` the transfer's POST sent, the same on a 401 resend."""
    (ref_id,) = {form(call)["ref_id"] for call in http.calls if call.request.method == "POST"}
    return ref_id


def only_call(http: HttpMock) -> Call:
    """The one request the mock received."""
    assert len(http.calls) == 1
    return http.calls[0]


def assert_no_banking_record(caplog: pytest.LogCaptureFixture) -> None:
    """No record from the banking slot, and none at WARNING or above from the package."""
    records = package_records(caplog)
    assert [r for r in records if r.name.startswith("greenrobin_stocks._banking")] == []
    assert [r for r in records if r.levelno >= logging.WARNING] == []


def assert_not_sent_again(client: Client, http: HttpMock) -> None:
    """The client's next read adds only its own request."""
    http.get(READ_URL, json={"id": "synthetic"})
    before = len(http.calls)

    run_routine(client, request(client._state, "GET", READ_URL))

    added = [(c.request.method, str(c.request.url)) for c in http.calls[before:]]
    assert added == [("GET", READ_URL)]


def notes(error: BaseException) -> list[str]:
    """The notes added to ``error``, ``[]`` when none."""
    return getattr(error, "__notes__", [])


def cancel_once_sent(
    call: Callable[[AsyncClient], Coroutine[Any, Any, object]],
    answered: Mapping[str, object] | None = None,
) -> tuple[asyncio.CancelledError, list[httpx2.Request]]:
    """Cancel ``call`` on a logged-in ``AsyncClient`` once a request ``answered`` lacks is sent.

    ``answered`` maps a URL, with its query, to the JSON a request of it is answered with;
    the first request of any other URL is never answered. Returns the ``CancelledError`` the
    call raised and every request it sent.
    """
    received: list[httpx2.Request] = []
    replies = answered or {}

    async def main() -> asyncio.CancelledError:
        sending = asyncio.Event()

        async def handler(request: httpx2.Request) -> httpx2.Response:
            received.append(request)
            if str(request.url) in replies:
                return httpx2.Response(200, json=replies[str(request.url)])
            sending.set()
            await asyncio.Event().wait()
            raise AssertionError("the request is never answered")

        http = httpx2.AsyncClient(transport=httpx2.MockTransport(handler))
        client = AsyncClient(http_client=http)
        client._state.set_logged_in(True)
        client._state.set_header("Authorization", SYNTHETIC_AUTHORIZATION)
        try:
            task = asyncio.create_task(call(client))
            await sending.wait()
            task.cancel()
            with pytest.raises(asyncio.CancelledError) as raised:
                await task
        finally:
            await http.aclose()
        return raised.value

    return asyncio.run(main()), received


# Which exception a bad number raises on a listing with no single default: every copy says the
# number's checks come first, so a change to their order can't leave one copy behind.
CHECKED_FIRST = (
    "the number is checked against the listing first: one the listing doesn't hold, one matching "
    "two listed numbers only when letter case is ignored, or one naming an IRA or an account whose "
    "type Robinhood didn't send raises ``ValueError`` instead, as every number does when no "
    "account is listed."
)
