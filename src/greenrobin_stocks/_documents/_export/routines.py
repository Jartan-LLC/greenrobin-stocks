"""The export routines: one per kind of order, each ending in the CSV's one write.

Each is a routine over a client's ``ClientState``, in this order: the input checks and the
file name, before any effect; the CSV's location, with the check that its folder exists,
before any request; the order history, every page, as Robinhood sent it; the orders it
writes, the only ones built; the lookups those orders need, only when one is written; the
rows, as text in memory; then one ``blocking`` write. Every read precedes the write, so a
failed read raises with no file created and an existing one untouched. No routine
catches, logs or remembers anything.

Which orders are written is decided on each record's ``state`` and cancel link, read by the
order model's rules (``read_keys``), so an order left out is never built, and one whose
``state`` or cancel link can't be read raises rather than drop out.
"""

from pathlib import Path

from greenrobin_stocks._core import ClientState, Routine, blocking
from greenrobin_stocks._crypto import CryptoOrder, CurrencyPair, UnknownCryptoPairError
from greenrobin_stocks._crypto.placement import ORDERS_URL as CRYPTO_ORDERS_URL
from greenrobin_stocks._crypto.reads import CURRENCY_PAIRS_URL
from greenrobin_stocks._documents._export.files import (
    check_file_name,
    csv_locator,
    csv_name,
    csv_saver,
)
from greenrobin_stocks._documents._export.rows import (
    CRYPTO_COLUMNS,
    CRYPTO_KEYS,
    OPTION_COLUMNS,
    OPTION_KEYS,
    STOCK_COLUMNS,
    STOCK_KEYS,
    StockKind,
    crypto_row,
    is_written_crypto,
    is_written_option,
    option_rows,
    stock_kind,
    stock_rows,
)
from greenrobin_stocks._documents._keys import read_key, read_keys
from greenrobin_stocks._documents._paths import check_directory
from greenrobin_stocks._market_data import (
    StockInstrument,
    instruments_for_ids,
    symbol_by_url,
)
from greenrobin_stocks._models.base import build
from greenrobin_stocks._option_orders import OptionOrder, list_option_order_items
from greenrobin_stocks._request import IncompleteResponseError, paginate
from greenrobin_stocks._stock_orders import StockOrder, list_order_items


def stock_export(
    state: ClientState,
    dir_path: object,
    *,
    file_name: object,
    account_number: object,
) -> Routine[Path]:
    """Write the completed stock orders' CSV under ``dir_path`` and return its absolute path.

    Raises:
        TypeError: An input of the wrong type; nothing is sent.
        ValueError: ``dir_path`` is empty, ``account_number`` is empty or holds anything but
            ASCII letters and digits, or ``file_name`` would place the file outside it or has
            no name to put ``.csv`` on; nothing is sent.
        FileNotFoundError: The CSV's folder doesn't exist; nothing is sent.
    """
    directory = check_directory("dir_path", dir_path)
    name = csv_name("stock", check_file_name(file_name), state.clock.now())
    account = _check_account_number(account_number)
    target = yield from blocking(csv_locator(directory, name))
    items = yield from list_order_items(state, account_number=account)
    kept: list[tuple[StockOrder, StockKind]] = [
        (build(StockOrder, item), kind)
        for item in items
        if (kind := stock_kind(**read_keys(StockOrder, item, *STOCK_KEYS))) is not None
    ]
    written = [
        (order, order_rows) for order, kind in kept if (order_rows := stock_rows(order, kind))
    ]
    symbols = yield from _stock_symbols(state, [order for order, _ in written])
    rows = [
        [symbol, *row]
        for (_, its_rows), symbol in zip(written, symbols, strict=True)
        for row in its_rows
    ]
    return (yield from blocking(csv_saver(target, STOCK_COLUMNS, rows)))


def option_export(
    state: ClientState,
    dir_path: object,
    *,
    file_name: object,
    account_number: object,
) -> Routine[Path]:
    """Write the completed option orders' CSV under ``dir_path`` and return its absolute path.

    Raises:
        TypeError: An input of the wrong type; nothing is sent.
        ValueError: ``dir_path`` is empty, ``account_number`` is empty or holds anything but
            ASCII letters and digits, or ``file_name`` would place the file outside it or has
            no name to put ``.csv`` on; nothing is sent.
        FileNotFoundError: The CSV's folder doesn't exist; nothing is sent.
    """
    directory = check_directory("dir_path", dir_path)
    name = csv_name("option", check_file_name(file_name), state.clock.now())
    account = _check_account_number(account_number)
    target = yield from blocking(csv_locator(directory, name))
    items = yield from list_option_order_items(state, account_number=account)
    orders = [
        build(OptionOrder, item)
        for item in items
        if is_written_option(**read_keys(OptionOrder, item, *OPTION_KEYS))
    ]
    rows = [row for order in orders for row in option_rows(order)]
    return (yield from blocking(csv_saver(target, OPTION_COLUMNS, rows)))


def crypto_export(state: ClientState, dir_path: object, *, file_name: object) -> Routine[Path]:
    """Write the completed crypto orders' CSV under ``dir_path`` and return its absolute path.

    Raises:
        TypeError: An input of the wrong type; nothing is sent.
        ValueError: ``dir_path`` is empty, or ``file_name`` would place the file outside it or
            has no name to put ``.csv`` on; nothing is sent.
        FileNotFoundError: The CSV's folder doesn't exist; nothing is sent.
    """
    directory = check_directory("dir_path", dir_path)
    name = csv_name("crypto", check_file_name(file_name), state.clock.now())
    target = yield from blocking(csv_locator(directory, name))
    items = yield from paginate(state, CRYPTO_ORDERS_URL)
    written = [
        build(CryptoOrder, item)
        for item in items
        if is_written_crypto(**read_keys(CryptoOrder, item, *CRYPTO_KEYS))
    ]
    symbols = yield from _pair_symbols(state, written)
    rows = [crypto_row(order, symbol) for order, symbol in zip(written, symbols, strict=True)]
    return (yield from blocking(csv_saver(target, CRYPTO_COLUMNS, rows)))


def _stock_symbols(state: ClientState, orders: list[StockOrder]) -> Routine[list[str]]:
    """Return each order's symbol, in order: from the batched id reads, else by its URL.

    The distinct instrument ids go to ``instruments/?ids=`` reads, one request per 75 ids;
    an order without an id, or whose id no record matches, is read by its ``instrument``
    URL, each distinct URL once. Nothing is sent when ``orders`` is empty.

    Raises:
        IncompleteResponseError: A matched instrument has no ``symbol``, or an order to read
            by URL has no ``instrument``.
    """
    ids = list(dict.fromkeys(o.instrument_id for o in orders if o.instrument_id is not None))
    answer = yield from instruments_for_ids(state, ids)
    by_id = dict(zip(ids, answer, strict=True))
    by_url: dict[str, str] = {}
    symbols: list[str] = []
    for order in orders:
        match = None if order.instrument_id is None else by_id[order.instrument_id]
        if isinstance(match, StockInstrument):
            if match.symbol is None:
                raise IncompleteResponseError("symbol", subject=order.instrument_id)
            symbols.append(match.symbol)
            continue
        url = order.instrument
        if url is None:
            raise IncompleteResponseError("instrument")
        if url not in by_url:
            by_url[url] = yield from symbol_by_url(state, url)
        symbols.append(by_url[url])
    return symbols


def _pair_symbols(state: ClientState, orders: list[CryptoOrder]) -> Routine[list[str]]:
    """Return each order's symbol, its pair's asset code then quote code, from one pairs read.

    Nothing is sent when ``orders`` is empty. Of pairs sharing an id, the first is used.
    Each pair's ``id`` is read by ``CurrencyPair``'s rule, and only the pairs the orders
    name are built, so another pair stops nothing; a pair whose ``id`` can't be read
    raises rather than drop out.

    Raises:
        IncompleteResponseError: An order has no ``currency_pair_id``.
        UnreadableFieldError: A pair's ``id`` can't be read, or a pair an order names holds
            a value a field can't read.
        UnknownCryptoPairError: No pair has an order's ``currency_pair_id``, or its pair
            lacks an asset or quote code.
    """
    if not orders:
        return []
    named = {order.currency_pair_id for order in orders}
    items = yield from paginate(state, CURRENCY_PAIRS_URL)
    by_id: dict[str, CurrencyPair] = {}
    for item in items:
        pair_id = read_key(CurrencyPair, item, "id")
        if pair_id is not None and pair_id in named and pair_id not in by_id:
            by_id[pair_id] = build(CurrencyPair, item)
    symbols: list[str] = []
    for order in orders:
        pair_id = order.currency_pair_id
        if pair_id is None:
            raise IncompleteResponseError("currency_pair_id")
        pair = by_id.get(pair_id)
        asset = None if pair is None or pair.asset_currency is None else pair.asset_currency.code
        quote = None if pair is None or pair.quote_currency is None else pair.quote_currency.code
        if asset is None or quote is None:
            raise UnknownCryptoPairError(crypto_id=pair_id)
        symbols.append(asset + quote)
    return symbols


def _check_account_number(value: object) -> str | None:
    """Return ``value`` typed ``str | None`` for the order slots' reads, which check its text.

    Raises:
        TypeError: ``value`` is neither a ``str`` nor ``None``.
    """
    if value is not None and not isinstance(value, str):
        msg = f"account_number must be a str or None, not {type(value).__name__}"
        raise TypeError(msg)
    return value
