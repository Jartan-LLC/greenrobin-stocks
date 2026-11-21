"""The holdings routines: one request plan, composed from consumed operations, in a fixed order.

Every request comes from an operation another sub-package or slot owns, run with
``yield from``, each step starting only after the one before has returned: the account
step, each account's positions, each portfolio, the instruments by id, one quotes and one
fundamentals request, then the dividends when asked. None of them grows with the number of
positions, except at a page boundary. Every failure raises for the whole call; nothing is
remembered between calls.
"""

from collections.abc import Sequence

from greenrobin_stocks._accounts._holdings.assembly import (
    AccountRecords,
    HeldPosition,
    holding,
    key_of,
    refs_for,
    symbols_sent,
)
from greenrobin_stocks._accounts._holdings.models import Holding
from greenrobin_stocks._accounts._records import (
    Dividend,
    StockPosition,
    dividends_of_account,
    read_dividends,
    read_open_positions,
)
from greenrobin_stocks._accounts._selection import (
    Account,
    list_accounts,
    read_portfolio,
    resolve_account,
)
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._market_data import (
    StockQuote,
    UnknownSymbol,
    instruments_for_ids,
    quotes_for_symbols,
)
from greenrobin_stocks._market_data._company import Fundamentals, fundamentals_for_refs
from greenrobin_stocks._models.base import UnreadableFieldError

# A position with its lower-cased instrument id, before its instrument is read.
_Position = tuple[StockPosition, str]
# One account's records and its open positions.
_Group = tuple[AccountRecords, list[_Position]]


def holdings_of_account(
    state: ClientState, account_number: str | None, with_dividends: bool
) -> Routine[dict[str, Holding]]:
    """The holdings of the given or the default account, as ``build_holdings`` returns them.

    Args:
        state: The client's state.
        account_number: The account's number, or ``None`` for the marked default.
        with_dividends: Whether to read the account's dividends too.

    Returns:
        The holdings by symbol, in position order; ``{}`` with no open position. A holding
        with no symbol, or with one an earlier holding has, is keyed by its instrument id.

    Raises:
        UnreadableFieldError: Two positions in one instrument would be keyed alike.
    """
    account = yield from resolve_account(state, account_number)
    number = _number(account)
    positions = yield from _open_positions(state, number)
    if not positions:
        return {}
    portfolio = yield from read_portfolio(state, number)
    groups = [(AccountRecords(number=number, account=account, portfolio=portfolio), positions)]
    assembled = yield from _assembled(state, groups, with_dividends)
    holdings: dict[str, Holding] = {}
    for held, one in assembled:
        key = key_of(held)
        # A delisted stock's ticker can be reused, so two positions can share a symbol;
        # keying the later one by its instrument id keeps both.
        if key in holdings:
            key = held.instrument_id
        if key in holdings:
            msg = "StockPosition.instrument_id: expected a key no other holding has"
            raise UnreadableFieldError(msg)
        holdings[key] = one
    return holdings


def holdings_of_every_account(state: ClientState, with_dividends: bool) -> Routine[list[Holding]]:
    """The holdings of every listed account, as ``build_all_holdings`` returns them.

    The default-account rule isn't used.

    Args:
        state: The client's state.
        with_dividends: Whether to read the accounts' dividends too.

    Returns:
        Each account's holdings in position order, accounts in listing order; ``[]`` with
        no open position in any.
    """
    accounts = yield from list_accounts(state)
    held: list[tuple[str, Account, list[_Position]]] = []
    for account in accounts:
        # Passing None on would read every account's positions as this one's.
        number = _number(account)
        positions = yield from _open_positions(state, number)
        held.append((number, account, positions))
    groups: list[_Group] = []
    for number, account, positions in held:
        if positions:
            portfolio = yield from read_portfolio(state, number)
            records = AccountRecords(number=number, account=account, portfolio=portfolio)
            groups.append((records, positions))
    if not groups:
        return []
    assembled = yield from _assembled(state, groups, with_dividends)
    return [one for _, one in assembled]


def _number(account: Account) -> str:
    if account.account_number is None:
        msg = "Account.account_number: expected a string"
        raise UnreadableFieldError(msg)
    return account.account_number


def _open_positions(state: ClientState, number: str) -> Routine[list[_Position]]:
    """One account's open positions, each with its instrument id, checked before any request."""
    positions = yield from read_open_positions(state, number)
    checked: list[_Position] = []
    for position in positions:
        # A position without an instrument id can't be batched; dropping it would thin the
        # holdings silently.
        if position.instrument_id is None:
            msg = "StockPosition.instrument_id: expected a hyphenated UUID"
            raise UnreadableFieldError(msg)
        checked.append((position, position.instrument_id.lower()))
    return checked


def _assembled(
    state: ClientState, groups: Sequence[_Group], with_dividends: bool
) -> Routine[list[tuple[HeldPosition, Holding]]]:
    """Read every group's instruments, quotes, fundamentals and dividends; then each holding."""
    flat = [(records, *position) for records, positions in groups for position in positions]
    entries = yield from instruments_for_ids(state, [instrument_id for *_, instrument_id in flat])
    helds = [
        HeldPosition(position=position, instrument_id=instrument_id, records=records, entry=entry)
        for (records, position, instrument_id), entry in zip(flat, entries, strict=True)
    ]
    symbols = symbols_sent(helds)
    quotes: dict[str, StockQuote | UnknownSymbol] = {}
    fundamentals: dict[str, Fundamentals | UnknownSymbol] = {}
    if symbols:
        quoted = yield from quotes_for_symbols(state, symbols)
        quotes = dict(zip(symbols, quoted, strict=True))
        answered = yield from fundamentals_for_refs(state, refs_for(helds, symbols))
        fundamentals = dict(zip(symbols, answered, strict=True))
    dividends: dict[str, list[Dividend]] | None = None
    if with_dividends:
        every = yield from read_dividends(state)
        dividends = {
            records.number: dividends_of_account(every, records.number) for records, _ in groups
        }
    return [
        (held, holding(held, quotes=quotes, fundamentals=fundamentals, dividends=dividends))
        for held in helds
    ]
