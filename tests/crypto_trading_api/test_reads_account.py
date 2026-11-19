"""The account read (ST-001 AC-001-1, AC-001-1b's fallback, SD-6) on both clients.

The record shows no answer for keys whose user has no crypto account (CTA-ERR-NO-ACCOUNT),
so the read never returns ``None``: it returns the account or raises.
"""

import inspect
from decimal import Decimal

import pytest

from greenrobin_stocks import (
    AsyncClient,
    Client,
    CryptoApiAccount,
    CryptoApiKeysRefusedError,
    UnreadableFieldError,
)
from greenrobin_stocks._crypto_trading_api.reads import ACCOUNT_PATH
from greenrobin_stocks._crypto_trading_api.signed import OFFICIAL_HOST
from tests.conftest import HttpMock
from tests.crypto_trading_api.support import (
    FAKE_API_KEY,
    FAKE_PRIVATE_KEY,
    FAKE_VERIFY_KEY,
    assert_signed,
)
from tests.harness import HarnessRun

pytestmark = pytest.mark.unit

ACCOUNT = OFFICIAL_HOST + ACCOUNT_PATH
# The record's v1 shape, synthetic values.
PAYLOAD = {
    "account_number": "synthetic-crypto-0001",
    "status": "active",
    "buying_power": "1234.5600",
    "buying_power_currency": "USD",
    "is_subject_to_tax_withholding": False,
    "tax_withholding_status": None,
    "undeclared": "synthetic-undeclared",
}


def keyed(client: Client) -> Client:
    client.set_crypto_api_keys(FAKE_API_KEY, FAKE_PRIVATE_KEY)
    return client


def test_the_account_read_is_one_signed_get_and_one_model(
    client: Client, harness_run: HarnessRun, http: HttpMock
):
    http.get(ACCOUNT, json=PAYLOAD)

    account = keyed(client).get_crypto_api_account()

    assert isinstance(account, CryptoApiAccount)
    assert account.account_number == "synthetic-crypto-0001"
    assert account.status == "active"
    assert account.buying_power is not None
    assert account.buying_power.as_tuple() == Decimal("1234.5600").as_tuple()
    assert account.buying_power_currency == "USD"
    assert account.is_subject_to_tax_withholding is False
    assert account.tax_withholding_status is None
    assert account.raw == PAYLOAD
    (call,) = http.calls
    assert call.request.method == "GET"
    assert str(call.request.url) == ACCOUNT
    assert call.request.content == b""
    assert_signed(
        call.request, api_key=FAKE_API_KEY, verify_key=FAKE_VERIFY_KEY, now=harness_run.clock.now()
    )


@pytest.mark.parametrize("cls", [Client, AsyncClient])
def test_the_account_read_is_annotated_without_none(cls: type[Client] | type[AsyncClient]):
    annotation = inspect.signature(cls.get_crypto_api_account, eval_str=True).return_annotation

    assert annotation is CryptoApiAccount


@pytest.mark.parametrize("answer", [[], ["synthetic"], "synthetic", 5])
def test_an_answer_that_isnt_an_object_raises_naming_the_model(
    client: Client, http: HttpMock, answer: object
):
    http.get(ACCOUNT, json=answer)

    with pytest.raises(UnreadableFieldError, match=r"^CryptoApiAccount: expected"):
        keyed(client).get_crypto_api_account()


def test_keys_without_a_crypto_account_get_the_refusal_raised(client: Client, http: HttpMock):
    http.get(
        ACCOUNT, status=401, body="An API credential matching the passed in api key was not found."
    )

    with pytest.raises(CryptoApiKeysRefusedError) as raised:
        keyed(client).get_crypto_api_account()

    assert raised.value.status == 401
    assert len(http.calls) == 1
