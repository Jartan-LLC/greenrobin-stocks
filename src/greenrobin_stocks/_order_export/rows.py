"""The export's columns, which orders it writes, and their rows as text.

Each cell but a stock or crypto order's symbol, which the caller supplies, is read from a
model's ``.raw``, the payload as Robinhood sent it, and is ``str()`` of the value: a string as
received (``0.00000000``, never ``0E-8``), and a list, such as a crypto order's ``fees``, in
Python's notation (``[]``), except the stock and option CSVs' last column, ``account_number``:
the account a stock order's ``account`` URL or an option order's ``account_number`` names, as
the account listing spells it, which the caller supplies. A field that is absent or ``null`` is
an empty cell, as ``csv.writer`` writes ``None``, except a crypto order's absent ``fees``, which
is ``0.0``.
Which orders are written is decided on an order record's ``state`` and cancel link alone, read
by the order model's rules (``read_field``) before the order is built, so an order the export
leaves out is never built, and one whose ``state`` or cancel link can't be read raises rather
than drop out. Every function is pure.
"""

from collections.abc import Mapping
from typing import Any, Literal

from greenrobin_stocks._crypto import CryptoOrder
from greenrobin_stocks._models.model import read_field
from greenrobin_stocks._option_orders import OptionOrder
from greenrobin_stocks._request import JSONValue
from greenrobin_stocks._stock_orders import StockOrder

STOCK_COLUMNS = (
    "symbol",
    "date",
    "order_type",
    "side",
    "fees",
    "quantity",
    "average_price",
    "account_number",
)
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
    "account_number",
)
CRYPTO_COLUMNS = ("symbol", "date", "order_type", "side", "fees", "quantity", "average_price")

# The fees cell of a crypto order whose payload has no fees key, as 3.4.16 writes it, so the
# cell matches a 3.x export's.
MISSING_CRYPTO_FEES = "0.0"


def _cell(value: object) -> str:
    """Return the text ``csv.writer`` writes for ``value``: ``""`` for ``None``."""
    return "" if value is None else str(value)


def _cells(raw: Mapping[str, Any], *keys: str) -> list[str]:
    return [_cell(raw.get(key)) for key in keys]


# How the stock export writes an order: one row, or one per fill.
StockKind = Literal["filled", "cancelled"]


def stock_kind(item: JSONValue) -> StockKind | None:
    """How the stock export writes an order record, or ``None`` when it doesn't build it.

    ``"filled"`` for a ``filled`` order with no ``cancel``; ``"cancelled"`` for a
    ``cancelled`` order whatever its fills, since its rows are its fills.

    Raises:
        UnreadableFieldError: ``item`` isn't an object, or its ``state`` or ``cancel``
            isn't text.
    """
    cancel = read_field(StockOrder, item, "cancel")
    state = read_field(StockOrder, item, "state")
    if state == "cancelled":
        return "cancelled"
    if state == "filled" and cancel is None:
        return "filled"
    return None


def is_written_option(item: JSONValue) -> bool:
    """Whether the option export writes an order record: its state is ``filled``.

    Raises:
        UnreadableFieldError: ``item`` isn't an object, or its ``state`` isn't text.
    """
    return read_field(OptionOrder, item, "state") == "filled"


def is_written_crypto(item: JSONValue) -> bool:
    """Whether the crypto export writes an order record: filled and not cancellable.

    Raises:
        UnreadableFieldError: ``item`` isn't an object, or its ``state`` or ``cancel_url``
            isn't text.
    """
    state = read_field(CryptoOrder, item, "state")
    cancel_url = read_field(CryptoOrder, item, "cancel_url")
    return state == "filled" and cancel_url is None


def stock_rows(order: StockOrder, kind: StockKind) -> list[list[str]]:
    """Return a stock order's rows, each but its symbol and account cells.

    ``kind`` is what :func:`stock_kind` decided. A ``"filled"`` order is one row. A
    ``"cancelled"`` order is one row per fill, which takes the fill's own ``timestamp``,
    ``quantity`` and ``price``, and the order's ``type``, ``side`` and ``fees``; with no fill it
    has none, and isn't written.
    """
    raw = order.raw
    if kind == "filled":
        return [
            _cells(raw, "last_transaction_at", "type", "side", "fees", "quantity", "average_price")
        ]
    return [
        [
            _cell(execution.raw.get("timestamp")),
            *_cells(raw, "type", "side", "fees"),
            *_cells(execution.raw, "quantity", "price"),
        ]
        for execution in order.executions or []
    ]


def option_rows(order: OptionOrder) -> list[list[str]]:
    """Return a written option order's rows, each but its account cell: one per leg, in leg order.

    Each row takes its contract from the leg's own fields.
    """
    raw = order.raw
    return [
        [
            _cell(raw.get("chain_symbol")),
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
    fees = _cell(raw["fees"]) if "fees" in raw else MISSING_CRYPTO_FEES
    return [
        symbol,
        *_cells(raw, "last_transaction_at", "type", "side"),
        fees,
        *_cells(raw, "quantity", "average_price"),
    ]
