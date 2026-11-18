"""Synthetic event-contract payloads in the shape of the finding's ``## Event contracts`` quote.

Every id and value is made up. The shape keeps the ``#### quote`` entry of
``specs/release-4.0.0/futures-and-event-contracts.md``: a ``data`` list whose items hold the
quote under their own ``data`` key, or are the quote itself.
"""

from typing import Any

QUOTES_URL = "https://api.robinhood.com/marketdata/event/contract/quotes/v1/"

CONTRACT_ID = "e0e0e0e0-0000-4000-8000-000000000001"
SECOND_ID = "e0e0e0e0-0000-4000-8000-000000000002"


def quote(contract_id: str = CONTRACT_ID, **fields: Any) -> dict[str, Any]:
    """An event-contract quote; ``yes_ask_price`` a JSON number below $1, as the finding shows."""
    return {
        "instrument_id": contract_id,
        "symbol": "SYNTHETIC-YES",
        "yes_ask_price": 0.37,
        "updated_at": "2026-11-18T15:04:05Z",
        "synthetic_extra": "kept in raw",
        **fields,
    }


def quotes_answer(*items: Any) -> dict[str, Any]:
    """A ``#### quote`` answer: a ``data`` list."""
    return {"data": list(items)}


# ST-002: the account, positions and orders entries.

API = "https://api.robinhood.com"
ACCOUNTS_URL = f"{API}/ceres/v1/accounts/"
ACCOUNT_ID = "e0e0e0e0-0000-4000-8000-0000000000c1"
FUTURES_ACCOUNT_ID = "e0e0e0e0-0000-4000-8000-0000000000c2"
BROKERAGE_NUMBER = "5SYN00002"
ORDER_ID = "e0e0e0e0-0000-4000-8000-0000000000d1"


def positions_url(account_id: str = ACCOUNT_ID) -> str:
    return f"{API}/ceres/v1/accounts/{account_id}/positions"


def orders_url(account_id: str = ACCOUNT_ID) -> str:
    return f"{API}/ceres/v1/accounts/{account_id}/orders"


def account(account_type: str = "SWAP", **fields: Any) -> dict[str, Any]:
    """An entry of ``#### account``'s ``results`` list."""
    entry: dict[str, Any] = {
        "id": ACCOUNT_ID,
        "accountType": account_type,
        "rhsAccountNumber": BROKERAGE_NUMBER,
        "syntheticExtra": "kept in raw",
    }
    entry.update(fields)
    return entry


def page(*results: dict[str, Any], next_value: str | None = None) -> dict[str, Any]:
    """A ``results`` page; the finding shows no ``next`` for event contracts' reads."""
    return {"next": next_value, "results": list(results)}


def position(**fields: Any) -> dict[str, Any]:
    """A ``#### positions`` record: ``contractId`` is the one field shown."""
    return {"contractId": CONTRACT_ID, "syntheticExtra": "kept in raw", **fields}


def order(**fields: Any) -> dict[str, Any]:
    """A ``#### orders`` record: ``orderId``, its legs and the position effect."""
    return {
        "orderId": ORDER_ID,
        "orderLegs": [{"contractId": CONTRACT_ID, "orderSide": "BUY"}],
        "positionEffectAtPlacementTime": "OPENING",
        "syntheticExtra": "kept in raw",
        **fields,
    }
