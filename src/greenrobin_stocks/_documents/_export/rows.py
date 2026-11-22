"""The export's columns, which orders it writes, and their rows as text.

Every cell is read from a model's ``.raw``, the payload as Robinhood sent it, so a value is
written as the text received (``0.00000000``, never ``0E-8``) and a field that is absent or
``null`` is an empty cell, as ``csv.writer`` writes ``None``. Which orders are written is
decided before an order is built, on a model holding only its ``state`` and its cancel
link, so an order the export leaves out is never built. Every function is pure.
"""

from collections.abc import Mapping
from typing import Any

from greenrobin_stocks._crypto import CryptoOrder
from greenrobin_stocks._option_orders import OptionOrder
from greenrobin_stocks._stock_orders import StockOrder

STOCK_COLUMNS = ("symbol", "date", "order_type", "side", "fees", "quantity", "average_price")
OPTION_COLUMNS = (
    "chain_symbol",
    "expiration_date",
    "strike_price",
    "option_type",
    "side",
    "order_created_at",
    "direction",
    "order_quantity",
    "order_type",
    "opening_strategy",
    "closing_strategy",
    "price",
    "processed_quantity",
)
CRYPTO_COLUMNS = ("symbol", "date", "order_type", "side", "fees", "quantity", "average_price")

# The fees cell of a crypto order whose payload has no fees key, as 3.4.16 writes it.
MISSING_CRYPTO_FEES = "0.0"


def cell(value: object) -> str:
    """Return the text ``csv.writer`` writes for ``value``: ``""`` for ``None``."""
    return "" if value is None else str(value)


def _cells(raw: Mapping[str, Any], *keys: str) -> list[str]:
    return [cell(raw.get(key)) for key in keys]


def _is_unset(value: object) -> bool:
    return value is None or value == ""


# The fields each export decides on, read before an order is built.
STOCK_KEYS = ("state", "cancel")
OPTION_KEYS = ("state",)
CRYPTO_KEYS = ("state", "cancel_url")


def is_kept_stock(order: StockOrder) -> bool:
    """Whether the stock export builds ``order``: ``cancelled``, or ``filled`` and not cancellable.

    A ``cancelled`` order is kept whatever its fills, since its rows are its fills;
    :func:`stock_rows` writes none for one without.
    """
    return order.state == "cancelled" or (order.state == "filled" and order.cancel is None)


def is_written_option(order: OptionOrder) -> bool:
    """Whether the option export writes ``order``: its state is ``filled``."""
    return order.state == "filled"


def is_written_crypto(order: CryptoOrder) -> bool:
    """Whether the crypto export writes ``order``: filled and not cancellable."""
    return order.state == "filled" and order.cancel_url is None


def stock_rows(order: StockOrder) -> list[list[str]]:
    """Return a stock order's rows, each but its symbol cell; ``[]`` when it isn't written.

    A ``filled`` order with no ``cancel`` is written as one row. A ``cancelled`` order is
    written as one row per fill, which takes the fill's own ``timestamp``, ``quantity`` and
    ``price``, and the order's ``type``, ``side`` and ``fees``; with no fill it isn't written.
    No other order is written.
    """
    raw = order.raw
    state = raw.get("state")
    if state == "cancelled":
        return [
            [
                cell(execution.raw.get("timestamp")),
                *_cells(raw, "type", "side", "fees"),
                *_cells(execution.raw, "quantity", "price"),
            ]
            for execution in order.executions or []
        ]
    if state == "filled" and _is_unset(raw.get("cancel")):
        return [
            _cells(raw, "last_transaction_at", "type", "side", "fees", "quantity", "average_price")
        ]
    return []


def option_rows(order: OptionOrder) -> list[list[str]]:
    """Return a written option order's rows: one per leg, in leg order, from the leg's own contract."""
    raw = order.raw
    return [
        [
            cell(raw.get("chain_symbol")),
            *_cells(leg.raw, "expiration_date", "strike_price", "option_type", "side"),
            *_cells(
                raw,
                "created_at",
                "direction",
                "quantity",
                "type",
                "opening_strategy",
                "closing_strategy",
                "price",
                "processed_quantity",
            ),
        ]
        for leg in order.legs or []
    ]


def crypto_row(order: CryptoOrder, symbol: str) -> list[str]:
    """Return a written crypto order's row; its fees are ``0.0`` when the payload has no fees key."""
    raw = order.raw
    fees = cell(raw["fees"]) if "fees" in raw else MISSING_CRYPTO_FEES
    return [
        symbol,
        *_cells(raw, "last_transaction_at", "type", "side"),
        fees,
        *_cells(raw, "quantity", "average_price"),
    ]
