"""The export routines: one per kind of order, each ending in the CSV's one write.

Each is a routine over a client's ``ClientState``, in this order: the input checks and the
file name, before any effect; the order history, every page; the orders it writes; the
lookups those orders need, only when one is written; the rows, as text in memory; then one
``blocking`` write. Every read precedes the write, so a failed read raises with no file
created and an existing one untouched. No routine catches, logs or remembers anything.
"""

from pathlib import Path

from greenrobin_stocks._core import ClientState, Routine, blocking
from greenrobin_stocks._crypto import CryptoOrder, CurrencyPair, UnknownCryptoPairError
from greenrobin_stocks._crypto.history import read_orders
from greenrobin_stocks._crypto.reads import read_pairs
from greenrobin_stocks._documents._export.files import check_file_name, csv_name, csv_saver
from greenrobin_stocks._documents._export.rows import (
    CRYPTO_COLUMNS,
    OPTION_COLUMNS,
    STOCK_COLUMNS,
    crypto_row,
    is_written_crypto,
    is_written_option,
    option_rows,
    stock_rows,
)
from greenrobin_stocks._documents._paths import check_directory
from greenrobin_stocks._market_data import (
    IncompleteResponseError,
    StockInstrument,
    instruments_for_ids,
    symbol_by_url,
)
from greenrobin_stocks._option_orders import list_option_orders
from greenrobin_stocks._stock_orders import StockOrder, list_stock_orders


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
    """
    directory = check_directory("dir_path", dir_path)
    name = csv_name("stock", check_file_name(file_name), state.clock.now())
    account = _check_account_number(account_number)
    orders = yield from list_stock_orders(state, account_number=account)
    written = [(order, rows) for order in orders if (rows := stock_rows(order))]
    symbols = yield from _stock_symbols(state, [order for order, _ in written])
    rows = [
        [symbol, *row]
        for (_, order_rows), symbol in zip(written, symbols, strict=True)
        for row in order_rows
    ]
    return (yield from blocking(csv_saver(directory, name, STOCK_COLUMNS, rows)))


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
        ValueError: ``dir_path`` or ``account_number`` is empty, or ``file_name`` would place
            the file outside it or has no name to put ``.csv`` on; nothing is sent.
    """
    directory = check_directory("dir_path", dir_path)
    name = csv_name("option", check_file_name(file_name), state.clock.now())
    account = _check_account_number(account_number)
    orders = yield from list_option_orders(state, account_number=account)
    rows = [row for order in orders if is_written_option(order) for row in option_rows(order)]
    return (yield from blocking(csv_saver(directory, name, OPTION_COLUMNS, rows)))


def crypto_export(state: ClientState, dir_path: object, *, file_name: object) -> Routine[Path]:
    """Write the completed crypto orders' CSV under ``dir_path`` and return its absolute path.

    Raises:
        TypeError: An input of the wrong type; nothing is sent.
        ValueError: ``dir_path`` is empty, or ``file_name`` would place the file outside it or
            has no name to put ``.csv`` on; nothing is sent.
    """
    directory = check_directory("dir_path", dir_path)
    name = csv_name("crypto", check_file_name(file_name), state.clock.now())
    orders = yield from read_orders(state)
    written = [order for order in orders if is_written_crypto(order)]
    symbols = yield from _pair_symbols(state, written)
    rows = [crypto_row(order, symbol) for order, symbol in zip(written, symbols, strict=True)]
    return (yield from blocking(csv_saver(directory, name, CRYPTO_COLUMNS, rows)))


def _stock_symbols(state: ClientState, orders: list[StockOrder]) -> Routine[list[str]]:
    """Return each order's symbol, in order: from one batched read, else by its URL.

    The distinct instrument ids go to one ``instruments/?ids=`` read; an order without an
    id, or whose id no record matches, is read by its ``instrument`` URL, each distinct URL
    once. Nothing is sent when ``orders`` is empty.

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

    Raises:
        IncompleteResponseError: An order has no ``currency_pair_id``.
        UnknownCryptoPairError: No pair has an order's ``currency_pair_id``, or its pair
            lacks an asset or quote code.
    """
    if not orders:
        return []
    pairs = yield from read_pairs(state)
    by_id: dict[str, CurrencyPair] = {}
    for pair in pairs:
        if pair.id is not None:
            by_id.setdefault(pair.id, pair)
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
    if value is not None and not isinstance(value, str):
        msg = f"account_number must be a str or None, not {type(value).__name__}"
        raise TypeError(msg)
    return value
