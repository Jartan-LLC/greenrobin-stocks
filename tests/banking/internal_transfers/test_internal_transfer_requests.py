"""A transfer between accounts sends the recorded requests, in order, and nothing else.

The listing, the transfer accounts and the validation are GETs; pre-create and create are POSTs
with the same body. Each side is sent by its transfer account's ``account_id``, never by its
number, and the amount with exactly two places. The call returns create's reply as an
``InternalTransfer``, a reply carrying a follow-up included.
"""

import json
import uuid
from decimal import Decimal
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import pytest

from greenrobin_stocks import Client, InternalTransfer
from greenrobin_stocks._request import install_session_hook
from tests.banking.internal_transfers.support import (
    ALL_FIVE,
    CREATE_URL,
    FROM_ACCOUNT_ID,
    FROM_NUMBER,
    LISTING_FULL_URL,
    PRE_CREATE_URL,
    TO_ACCOUNT_ID,
    TO_NUMBER,
    TRANSFER_ACCOUNTS_URL,
    TRANSFER_ID,
    VALIDATION_URL,
    create_reply,
    external,
    listed,
    listing,
    offered,
    offered_page,
    register,
    requests_sent,
    transfer,
)
from tests.banking.support import watch_logs
from tests.banking.transfers.support import assert_no_banking_record
from tests.conftest import Call, HttpMock
from tests.harness import SYNTHETIC_AUTHORIZATION
from tests.request.support import RENEWED_AUTHORIZATION, RecordingHook, renew

pytestmark = pytest.mark.unit

BODY_KEYS = {"id", "additional_data", "amount", "currency", "frequency", "source", "sink"}


def body_of(call: Call) -> dict[str, Any]:
    """The JSON body a recorded POST sent."""
    return json.loads(call.request.content)


def posts(http: HttpMock) -> list[Call]:
    """Every POST the mock received, in order."""
    return [call for call in http.calls if call.request.method == "POST"]


def validation_query(http: HttpMock) -> dict[str, str]:
    """The query of the one validation GET."""
    (call,) = [c for c in http.calls if str(c.request.url).startswith(VALIDATION_URL)]
    return dict(parse_qsl(urlsplit(str(call.request.url)).query))


def test_a_transfer_sends_the_requests_in_order_and_returns_creates_reply(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture
):
    watch_logs(caplog)
    register(http)

    result = transfer(client, "1")

    assert requests_sent(http) == ALL_FIVE
    assert isinstance(result, InternalTransfer)
    assert result.transfer_id == TRANSFER_ID
    assert result.raw == create_reply()
    assert_no_banking_record(caplog)


def test_the_validation_query_names_each_side_by_its_transfer_account_id(
    client: Client, http: HttpMock
):
    register(http)

    transfer(client, "1")

    assert validation_query(http) == {
        "direction": "TRANSFER_DIRECTION_INTERNAL",
        "state": "TRANSFER_STATE_EDIT",
        "amount.amount": "1.00",
        "amount.currency": "USD",
        "source.id": FROM_ACCOUNT_ID,
        "sink.id": TO_ACCOUNT_ID,
    }


def test_both_posts_send_the_same_body_naming_each_side_by_its_account_id(
    client: Client, http: HttpMock
):
    register(http)

    transfer(client, "1")

    pre_create, create = posts(http)
    assert (str(pre_create.request.url), str(create.request.url)) == (PRE_CREATE_URL, CREATE_URL)
    body = body_of(pre_create)
    assert body_of(create) == body
    assert set(body) == BODY_KEYS
    assert {k: v for k, v in body.items() if k != "id"} == {
        "additional_data": {"entry_point": 5},
        "amount": "1.00",
        "currency": "usd",
        "frequency": "once",
        "source": {"id": FROM_ACCOUNT_ID, "type": "rhs"},
        "sink": {"id": TO_ACCOUNT_ID, "type": "rhs"},
    }
    assert uuid.UUID(body["id"]).version == 4
    assert FROM_NUMBER not in json.dumps(body)
    assert TO_NUMBER not in json.dumps(body)


def test_each_call_sends_a_new_id(client: Client, http: HttpMock):
    register(http)
    register(http)

    transfer(client, "1")
    transfer(client, "1")

    ids = [body_of(call)["id"] for call in posts(http)]
    assert len(ids) == 4
    assert ids[0] == ids[1]
    assert ids[2] == ids[3]
    assert ids[0] != ids[2]


@pytest.mark.parametrize(
    ("amount", "sent"),
    [
        (1, "1.00"),
        ("0.5", "0.50"),
        ("12.34", "12.34"),
        (Decimal("1E+2"), "100.00"),
        ("1e3", "1000.00"),
    ],
    ids=["int", "one-place", "two-places", "exponent", "exponent-string"],
)
def test_the_amount_is_sent_with_exactly_two_places(
    client: Client, http: HttpMock, amount: object, sent: str
):
    register(http)

    transfer(client, amount)

    assert validation_query(http)["amount.amount"] == sent
    assert {body_of(call)["amount"] for call in posts(http)} == {sent}


# A lettered source account, so the source side has a spelling to resolve too.
LETTERED_FROM = "5QR00001"


@pytest.mark.parametrize("side", ["source", "sink"])
def test_a_number_given_in_another_letter_case_is_matched_in_the_listings_spelling(
    client: Client, http: HttpMock, side: str
):
    register(
        http,
        accounts=listing(listed(LETTERED_FROM), listed(TO_NUMBER)),
        transfer_accounts=offered_page(
            offered(LETTERED_FROM, FROM_ACCOUNT_ID), offered(TO_NUMBER, TO_ACCOUNT_ID)
        ),
    )
    given = {
        "source": (LETTERED_FROM.lower(), TO_NUMBER),
        "sink": (LETTERED_FROM, TO_NUMBER.lower()),
    }

    result = transfer(client, "1", *given[side])

    assert (validation_query(http)["source.id"], validation_query(http)["sink.id"]) == (
        FROM_ACCOUNT_ID,
        TO_ACCOUNT_ID,
    )
    assert requests_sent(http) == ALL_FIVE
    assert result.transfer_id == TRANSFER_ID


def test_two_listed_spellings_differing_only_in_case_are_two_accounts(
    client: Client, http: HttpMock
):
    lower = TO_NUMBER.lower()
    register(
        http,
        accounts=listing(listed(TO_NUMBER), listed(lower)),
        transfer_accounts=offered_page(
            offered(TO_NUMBER, TO_ACCOUNT_ID), offered(lower, FROM_ACCOUNT_ID)
        ),
    )

    transfer(client, "1", from_account_number=lower, to_account_number=TO_NUMBER)

    assert (validation_query(http)["source.id"], validation_query(http)["sink.id"]) == (
        FROM_ACCOUNT_ID,
        TO_ACCOUNT_ID,
    )


def test_every_page_of_the_transfer_accounts_is_read(client: Client, http: HttpMock):
    second = f"{TRANSFER_ACCOUNTS_URL}?cursor=page2"
    register(
        http,
        transfer_accounts=offered_page(offered(FROM_NUMBER, FROM_ACCOUNT_ID), next_url=second),
    )
    http.get(second, json=offered_page(offered(TO_NUMBER, TO_ACCOUNT_ID)))

    transfer(client, "1")

    assert ("GET", second) in [(c.request.method, str(c.request.url)) for c in http.calls]
    assert validation_query(http)["sink.id"] == TO_ACCOUNT_ID


def test_an_unrelated_transfer_account_with_null_values_doesnt_stop_the_transfer(
    client: Client, http: HttpMock
):
    odd = {**external("3333", "ach"), "account_id": None, "type": None}
    register(
        http,
        transfer_accounts=offered_page(
            offered(FROM_NUMBER, FROM_ACCOUNT_ID), odd, offered(TO_NUMBER, TO_ACCOUNT_ID)
        ),
    )

    result = transfer(client, "1")

    assert result.transfer_id == TRANSFER_ID
    assert requests_sent(http) == ALL_FIVE


def test_the_listing_is_read_once_for_both_accounts(client: Client, http: HttpMock):
    register(http)

    transfer(client, "1")

    assert [str(c.request.url) for c in http.calls].count(LISTING_FULL_URL) == 1


@pytest.mark.parametrize(
    ("url", "sent_urls"),
    [
        (PRE_CREATE_URL, [PRE_CREATE_URL, PRE_CREATE_URL, CREATE_URL]),
        (CREATE_URL, [PRE_CREATE_URL, CREATE_URL, CREATE_URL]),
    ],
    ids=["pre-create", "create"],
)
def test_a_post_answered_401_is_resent_once_with_the_same_body(
    client: Client, http: HttpMock, url: str, sent_urls: list[str]
):
    hook = RecordingHook(http, unauthorized=renew)
    install_session_hook(client._state, hook)
    http.post(url, status=401, json={"detail": "synthetic"})
    register(http)

    result = transfer(client, "1")

    sent = posts(http)
    assert [str(call.request.url) for call in sent] == sent_urls
    assert [body_of(call) for call in sent] == [body_of(sent[0])] * len(sent)
    assert [record for record in hook.records if record[0] == "401"] == [
        ("401", SYNTHETIC_AUTHORIZATION)
    ]
    first, second = [call for call in sent if str(call.request.url) == url]
    assert first.request.headers["Authorization"] == SYNTHETIC_AUTHORIZATION
    assert second.request.headers["Authorization"] == RENEWED_AUTHORIZATION
    assert result.transfer_id == TRANSFER_ID


# A create reply with a transfer id is returned whatever else it holds; the follow-up keys
# stay in ``.raw`` (no such reply has been recorded).


@pytest.mark.parametrize(
    "follow_up",
    [
        {"post_transfer_action": {"type": "synthetic"}},
        {"verification_workflow": {"id": "synthetic"}},
    ],
    ids=["post-transfer-action", "verification-workflow"],
)
def test_a_create_reply_with_a_transfer_id_and_a_follow_up_is_returned(
    client: Client, http: HttpMock, follow_up: dict[str, object]
):
    reply = create_reply(**follow_up)
    register(http, create=reply)

    result = transfer(client, "1")

    assert result.transfer_id == TRANSFER_ID
    assert result.raw == reply
