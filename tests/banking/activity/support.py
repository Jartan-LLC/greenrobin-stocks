"""Shared values for the activity cases: the reads' URLs, fixture copies and synthetic pages.

Every payload is a copy of a captured fixture (synthetic values) or a synthetic record
built here. The URLs are written out apart from the library's own, so a test pins the URL
each read sends to.
"""

from pathlib import Path
from typing import Any

from greenrobin_stocks import (
    CardTransaction,
    Client,
    InterestPayment,
    MarginInterestCharge,
    NotificationDevice,
    Referral,
    StockLoanPayment,
    SubscriptionFee,
)
from greenrobin_stocks._models.base import Model
from tests.conftest import Call, HttpMock
from tests.shared_fixtures import read_fixture

FIXTURES = Path(__file__).parent / "fixtures"

CARD_TRANSACTIONS_URL = "https://minerva.robinhood.com/history/transactions/"
STOCK_LOAN_PAYMENTS_URL = "https://api.robinhood.com/accounts/stock_loan_payments/"
INTEREST_PAYMENTS_URL = "https://api.robinhood.com/accounts/sweeps/"
MARGIN_INTEREST_URL = "https://api.robinhood.com/cash_journal/margin_interest_charges/"
SUBSCRIPTION_FEES_URL = "https://api.robinhood.com/subscription/subscription_fees/"
REFERRALS_URL = "https://api.robinhood.com/midlands/referral/"
NOTIFICATION_DEVICES_URL = "https://api.robinhood.com/notifications/devices/"

# Each read: its method name, the URL it reads and the model of each record.
READS: list[tuple[str, str, type[Model]]] = [
    ("get_card_transactions", CARD_TRANSACTIONS_URL, CardTransaction),
    ("get_stock_loan_payments", STOCK_LOAN_PAYMENTS_URL, StockLoanPayment),
    ("get_interest_payments", INTEREST_PAYMENTS_URL, InterestPayment),
    ("get_margin_interest", MARGIN_INTEREST_URL, MarginInterestCharge),
    ("get_subscription_fees", SUBSCRIPTION_FEES_URL, SubscriptionFee),
    ("get_referrals", REFERRALS_URL, Referral),
    ("get_notification_devices", NOTIFICATION_DEVICES_URL, NotificationDevice),
]
READ_NAMES = [name for name, _, _ in READS]


def fixture(name: str) -> dict[str, Any]:
    """A fresh copy of the captured page of the read ``name``, so a test may change it."""
    return read_fixture(FIXTURES / name / "001.json")


def first_record(name: str) -> dict[str, Any]:
    """A fresh copy of the first record of the captured page of the read ``name``."""
    return fixture(name)["results"][0]


def page(results: list[Any], next_link: str | None = None) -> dict[str, Any]:
    """A synthetic page holding ``results``, linking to ``next_link``."""
    return {"next": next_link, "previous": None, "results": results}


def call(client: Client, name: str) -> list[Any]:
    """Call the read ``name`` on ``client``."""
    method: Any = getattr(client, name)
    return method()


def only_get(http: HttpMock, url: str) -> Call:
    """The one request the mock received: a GET to ``url`` with no query string."""
    assert len(http.calls) == 1
    return assert_first_get(http.calls[0], url)


def assert_first_get(sent: Call, url: str) -> Call:
    """A recorded call is a GET to ``url`` with no query string at all."""
    assert sent.request.method == "GET"
    assert str(sent.request.url) == url
    assert sent.request.url.query == b""
    return sent
