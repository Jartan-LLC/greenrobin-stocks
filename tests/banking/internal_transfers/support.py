"""Shared values for the internal transfer cases: a listing, transfer accounts and replies.

Every value is synthetic. The shapes copy the recorded ones (key names and JSON types): the
transfer-accounts entries, the validation answer, the pre-create answer and the create reply.
Each side's ``account_id`` differs from its account number and from the other side's, so a case
shows which field is sent. The URLs are written out apart from the library's own, so a test
pins the URL a call sends to, and the messages are copied as literals, so a test pins their
text. Failure answers (refusals, follow-ups, unreadable shapes) are synthetic: no such answer
has been recorded, so the cases pin the library's rule, not Robinhood's shape.
"""

import asyncio
from collections.abc import Mapping
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import AsyncClient, Client, InternalTransfer
from greenrobin_stocks._core import set_logged_in
from tests.banking.transfers.listing import LISTING_QUERY, LISTING_URL
from tests.conftest import API, HttpMock
from tests.harness import SYNTHETIC_AUTHORIZATION

BONFIRE = "https://bonfire.robinhood.com"
TRANSFER_ACCOUNTS_URL = f"{BONFIRE}/transfer/accounts/"
VALIDATION_URL = f"{API}/bff-mm/transfer/validation"
PRE_CREATE_URL = f"{BONFIRE}/transfer/pre_create/"
CREATE_URL = f"{BONFIRE}/transfer/create/"
LISTING_FULL_URL = f"{LISTING_URL}?{LISTING_QUERY}"

FROM_NUMBER = "930000001"
TO_NUMBER = "5QR00002"
ROTH_NUMBER = "930000003"
TRADITIONAL_NUMBER = "930000004"
UNLISTED_NUMBER = "930000009"
FROM_ACCOUNT_ID = "tra-0000000000000001"
TO_ACCOUNT_ID = "tra-0000000000000002"
TRANSFER_ID = "88888888-8888-4888-8888-888888888888"

FROM = "from_account_number"
TO = "to_account_number"
SIDES = [FROM, TO]

LISTING_GET = ("GET", LISTING_FULL_URL)
OFFERED_GET = ("GET", TRANSFER_ACCOUNTS_URL)

SAME_MESSAGE = "from_account_number and to_account_number name the same account"
ZERO_MESSAGE = "amount must be greater than zero"
PLACES_MESSAGE = "amount takes at most two decimal places as written; the library doesn't round it"
MADE_NOTE = "The transfer may have been made: read get_unified_transfers() before trying again."
MAY_HAVE = "the transfer may have been made: read get_unified_transfers() before trying again"
NOT_SENT = "the transfer's create request wasn't sent"
OFFERED_DETAIL = (
    "an entry of the transfer accounts can't be read; only reads were sent, so no money has moved"
)
VALIDATION_DETAIL = (
    "Robinhood's transfer validation didn't accept the transfer, or its answer can't be used; "
    f"{NOT_SENT}"
)
ACTION_DETAIL = f"Robinhood asks for an action the library can't take; {NOT_SENT}"
PRE_CREATE_DETAIL = f"the pre-create answer can't be used; {NOT_SENT}"


def type_message(side: str) -> str:
    """The ``TypeError`` an account number that isn't a ``str`` raises, naming ``side``."""
    return f"{side} must be a string of ASCII letters and digits"


def format_message(side: str) -> str:
    """The ``ValueError`` an account number of the wrong form raises, naming ``side``."""
    return f"{side} must be a non-empty string of ASCII letters and digits only"


def unlisted_message(side: str) -> str:
    """The ``ValueError`` an unlisted account number raises, naming ``side``."""
    return f"{side} isn't one of the accounts Robinhood lists for this login"


def case_message(side: str) -> str:
    """The ``ValueError`` a number matching two spellings only ignoring case raises."""
    return f"{side} matches more than one listed account when letter case is ignored"


def ira_message(side: str) -> str:
    """The ``ValueError`` a retirement account raises, naming ``side``."""
    return (
        f"{side} names a retirement account (IRA): transfers into or out of an IRA aren't supported"
    )


def untyped_message(side: str) -> str:
    """The ``ValueError`` an account Robinhood sends no type for raises, naming ``side``."""
    return (
        f"{side} names an account whose type Robinhood didn't send, so it can't be shown "
        "not to be an IRA"
    )


def not_individual_message(side: str) -> str:
    """The ``ValueError`` an account that isn't individual raises, naming ``side``."""
    return (
        f"{side} isn't an individual brokerage account: this method transfers only between "
        "individual accounts"
    )


def not_offered_message(side: str) -> str:
    """The ``ValueError`` an account the transfer accounts don't offer raises, naming ``side``."""
    return f"{side} names an account not offered for transfers between accounts"


def listed(number: str, account_type: str | None = "individual", **extra: Any) -> dict[str, Any]:
    """A listing entry: ``number``, typed ``account_type`` (left out for ``None``)."""
    entry: dict[str, Any] = {
        "url": f"{API}/accounts/{number}/",
        "account_number": number,
        "type": "cash",
        "is_default": number == FROM_NUMBER,
        **extra,
    }
    if account_type is not None:
        entry["brokerage_account_type"] = account_type
    return entry


def listing(*entries: dict[str, Any]) -> dict[str, Any]:
    """One listing page: ``entries``, or two individual accounts and the two IRAs."""
    results = list(entries) or [
        listed(FROM_NUMBER),
        listed(TO_NUMBER),
        listed(ROTH_NUMBER, "ira_roth"),
        listed(TRADITIONAL_NUMBER, "ira_traditional"),
    ]
    return {"next": None, "previous": None, "results": results}


def offered(number: str, account_id: object, kind: object = "rhs", **extra: Any) -> dict[str, Any]:
    """A transfer-accounts entry of the recorded shape for ``number``."""
    entry: dict[str, Any] = {
        "account_id": account_id,
        "account_name": "synthetic",
        "account_number": number,
        "id": f"rhs-{number}",
        "is_external": False,
        "is_deposits_enabled": True,
        "is_withdrawals_enabled": True,
        "type": kind,
        "withdrawable_cash": "1000.00",
        **extra,
    }
    return entry


def external(number: str, kind: str) -> dict[str, Any]:
    """An external transfer-accounts entry (a linked bank or a card), with no account id."""
    return offered(number, None, kind, is_external=True, withdrawable_cash=None)


def offered_page(*entries: dict[str, Any], next_url: str | None = None) -> dict[str, Any]:
    """A transfer-accounts page: ``entries``, or both sides, the two IRAs and two external ones."""
    results = list(entries) or [
        offered(FROM_NUMBER, FROM_ACCOUNT_ID),
        offered(TO_NUMBER, TO_ACCOUNT_ID),
        offered(ROTH_NUMBER, "tra-0000000000000003", "ira_roth"),
        offered(TRADITIONAL_NUMBER, "tra-0000000000000004", "ira_traditional"),
        external("1111", "ach"),
        external("2222", "dcf"),
    ]
    return {"next": next_url, "results": results}


def create_reply(**overrides: Any) -> dict[str, Any]:
    """A create reply of the recorded shape: the id, null follow-ups and one display page."""
    reply: dict[str, Any] = {
        "transfer_id": TRANSFER_ID,
        "post_transfer_action": None,
        "survey_name": None,
        "post_transfer_pages": [
            {
                "type": "detail_confirmation",
                "data": {
                    "title": "synthetic",
                    "subtitle": "synthetic",
                    "items": [{"title": "synthetic"}],
                    "primary_button": {"type": "primary"},
                    "amount": None,
                    "transfer_id": None,
                    "logging_identifier": None,
                    "additional_detail_alert": None,
                    "additional_detail_markdown": None,
                },
            }
        ],
    }
    reply.update(overrides)
    return reply


def register(  # noqa: PLR0913 -- one keyword per request of the call
    http: HttpMock,
    *,
    accounts: dict[str, Any] | None = None,
    transfer_accounts: dict[str, Any] | None = None,
    validation: object = None,
    pre_create: object = None,
    create: object = None,
) -> None:
    """Register an answer to each request the call sends; ``None`` gives the recorded success."""
    http.get(LISTING_FULL_URL, json=listing() if accounts is None else accounts)
    http.get(
        TRANSFER_ACCOUNTS_URL,
        json=offered_page() if transfer_accounts is None else transfer_accounts,
    )
    http.get(VALIDATION_URL, json={"isSuccess": True} if validation is None else validation)
    http.post(
        PRE_CREATE_URL, json={"pre_transfer_actions": []} if pre_create is None else pre_create
    )
    http.post(CREATE_URL, json=create_reply() if create is None else create)


def transfer(
    client: Client,
    amount: object = "1",
    from_account_number: object = FROM_NUMBER,
    to_account_number: object = TO_NUMBER,
) -> InternalTransfer:
    """Call ``transfer_funds_between_accounts``, unchecked by the annotations."""
    method: Any = client.transfer_funds_between_accounts
    return method(
        amount, from_account_number=from_account_number, to_account_number=to_account_number
    )


def requests_sent(http: HttpMock) -> list[tuple[str, str]]:
    """Every request the mock received, as (method, URL without its query), in order."""
    return [
        (call.request.method, str(call.request.url).split("?", 1)[0])
        if not str(call.request.url).startswith(LISTING_URL)
        else (call.request.method, str(call.request.url))
        for call in http.calls
    ]


READS = [LISTING_GET, OFFERED_GET, ("GET", VALIDATION_URL)]
ALL_FIVE = [*READS, ("POST", PRE_CREATE_URL), ("POST", CREATE_URL)]


def notes(error: BaseException) -> list[str]:
    """The notes added to ``error``, ``[]`` when none."""
    return getattr(error, "__notes__", [])


def cancel_when_sent(pending: str) -> tuple[asyncio.CancelledError, list[httpx2.Request]]:
    """Cancel a logged-in ``AsyncClient`` transfer once its request to ``pending`` is sent.

    Every request before it gets the recorded success; the request to ``pending`` (a URL
    without its query) is never answered. Returns the ``CancelledError`` and every request
    sent.
    """
    received: list[httpx2.Request] = []
    answers: Mapping[str, object] = {
        LISTING_URL: listing(),
        TRANSFER_ACCOUNTS_URL: offered_page(),
        VALIDATION_URL: {"isSuccess": True},
        PRE_CREATE_URL: {"pre_transfer_actions": []},
        CREATE_URL: create_reply(),
    }

    async def main() -> asyncio.CancelledError:
        sending = asyncio.Event()

        async def handler(request: httpx2.Request) -> httpx2.Response:
            received.append(request)
            path = str(request.url).split("?", 1)[0]
            if path != pending:
                return httpx2.Response(200, json=answers[path])
            sending.set()
            await asyncio.Event().wait()
            raise AssertionError("the request is never answered")

        http = httpx2.AsyncClient(transport=httpx2.MockTransport(handler))
        client = AsyncClient(http_client=http)
        set_logged_in(client._state, True)
        client._state.set_header("Authorization", SYNTHETIC_AUTHORIZATION)
        method: Any = client.transfer_funds_between_accounts
        try:
            task = asyncio.ensure_future(
                method("1", from_account_number=FROM_NUMBER, to_account_number=TO_NUMBER)
            )
            await sending.wait()
            task.cancel()
            with pytest.raises(asyncio.CancelledError) as raised:
                await task
        finally:
            await http.aclose()
        return raised.value

    return asyncio.run(main()), received
