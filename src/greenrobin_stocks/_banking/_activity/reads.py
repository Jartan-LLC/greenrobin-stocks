"""The activity reads' URLs and their one routine: every page, then one model per record."""

from typing import Final, TypeVar

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._models.base import Model, build
from greenrobin_stocks._request import paginate

CARD_TRANSACTIONS_URL: Final[str] = "https://minerva.robinhood.com/history/transactions/"
STOCK_LOAN_PAYMENTS_URL: Final[str] = "https://api.robinhood.com/accounts/stock_loan_payments/"
INTEREST_PAYMENTS_URL: Final[str] = "https://api.robinhood.com/accounts/sweeps/"
MARGIN_INTEREST_URL: Final[str] = "https://api.robinhood.com/cash_journal/margin_interest_charges/"
SUBSCRIPTION_FEES_URL: Final[str] = "https://api.robinhood.com/subscription/subscription_fees/"
REFERRALS_URL: Final[str] = "https://api.robinhood.com/midlands/referral/"
NOTIFICATION_DEVICES_URL: Final[str] = "https://api.robinhood.com/notifications/devices/"

M = TypeVar("M", bound=Model)


def read_records(state: ClientState, url: str, model: type[M]) -> Routine[list[M]]:
    """Read every page from ``url`` and build one ``model`` per record, in page order.

    No query string is sent: the first GET is ``url`` as given, and each later page is its
    ``next`` link. Records are built only after the last page, so a failed page raises the
    request path's exception and an unreadable record raises ``UnreadableFieldError``;
    neither returns a list.
    """
    items = yield from paginate(state, url)
    return [build(model, item) for item in items]
