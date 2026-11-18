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
