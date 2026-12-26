"""The crypto account: a model, ``None`` with no crypto account, several or a failure raising."""

import inspect
import re
from datetime import UTC, datetime, timedelta, timezone

import pytest

from greenrobin_stocks import (
    Client,
    CryptoAccount,
    MultipleProductAccountsError,
    UnreadableFieldError,
)
from tests.conftest import HttpMock
from tests.crypto.support import (
    ACCOUNT_ID,
    ACCOUNTS_URL,
    PAGE_FAILURES,
    USER_ID,
    Failure,
    account,
    assert_not_logged_instead,
    fixture,
    page,
    sent_requests,
    watch_logs,
)
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit


# A crypto account reads as a model


def test_a_crypto_account_reads_as_a_model(client: Client, http: HttpMock):
    payload = account(status_reason_code="", extra_field="kept")
    http.get(ACCOUNTS_URL, query={}, json=page(payload))

    result = client.load_crypto_profile()

    assert isinstance(result, CryptoAccount)
    assert result.id == ACCOUNT_ID
    assert result.user_id == USER_ID
    assert result.status == "active"
    assert result.status_reason_code is None
    assert result.apex_account_number == "SYNTHETIC1"
    assert result.rhs_account_number == "SYNTHETIC2"
    assert result.created_at == datetime(
        2026, 1, 2, 3, 4, 5, 123456, tzinfo=timezone(timedelta(hours=-5))
    )
    assert result.updated_at == datetime(2026, 2, 3, 4, 5, 6, tzinfo=UTC)
    assert result.raw == payload
    assert result.raw["extra_field"] == "kept"
    assert sent_requests(http) == [("GET", ACCOUNTS_URL)]


# Several crypto accounts raise, counted over every page


def test_two_crypto_accounts_raise_after_the_account_read(client: Client, http: HttpMock):
    http.get(ACCOUNTS_URL, query={}, json=page(account(), account(id="second")))

    with pytest.raises(MultipleProductAccountsError) as raised:
        client.load_crypto_profile()

    assert (raised.value.product, raised.value.listed) == ("crypto", 2)
    assert sent_requests(http) == [("GET", ACCOUNTS_URL)]


def test_crypto_accounts_on_different_pages_are_counted_together(client: Client, http: HttpMock):
    next_page = f"{ACCOUNTS_URL}?cursor=synthetic-page-2"
    http.get(ACCOUNTS_URL, query={}, json={**page(account()), "next": next_page})
    http.get(next_page, json=page(account(id="second")))

    with pytest.raises(MultipleProductAccountsError) as raised:
        client.load_crypto_profile()

    assert raised.value.listed == 2
    assert sent_requests(http) == [("GET", ACCOUNTS_URL), ("GET", ACCOUNTS_URL)]


def test_a_listing_whose_one_entry_is_null_fails_the_build(client: Client, http: HttpMock):
    http.get(ACCOUNTS_URL, query={}, json=page(None))

    with pytest.raises(
        UnreadableFieldError,
        match=rf"^CryptoAccount: expected a JSON object; {re.escape(ANSWER_CLAUSE)}$",
    ):
        client.load_crypto_profile()

    assert sent_requests(http) == [("GET", ACCOUNTS_URL)]


# No crypto account reads None


def test_no_crypto_account_reads_none(client: Client, http: HttpMock):
    http.get(ACCOUNTS_URL, query={}, json=fixture("load_crypto_profile"))

    assert client.load_crypto_profile() is None


def test_the_return_annotation_includes_none():
    returns = inspect.signature(Client.load_crypto_profile).return_annotation

    assert returns == CryptoAccount | None


# A failed accounts read raises, never None


@pytest.mark.parametrize("failure", PAGE_FAILURES)
def test_a_failed_accounts_read_raises(
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    failure: Failure,
):
    reply, expected = failure
    watch_logs(caplog)
    http.get(ACCOUNTS_URL, query={}, **reply)

    with pytest.raises(expected) as raised:
        client.load_crypto_profile()

    if "status" in reply:
        assert raised.value.status == reply["status"]
    assert_not_logged_instead(caplog)
