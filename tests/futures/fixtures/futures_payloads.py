"""Synthetic futures payloads in the shapes of the reachability finding's ``## Futures`` entries.

Every id and value is made up. Each builder cites the ``#### <surface>`` entry of
``specs/release-4.0.0/futures-and-event-contracts.md`` whose shape it keeps; ``fields``
replace keys, and a value of ``REMOVED`` leaves its key out.
"""

from typing import Any

API = "https://api.robinhood.com"
CONTRACT_BY_SYMBOL_URL = f"{API}/arsenal/v1/futures/contracts/symbol/ESZ26/"
CONTRACTS_URL = f"{API}/arsenal/v1/futures/contracts"
QUOTES_URL = f"{API}/marketdata/futures/quotes/v1/"
HEADER = ("rh-contract-protected", "true")

CONTRACT_ID = "f0f0f0f0-0000-4000-8000-000000000001"
SECOND_ID = "f0f0f0f0-0000-4000-8000-000000000002"
THIRD_ID = "f0f0f0f0-0000-4000-8000-000000000003"
PRODUCT_ID = "f0f0f0f0-0000-4000-8000-0000000000aa"

REMOVED: Any = object()


def _apply(payload: dict[str, Any], fields: dict[str, Any]) -> dict[str, Any]:
    for key, value in fields.items():
        if value is REMOVED:
            payload.pop(key, None)
        else:
            payload[key] = value
    return payload


def contract_by_id_url(contract_id: str) -> str:
    return f"{CONTRACTS_URL}/{contract_id}"


def contract(**fields: Any) -> dict[str, Any]:
    """A contract, in ``#### contract lookup``'s camelCase response keys."""
    return _apply(
        {
            "id": CONTRACT_ID,
            "productId": PRODUCT_ID,
            "symbol": "/ESZ26:XCME",
            "displaySymbol": "/ESZ26",
            "description": "Synthetic E-mini contract",
            "multiplier": "50.000000",
            "expirationMmy": "202612",
            "expiration": "2026-12-18",
            "tradability": "FUTURES_TRADABILITY_TRADABLE",
            "state": "FUTURES_STATE_ACTIVE",
            "settlementDate": "2026-12-18",
            "customerLastCloseDate": "2026-12-17",
            "firstTradeDate": "2025-09-19",
            "settlementStartTime": "2026-12-18T14:30:00Z",
            "syntheticExtra": "kept in raw",
        },
        fields,
    )


def lookup_answer(**fields: Any) -> dict[str, Any]:
    """The lookup by symbol's answer: the contract inside a ``result`` envelope."""
    return {"result": contract(**fields)}


def contracts_page(*contracts: dict[str, Any], next_link: str | None = None) -> dict[str, Any]:
    """A ``#### contract listing`` answer: a ``results`` list, with a ``next`` link."""
    return {"next": next_link, "previous": None, "results": list(contracts)}


def quote(contract_id: str = CONTRACT_ID, **fields: Any) -> dict[str, Any]:
    """A quote, in ``#### quote``'s snake_case response keys."""
    return _apply(
        {
            "instrument_id": contract_id,
            "symbol": "/ESZ26:XCME",
            "bid_price": "6012.250000",
            "ask_price": "6012.500000",
            "last_trade_price": "6012.250000",
            "bid_size": 12,
            "ask_size": 7,
            "last_trade_size": 1,
            "state": "active",
            "out_of_band": False,
            "updated_at": "2026-11-18T15:04:05.123Z",
            "bid_venue_timestamp": "2026-11-18T15:04:05.100Z",
            "ask_venue_timestamp": "2026-11-18T15:04:05.101Z",
            "last_trade_venue_timestamp": "2026-11-18T15:04:04.900Z",
        },
        fields,
    )


def quotes_answer(*items: Any) -> dict[str, Any]:
    """A ``#### quote`` answer: a ``status`` and a ``data`` list of ``{status, data}`` items."""
    return {"status": "SUCCESS", "data": list(items)}


def item(payload: Any) -> dict[str, Any]:
    """One ``data`` item wrapping ``payload``, ``None`` for Robinhood's ``null`` quote."""
    return {"status": "SUCCESS", "data": payload}


# ST-002: the account, positions, orders and P&L entries.

ACCOUNTS_URL = f"{API}/ceres/v1/accounts/"
ACCOUNT_ID = "f0f0f0f0-0000-4000-8000-0000000000c1"
SECOND_ACCOUNT_ID = "f0f0f0f0-0000-4000-8000-0000000000c2"
SWAP_ACCOUNT_ID = "f0f0f0f0-0000-4000-8000-0000000000c3"
BROKERAGE_NUMBER = "5SYN00001"
FUTURES_NUMBER = "9SYN00001"
ORDER_ID = "f0f0f0f0-0000-4000-8000-0000000000d1"
SECOND_ORDER_ID = "f0f0f0f0-0000-4000-8000-0000000000d2"
LEG_ID = "f0f0f0f0-0000-4000-8000-0000000000e1"


def positions_url(account_id: str = ACCOUNT_ID) -> str:
    return f"{API}/ceres/v1/accounts/{account_id}/positions/"


def orders_url(account_id: str = ACCOUNT_ID) -> str:
    return f"{API}/ceres/v1/accounts/{account_id}/orders"


def pnl_url(account_id: str = ACCOUNT_ID) -> str:
    return f"{API}/ceres/v1/accounts/{account_id}/pnl_cost_basis"


def account(account_type: str = "FUTURES", **fields: Any) -> dict[str, Any]:
    """An entry of ``#### account``'s ``results`` list."""
    return _apply(
        {
            "id": ACCOUNT_ID,
            "accountType": account_type,
            "rhsAccountNumber": BROKERAGE_NUMBER,
            "rhfAccountNumber": FUTURES_NUMBER,
            "syntheticExtra": "kept in raw",
        },
        fields,
    )


def page(*results: dict[str, Any], next_value: str | None = None) -> dict[str, Any]:
    """A ``results`` page with its ``next``: a link for accounts and positions, a cursor for orders."""
    return {"next": next_value, "results": list(results)}


def position(**fields: Any) -> dict[str, Any]:
    """A ``#### positions`` record: no field is shown, so these keys are made up and stay raw."""
    return _apply({"contractId": CONTRACT_ID, "syntheticQuantity": "-2"}, fields)


def amount(value: str, currency: str = "USD") -> dict[str, Any]:
    """An ``amount`` decimal string and its ``currency``, as ``#### orders`` nests them."""
    return {"amount": value, "currency": currency}


def order(order_id: str = ORDER_ID, **fields: Any) -> dict[str, Any]:
    """An order, in ``#### orders``'s camelCase response keys."""
    return _apply(
        {
            "orderId": order_id,
            "orderState": "FILLED",
            "quantity": "2",
            "filledQuantity": "2",
            "averagePrice": "6012.250000",
            "orderLegs": [
                {
                    "legId": LEG_ID,
                    "contractId": CONTRACT_ID,
                    "orderSide": "SELL",
                    "contractType": "OUTRIGHT",
                    "ratioQuantity": 1,
                    "averagePrice": "6012.250000",
                }
            ],
            "realizedPnl": {
                "realizedPnl": amount("-12.500000"),
                "realizedPnlWithoutFees": amount("-10.000000"),
            },
            "totalFee": amount("2.500000"),
            "totalCommission": amount("1.250000"),
            "totalGoldSavings": amount("0.000000"),
            "positionEffectAtPlacementTime": "CLOSING",
            "createdAt": "2026-11-18T14:30:00Z",
            "updatedAt": "2026-11-18T14:30:01.250Z",
            "syntheticExtra": "kept in raw",
        },
        fields,
    )


def pnl(**fields: Any) -> dict[str, Any]:
    """A ``#### P&L`` answer: its response isn't shown, so these keys are made up and stay raw."""
    return _apply({"syntheticTotal": "-12.50"}, fields)
