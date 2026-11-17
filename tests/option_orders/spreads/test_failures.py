"""The order POST's failures (AC-002-10, AC-002-10b), the answer's reading, and what a
spread logs and says (no account number leaks, no record of the sub-package's own).

Each failure case runs on ``order_option_spread`` and on a wrapper, on both clients, and
counts the POSTs: the order is never sent twice.
"""

import logging
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    Client,
    ConnectionFailedError,
    RequestRefusedError,
    RequestTimeoutError,
    UnreadableFieldError,
)
from tests.conftest import HttpMock, posts
from tests.option_orders.spreads.support import (
    ACCOUNT_URLS,
    FOREIGN_ID,
    NUMBERS,
    SECOND,
    answer_account,
    answer_by_id,
    answer_contract_lookups,
    answer_listing,
    answer_post,
    answer_spread,
    contract_leg,
    contract_legs,
    id_leg,
)
from tests.request.leak_check import leak_check

pytestmark = pytest.mark.unit

NAMES = ["order_option_spread", "order_option_credit_spread"]


def place(client: Client, name: str, **keywords: Any) -> object:
    leading: tuple[object, ...] = ("aapl", 2, "debit", "0.35")
    if name != "order_option_spread":
        leading = ("aapl", 2, "0.35")
    return getattr(client, name)(*leading, **{"spread": contract_legs(), **keywords})


def answer_all_but_the_post(http: HttpMock) -> None:
    answer_contract_lookups(http)
    answer_listing(http)


@pytest.mark.parametrize("name", NAMES)
def test_a_refused_post_raises_with_robinhoods_status_and_body_after_one_post(
    client: Client, http: HttpMock, name: str
):
    answer_all_but_the_post(http)
    answer_post(http, status=400, json={"detail": "synthetic refusal"})

    with pytest.raises(RequestRefusedError) as raised:
        place(client, name)

    assert (raised.value.status, raised.value.body) == (400, {"detail": "synthetic refusal"})
    assert len(posts(http)) == 1


@pytest.mark.parametrize(
    ("reply", "error"),
    [
        ({"status": 500, "json": {"detail": "synthetic"}}, RequestRefusedError),
        ({"body": httpx2.ReadTimeout("synthetic")}, RequestTimeoutError),
        ({"body": httpx2.ConnectError("synthetic")}, ConnectionFailedError),
    ],
    ids=["500", "read-timeout", "connect-error"],
)
@pytest.mark.parametrize("name", NAMES)
def test_a_server_error_timeout_or_transport_error_raises_after_one_post(
    client: Client, http: HttpMock, name: str, reply: dict[str, Any], error: type[Exception]
):
    answer_all_but_the_post(http)
    answer_post(http, **reply)

    with pytest.raises(error):
        place(client, name)

    assert len(posts(http)) == 1


@pytest.mark.parametrize(
    "reply", [{"status": 204, "body": b""}, {"json": []}], ids=["empty-2xx", "not-an-object"]
)
@pytest.mark.parametrize("name", NAMES)
def test_an_answer_that_is_not_an_order_is_unreadable_after_one_post(
    client: Client, http: HttpMock, name: str, reply: dict[str, Any]
):
    answer_all_but_the_post(http)
    answer_post(http, **reply)

    with pytest.raises(UnreadableFieldError):
        place(client, name)

    assert len(posts(http)) == 1


# What a spread logs and says

PLANTED = (*NUMBERS, *ACCOUNT_URLS)


def test_a_refused_post_for_a_given_account_leaks_no_account_number(client: Client, http: HttpMock):
    answer_contract_lookups(http)
    answer_account(http, SECOND)
    answer_post(http, SECOND, status=400, json={"detail": "synthetic refusal"})

    with pytest.raises(RequestRefusedError), leak_check(*PLANTED):
        place(client, "order_option_spread", account_number=SECOND)


def test_a_rule_refusal_leaks_no_account_number(client: Client, http: HttpMock):
    answer_contract_lookups(http)
    answer_by_id(http, FOREIGN_ID)
    answer_account(http, SECOND)
    legs = [contract_leg(), id_leg(FOREIGN_ID, action="sell")]

    with pytest.raises(ValueError, match="'MSFT'"), leak_check(*PLANTED):
        place(client, "order_option_debit_spread", spread=legs, account_number=SECOND)


def test_a_spread_logs_nothing_of_its_own(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture
):
    answer_spread(http)

    with caplog.at_level(logging.DEBUG):
        place(client, "order_option_spread")

    assert caplog.records
    assert [
        r.name for r in caplog.records if r.name.startswith("greenrobin_stocks._option_orders")
    ] == []


def test_every_request_of_a_spread_is_served_by_the_suite_mock(client: Client, http: HttpMock):
    answer_spread(http)

    place(client, "order_option_spread")

    assert http.unmatched() == []
    assert len(http.calls) == 6
