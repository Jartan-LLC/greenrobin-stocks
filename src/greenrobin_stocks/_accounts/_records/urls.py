"""The URLs on Robinhood's API host that the account-record reads send their requests to.

Each is a constant, or a builder that puts values in a fixed path: an account number, an
instrument id or an order id, each checked before it is passed. The unified-account read's
URL, on another host, is in ``unified_account``.
"""

from typing import Literal

from greenrobin_stocks._accounts._selection import API, account_url

# The last segment of an order-lot path: the lots the order selected, or those it closed.
OrderLotKind = Literal["selected", "closed"]

USER = f"{API}/user/"
BASIC_INFO = f"{API}/user/basic_info/"
INVESTMENT_PROFILE = f"{API}/user/investment_profile/"
ADDITIONAL_INFO = f"{API}/user/additional_info/"
POSITIONS = f"{API}/positions/"
DIVIDENDS = f"{API}/dividends/"
MARGIN_CALLS = f"{API}/margin/calls/"


def day_trades_url(account_number: str) -> str:
    """The URL of one account's recent day trades, by its checked number."""
    return f"{account_url(account_number)}recent_day_trades/"


def open_lots_url(account_number: str, instrument_id: str) -> str:
    """The URL of one account's open tax lots of one instrument, by checked values."""
    return f"{API}/tax_lots/open/{account_number}/{instrument_id}/"


def order_lots_url(order_id: str, kind: OrderLotKind) -> str:
    """The URL of the tax lots one order selected or closed, by its checked id."""
    return f"{API}/tax_lots/order/{order_id}/{kind}/"
