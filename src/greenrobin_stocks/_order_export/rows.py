"""The export's columns, which orders it writes, and their rows as text.

Each cell but a stock or crypto order's symbol, which the caller supplies, is read from a
model's ``.raw``, the payload as Robinhood sent it, and is ``str()`` of the value: a string as
received (``0.00000000``, never ``0E-8``), except the stock and option CSVs' last column,
``account_number``: the account a stock order's ``account`` URL or an option order's
``account_number`` names, as the account listing spells it, which the caller supplies. A field
that is absent or ``null`` is an empty cell, as ``csv.writer`` writes ``None``. Two cells
differ: a cancelled stock order's fill rows after the first have the ``fees`` cell ``0``, so the
order's fee is written once, and a crypto order's ``fees``, absent or an empty list, is ``0.0``;
a non-empty list raises.
Which orders are written is decided on fields of an order record read by the order model's
rules (``read_field``) before the order is built: its ``state`` and cancel link, and, for an
option order that isn't filled, its ``processed_quantity``. So an order the export leaves out is
never built, and one whose deciding field can't be read raises rather than drop out. Every
function is pure.
"""

from collections.abc import Mapping
from decimal import Decimal
from typing import Any, Literal, cast

from greenrobin_stocks._crypto import CryptoOrder
from greenrobin_stocks._models.base import UnreadableFieldError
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

# The fees cell of a crypto order with no fee: no fees key, as 3.4.16 writes it, so the cell
# matches a 3.x export's, or the empty list Robinhood sends, so "no fee" has one spelling.
MISSING_CRYPTO_FEES = "0.0"
# The fees cell of a cancelled stock order's fill rows after the first: the order's fee is on
# its first row alone, so the column sums to the orders' fees. ``0`` is how Robinhood writes a
# zero fee.
LATER_FILL_FEES = "0"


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
    """Whether the option export writes an order record: it is ``filled``, or final with fills.

    Final with fills means it has no ``cancel_url`` (Robinhood no longer lets the caller cancel
    it) and a ``processed_quantity`` above 0, whatever its ``state``. The fields are read in
    that order, and each only when the one before leaves the answer open: a ``filled`` record
    reads nothing more, and a cancellable one has its quantity left unread.

    Raises:
        UnreadableFieldError: ``item`` isn't an object, or its ``state`` isn't text, or, for a
            record that isn't ``filled``, its ``cancel_url`` isn't text or, with no
            ``cancel_url``, its ``processed_quantity`` isn't a decimal number.
    """
    if read_field(OptionOrder, item, "state") == "filled":
        return True
    if read_field(OptionOrder, item, "cancel_url") is not None:
        return False
    processed = cast("Decimal | None", read_field(OptionOrder, item, "processed_quantity"))
    return processed is not None and processed > 0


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
    ``quantity`` and ``price``, and the order's ``type`` and ``side``; the first fill's row
    takes the order's ``fees``, and each later one ``0``, so the order's fee is written once.
    With no fill it has no row, and isn't written.
    """
    raw = order.raw
    if kind == "filled":
        return [
            _cells(raw, "last_transaction_at", "type", "side", "fees", "quantity", "average_price")
        ]
    return [
        [
            _cell(execution.raw.get("timestamp")),
            *_cells(raw, "type", "side"),
            _cell(raw.get("fees")) if index == 0 else LATER_FILL_FEES,
            *_cells(execution.raw, "quantity", "price"),
        ]
        for index, execution in enumerate(order.executions or [])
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
    """Return a written crypto order's row.

    Its fees are ``0.0`` when the payload has no fees key or an empty list.

    Raises:
        UnreadableFieldError: The order's ``fees`` is a list that isn't empty, whose shape no
            recorded order shows; the message names no value.
    """
    raw = order.raw
    fees = raw.get("fees", [])
    if fees == []:
        fees_cell = MISSING_CRYPTO_FEES
    elif isinstance(fees, list):
        raise UnreadableFieldError(model="CryptoOrder", path="fees", expected="an empty list")
    else:
        fees_cell = _cell(fees)
    return [
        symbol,
        *_cells(raw, "last_transaction_at", "type", "side"),
        fees_cell,
        *_cells(raw, "quantity", "average_price"),
    ]
