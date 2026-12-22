"""The holdings routines: one request plan, composed from consumed operations, in a fixed order.

Every request comes from an operation another sub-package or slot owns, run with
``yield from``, each step starting only after the one before has returned: the account
step, each account's positions, each portfolio, the instruments by id, the quotes and the
fundamentals, then each account's dividends when asked. The quotes and fundamentals
requests are both left out when no holding that isn't inactive has a symbol, and the
fundamentals requests when every quote names an instrument no holding has. The
instruments, quotes and fundamentals are read in batches, of ``INSTRUMENTS_BATCH`` ids,
``QUOTES_BATCH`` symbols and ``FUNDAMENTALS_BATCH`` symbols (``_market_data``'s constants),
so their requests grow by one per batch, and a read grows by one at each page boundary. Every
failure raises for the whole call; nothing is remembered between calls.
"""

from collections.abc import Sequence

from greenrobin_stocks._accounts._holdings.assembly import (
    AccountPosition,
    AccountRecords,
    HeldPosition,
    OpenPosition,
    asked_symbols,
    build_holding,
    fundamentals_refs,
    keyed,
)
from greenrobin_stocks._accounts._holdings.models import StockHolding
from greenrobin_stocks._accounts._records import (
    Dividend,
    StockPosition,
    read_dividends_of,
    read_positions,
    repeated_instrument,
)
from greenrobin_stocks._accounts._selection import (
    Account,
    AccountsAsked,
    account_number_of,
    list_accounts,
    read_chosen_account,
    read_portfolio,
)
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._market_data import (
    Fundamentals,
    StockQuote,
    UnknownSymbol,
    fundamentals_for_refs,
    instruments_for_ids,
    quotes_for_symbols,
)
from greenrobin_stocks._models.base import UnreadableFieldError


def holdings_of_account(
    state: ClientState, account_number: str | None, with_dividends: bool
) -> Routine[dict[str, StockHolding]]:
    """The holdings of the given or the default account, as ``build_holdings`` returns them.

    Args:
        state: The client's state.
        account_number: The account's number, or ``None`` for the default account.
        with_dividends: Whether to read the account's dividends too.

    Returns:
        The holdings, keyed as ``keyed`` keys them; ``{}`` with no open position.

    Raises:
        DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
            several and marks none or several as the default.
        TypeError: ``account_number`` isn't a ``str``, or ``with_dividends`` isn't a ``bool``
            (``0`` and ``1`` included); nothing is sent.
        ValueError: ``account_number`` isn't ASCII letters and digits, with nothing sent; or
            it isn't one of the listed accounts, or matches two of them only when letter
            case is ignored.
        UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
            hosts; or an answer doesn't match what was asked one to one, or two of the
            account's open positions name one instrument, or a position or the portfolio is of
            another account, or names none; or, with ``with_dividends``, a dividend is of
            another account, or names none.
        RequestFailedError: A request failed.
        UnreadableFieldError: A value can't be read, ``choose_account``'s cases included, a
            position has no instrument id, or two holdings would be keyed alike; or, without
            ``account_number``, the default account has no number or one that isn't ASCII
            letters and digits; or, with ``with_dividends``, a paid or reinvested dividend has
            no amount, or a dividend isn't a JSON object or its ``account`` isn't text.
    """
    _check_bool("with_dividends", with_dividends)
    chosen = yield from read_chosen_account(state, account_number)
    number, listed = chosen.number, chosen.listed
    positions = yield from _open_positions(state, number, listed=listed)
    if not positions:
        return {}
    placed = yield from _in_account(state, number, chosen.account, positions, listed=listed)
    assembled = yield from _assembled(state, placed, with_dividends, listed=listed)
    return keyed(assembled)


def holdings_of_every_account(
    state: ClientState, with_dividends: bool
) -> Routine[list[StockHolding]]:
    """The holdings of every listed account, as ``build_all_holdings`` returns them.

    The default-account rule isn't used.

    Args:
        state: The client's state.
        with_dividends: Whether to read the accounts' dividends too.

    Returns:
        Each account's holdings in position order, accounts in listing order; ``[]`` with
        no open position in any.

    Raises:
        TypeError: ``with_dividends`` isn't a ``bool`` (``0`` and ``1`` included); nothing is
            sent.
        UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
            hosts; or an answer doesn't match what was asked one to one, or two of one
            account's open positions name one instrument, or a position or a portfolio read for
            one account is of another, or names none; or, with ``with_dividends``, a dividend
            read for one account is of another, or names none.
        RequestFailedError: A request failed.
        UnreadableFieldError: A value can't be read, a listed account has no number or one
            that isn't ASCII letters and digits, or a position has no instrument id; or, with
            ``with_dividends``, a paid or reinvested dividend has no amount, or a dividend isn't
            a JSON object or its ``account`` isn't text.
    """
    _check_bool("with_dividends", with_dividends)
    accounts = yield from list_accounts(state)
    # asked_account_number skips a listed number that isn't ASCII letters and digits;
    # account_number_of refuses that account below, after the accounts listed before it.
    listed = tuple(account.account_number for account in accounts if account.account_number)
    opened: list[tuple[str, Account, list[OpenPosition]]] = []
    for account in accounts:
        # An account with no usable number raises here: its positions can't be read by number.
        number = account_number_of(account)
        positions = yield from _open_positions(state, number, listed=listed)
        opened.append((number, account, positions))
    placed: list[AccountPosition] = []
    for number, account, positions in opened:
        if positions:
            placed += yield from _in_account(state, number, account, positions, listed=listed)
    if not placed:
        return []
    assembled = yield from _assembled(state, placed, with_dividends, listed=listed)
    return [one for _, one in assembled]


def _check_bool(name: str, value: object) -> None:
    """Refuse a ``value`` that isn't a ``bool``, ``0`` and ``1`` included, naming ``name``."""
    if not isinstance(value, bool):
        msg = f"{name} must be a bool, not {type(value).__name__}"
        raise TypeError(msg)


def _open_positions(
    state: ClientState, number: str, *, listed: tuple[str, ...]
) -> Routine[list[OpenPosition]]:
    """One account's open positions, each with its instrument id.

    A position is of the account when ``asked_account_number`` matches its number to
    ``number`` against ``listed``. A position without an instrument id is refused, then
    positions naming one instrument, its id compared lower-cased, before anything else is read.
    """
    asked = AccountsAsked(asked=(number,), listed=listed)
    positions = yield from read_positions(state, asked, open_only=True)
    checked: list[OpenPosition] = []
    by_instrument: dict[str, list[StockPosition]] = {}
    for position in positions:
        # A position without an instrument id can't be batched; dropping it would thin the
        # holdings silently.
        if position.instrument_id is None:
            raise UnreadableFieldError(
                model="StockPosition", path="instrument_id", expected="a hyphenated UUID"
            )
        instrument_id = position.instrument_id.lower()
        by_instrument.setdefault(instrument_id, []).append(position)
        checked.append(OpenPosition(position=position, instrument_id=instrument_id))
    for sharing in by_instrument.values():
        if len(sharing) > 1:
            raise repeated_instrument(sharing)
    return checked


def _in_account(
    state: ClientState,
    number: str,
    account: Account,
    positions: list[OpenPosition],
    *,
    listed: tuple[str, ...],
) -> Routine[list[AccountPosition]]:
    """One account's open positions, each with that account's records, its portfolio read.

    ``number`` is the account's, already checked by ``account_number_of``; the portfolio is
    matched to it against ``listed``, as its positions are.
    """
    portfolio = yield from read_portfolio(state, number, listed=listed)
    records = AccountRecords(account=account, portfolio=portfolio)
    return [
        AccountPosition(position=one.position, instrument_id=one.instrument_id, records=records)
        for one in positions
    ]


def _assembled(
    state: ClientState,
    placed: Sequence[AccountPosition],
    with_dividends: bool,
    *,
    listed: tuple[str, ...],
) -> Routine[list[tuple[HeldPosition, StockHolding]]]:
    """Read the positions' instruments, quotes, fundamentals and dividends; then each holding.

    Each account's dividends are read on their own and matched to that account against
    ``listed``, as its positions are.
    """
    entries = yield from instruments_for_ids(state, [one.instrument_id for one in placed])
    held_positions = [
        HeldPosition(
            position=one.position,
            instrument_id=one.instrument_id,
            records=one.records,
            entry=entry,
        )
        for one, entry in zip(placed, entries, strict=True)
    ]
    symbols = asked_symbols(held_positions)
    quotes: dict[str, StockQuote | UnknownSymbol] = {}
    fundamentals: dict[str, Fundamentals | UnknownSymbol] = {}
    if symbols:
        quoted = yield from quotes_for_symbols(state, symbols)
        quotes = dict(zip(symbols, quoted, strict=True))
        refs = fundamentals_refs(held_positions, quotes)
        answered = yield from fundamentals_for_refs(state, refs)
        fundamentals = dict(zip((ref.id for ref in refs), answered, strict=True))
    dividends: dict[str, list[Dividend]] | None = None
    if with_dividends:
        dividends = {}
        for number in dict.fromkeys(account_number_of(one.records.account) for one in placed):
            asked = AccountsAsked(asked=(number,), listed=listed)
            dividends[number] = yield from read_dividends_of(state, asked)
    return [
        (held, build_holding(held, quotes=quotes, fundamentals=fundamentals, dividends=dividends))
        for held in held_positions
    ]
