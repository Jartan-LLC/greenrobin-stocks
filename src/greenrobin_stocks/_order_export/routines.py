"""The export routines: one per kind of order, each ending in the CSV's one write.

Each is a routine over a client's ``ClientState``, in this order: the input checks and the
file name, before any effect; the CSV's location, with the checks that its folder exists and
that nothing but a regular file is at its path, before any request; for the stock and option
exports, the account listing, which names the accounts to read; for the crypto export, the
crypto account listing, which refuses a login with several crypto accounts; the order history,
every page, as Robinhood sent it; the orders it writes, the only ones built, each checked to be
of an account asked for, the stock export's grouped by account before the lookups; the lookups
those orders need, only when one is written; the rows, as text in memory; then one
``blocking`` write. Every read precedes the write, so a failed read raises with no file created
and an existing one untouched. No routine catches, logs or remembers anything.

Which orders are written is decided by ``rows.py``'s rules on each record before it is built.
"""

from pathlib import Path
from typing import Final, cast

from greenrobin_stocks._accounts import (
    AccountsAsked,
    account_of_read,
    account_url_number,
    checked_account_numbers,
    read_accounts_asked,
)
from greenrobin_stocks._core import ClientState, Routine, blocking
from greenrobin_stocks._crypto import (
    CURRENCY_PAIRS_URL,
    ORDERS_URL as CRYPTO_ORDERS_URL,
    CryptoCurrencyPair,
    CryptoOrder,
    UnknownCryptoPairError,
    read_account_entries,
)
from greenrobin_stocks._inputs.path_input import check_directory, check_file_name
from greenrobin_stocks._market_data import (
    StockInstrument,
    instruments_for_ids,
    symbol_by_url,
)
from greenrobin_stocks._market_data._lookups import check_instrument_url
from greenrobin_stocks._models.base import build
from greenrobin_stocks._models.model import read_field
from greenrobin_stocks._option_orders import (
    OPTION_ORDERS_URL,
    OptionOrder,
    list_option_order_items,
)
from greenrobin_stocks._order_export.files import csv_locator, csv_name, csv_saver
from greenrobin_stocks._order_export.rows import (
    CRYPTO_COLUMNS,
    OPTION_COLUMNS,
    STOCK_COLUMNS,
    StockKind,
    crypto_row,
    is_written_crypto,
    is_written_option,
    option_rows,
    stock_kind,
    stock_rows,
)
from greenrobin_stocks._request import IncompleteResponseError, UnexpectedResponseError, paginate
from greenrobin_stocks._stock_orders import (
    ORDERS_URL as STOCK_ORDERS_URL,
    StockOrder,
    list_order_items,
)

# The crypto export takes no account_number, so its opening checks none.
_NO_ACCOUNTS: Final = object()


def stock_export(
    state: ClientState,
    dir_path: object,
    *,
    file_name: object,
    account_number: object,
) -> Routine[Path]:
    """Write the completed stock orders' CSV under ``dir_path`` and return its absolute path.

    Raises:
        TypeError: An input of the wrong type, ``account_number`` a set or a generator
            included; nothing is sent.
        ValueError: ``dir_path`` is empty, ``dir_path`` or ``file_name`` holds a NUL character, a
            number in ``account_number`` isn't ASCII letters and digits or the sequence is empty,
            or ``file_name`` would place the file outside it or has no name to put ``.csv`` on,
            such as ``"."`` or one ending in a separator, and nothing is sent; or,
            after the listing read, a number isn't one of the listed accounts, or matches two of
            them only when letter case is ignored.
        FileNotFoundError: The CSV's folder doesn't exist; nothing is sent.
        OSError: The CSV's path names a directory (``IsADirectoryError``), a FIFO or another
            file that isn't a regular file, or a file the user can't write; nothing is sent.
            Or, at the write, the file couldn't be written.
        DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
            several and marks none or several as the default.
        UnexpectedResponseError: As ``_asked_place`` raises it for a written order, or
            ``_stock_symbols`` for an order's instrument link, besides the reads' own cases.
    """
    target, numbers = yield from _opening(state, "stock", dir_path, file_name, account_number)
    accounts = yield from read_accounts_asked(state, numbers)
    items = yield from list_order_items(state, accounts.asked)
    kept: list[tuple[tuple[str, ...], StockOrder, StockKind]] = [
        (sent, build(StockOrder, item), kind)
        for sent, item in items
        if (kind := stock_kind(item)) is not None
    ]
    placed = [
        (
            _asked_place(
                account_url_number(order.account), order.raw, accounts, sent, STOCK_ORDERS_URL
            ),
            order,
            order_rows,
        )
        for sent, order, kind in kept
        if (order_rows := stock_rows(order, kind))
    ]
    # list_order_items answers by request, not by account.
    written = sorted(placed, key=lambda p: p[0])
    symbols = yield from _stock_symbols(state, [order for _, order, _ in written])
    rows = [
        [symbol, *row, accounts.asked[place]]
        for (place, _, its_rows), symbol in zip(written, symbols, strict=True)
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
        TypeError: An input of the wrong type, ``account_number`` a set or a generator
            included; nothing is sent.
        ValueError: ``dir_path`` is empty, ``dir_path`` or ``file_name`` holds a NUL character, a
            number in ``account_number`` isn't ASCII letters and digits or the sequence is empty,
            or ``file_name`` would place the file outside it or has no name to put ``.csv`` on,
            such as ``"."`` or one ending in a separator, and nothing is sent; or,
            after the listing read, a number isn't one of the listed accounts, or matches two of
            them only when letter case is ignored.
        FileNotFoundError: The CSV's folder doesn't exist; nothing is sent.
        OSError: The CSV's path names a directory (``IsADirectoryError``), a FIFO or another
            file that isn't a regular file, or a file the user can't write; nothing is sent.
            Or, at the write, the file couldn't be written.
        DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
            several and marks none or several as the default.
        UnexpectedResponseError: As ``_asked_place`` raises it for a written order, besides
            the reads' own cases.
    """
    target, numbers = yield from _opening(state, "option", dir_path, file_name, account_number)
    accounts = yield from read_accounts_asked(state, numbers)
    items = yield from list_option_order_items(state, accounts.asked)
    orders = [
        (number, build(OptionOrder, item)) for number, item in items if is_written_option(item)
    ]
    placed = [
        (
            _asked_place(order.account_number, order.raw, accounts, (number,), OPTION_ORDERS_URL),
            order,
        )
        for number, order in orders
    ]
    rows = [[*row, accounts.asked[place]] for place, order in placed for row in option_rows(order)]
    return (yield from blocking(csv_saver(target, OPTION_COLUMNS, rows)))


def crypto_export(state: ClientState, dir_path: object, *, file_name: object) -> Routine[Path]:
    """Write the completed crypto orders' CSV under ``dir_path`` and return its absolute path.

    Raises:
        TypeError: An input of the wrong type; nothing is sent.
        ValueError: ``dir_path`` is empty, ``dir_path`` or ``file_name`` holds a NUL character,
            or ``file_name`` would place the file outside it or has no name to put ``.csv`` on,
            such as ``"."`` or one ending in a separator; nothing is sent.
        FileNotFoundError: The CSV's folder doesn't exist; nothing is sent.
        OSError: The CSV's path names a directory (``IsADirectoryError``), a FIFO or another
            file that isn't a regular file, or a file the user can't write; nothing is sent.
            Or, at the write, the file couldn't be written.
    """
    target, _ = yield from _opening(state, "crypto", dir_path, file_name)
    yield from read_account_entries(state)
    items = yield from paginate(state, CRYPTO_ORDERS_URL)
    written = [build(CryptoOrder, item) for item in items if is_written_crypto(item)]
    symbols = yield from _pair_symbols(state, written)
    rows = [crypto_row(order, symbol) for order, symbol in zip(written, symbols, strict=True)]
    return (yield from blocking(csv_saver(target, CRYPTO_COLUMNS, rows)))


def _opening(
    state: ClientState,
    kind: str,
    dir_path: object,
    file_name: object,
    account_number: object = _NO_ACCOUNTS,
) -> Routine[tuple[Path, str | tuple[str, ...] | None]]:
    """Check an export's inputs, then locate its CSV: the opening every export shares.

    The checks run in one order, ``dir_path``, ``file_name``, then ``account_number`` for an
    export that takes it, all before any effect; the CSV's location, with its folder's check and
    the probe of the file at its path, follows, before any request. So a bad input raises its
    own error even when the folder is missing too.

    Returns:
        The CSV's absolute path, and the checked account numbers, as
        ``checked_account_numbers`` returns them, or ``None`` for an export that takes none.
    """
    directory = check_directory("dir_path", dir_path)
    name = csv_name(kind, check_file_name(file_name), state.clock.now())
    numbers = None if account_number is _NO_ACCOUNTS else checked_account_numbers(account_number)
    target = yield from blocking(csv_locator(directory, name))
    return target, numbers


def _asked_place(
    number: str | None,
    raw: object,
    accounts: AccountsAsked,
    sent: tuple[str, ...],
    url: str,
) -> int:
    """Check a written order is of an account its read was for, and return that account's place.

    Each account is read with its filter; were Robinhood to ignore it, another account's
    orders would be written as the asked account's. ``number`` is checked as
    ``account_of_read`` checks it, so a listed number spelled in another letter case counts as
    that account.

    Args:
        number: The account number the order names, or ``None`` when it names none.
        raw: The order as Robinhood sent it, the error's ``body``.
        accounts: The accounts asked and the listing's numbers, from the call's listing read.
        sent: The accounts the order's read was for.
        url: The orders list read, the error's ``url``.

    Raises:
        UnexpectedResponseError: The order is of another account than its read was for, or
            names none; the message names no account.
    """
    asked = account_of_read(number, accounts.listed, sent, record="an order", url=url, body=raw)
    return accounts.asked.index(asked)


def _stock_symbols(state: ClientState, orders: list[StockOrder]) -> Routine[list[str]]:
    """Return each order's symbol, in order: from the batched id reads, else by its URL.

    The distinct instrument ids go to ``instruments/?ids=`` reads, ``INSTRUMENTS_BATCH`` per
    request; an order without an id, or whose id no record matches, is read by its
    ``instrument`` URL, each distinct URL once, after the lookup's own check of that URL.
    Nothing is sent when ``orders`` is empty.

    Raises:
        IncompleteResponseError: A matched instrument has no ``symbol``, or an order to read
            by URL has no ``instrument``.
        UnexpectedResponseError: An order to read by URL has an ``instrument`` that isn't an
            ``https`` instrument URL on a Robinhood host with no query, fragment or user name;
            nothing more is sent.
            Its ``body`` is the order as Robinhood sent it, it is raised from the check's
            ``ValueError``, and its message names no URL.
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
            _check_instrument_link(order, url)
            by_url[url] = yield from symbol_by_url(state, url)
        symbols.append(by_url[url])
    return symbols


def _check_instrument_link(order: StockOrder, url: str) -> None:
    """Refuse ``order``'s ``instrument`` by the rule ``symbol_by_url`` applies, before its read.

    The check's ``ValueError`` names an argument the caller never passed, so it becomes
    Robinhood's bad answer, as an off-host ``download_url`` does.

    Raises:
        UnexpectedResponseError: ``url`` isn't an ``https`` instrument URL on a Robinhood host
            with no query, fragment or user name; ``body`` is the order as sent, raised from the
            ``ValueError``.
    """
    try:
        check_instrument_url(url, argument="an order's instrument")
    except ValueError as error:
        raise UnexpectedResponseError(
            method="GET", url=STOCK_ORDERS_URL, body=order.raw, detail=str(error)
        ) from error


def _pair_symbols(state: ClientState, orders: list[CryptoOrder]) -> Routine[list[str]]:
    """Return each order's symbol, its pair's asset code then quote code, from one pairs read.

    Nothing is sent when ``orders`` is empty. Of pairs sharing an id, the first is used.
    Only ``id`` is read from a pair before it is kept (``read_field``); an unreadable ``id``
    raises.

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
    by_id: dict[str, CryptoCurrencyPair] = {}
    for item in items:
        pair_id = cast("str | None", read_field(CryptoCurrencyPair, item, "id"))
        if pair_id is not None and pair_id in named and pair_id not in by_id:
            by_id[pair_id] = build(CryptoCurrencyPair, item)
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
