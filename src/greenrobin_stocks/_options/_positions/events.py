"""``get_events``' routine: one stock's option events, kept to the accounts asked.

Whether Robinhood's events read takes an account isn't known: no option event has been read
from a live login. So the events are read once, whatever the number of accounts, and each is
kept or left out by the account its ``account`` URL names.
"""

from greenrobin_stocks._accounts import (
    AccountsAsked,
    account_url_number,
    asked_account_number,
    checked_account_numbers,
    not_an_account_url,
    read_accounts_asked,
)
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._market_data import instrument_id_for_symbol, normalize_symbol
from greenrobin_stocks._models.base import build, set_at_construction
from greenrobin_stocks._options._positions.models import OptionEvent
from greenrobin_stocks._options._positions.urls import EVENTS
from greenrobin_stocks._request import JSONValue, paginate


def option_events(
    state: ClientState, symbol: str, account_number: object
) -> Routine[list[OptionEvent]]:
    """Read one stock's option events of the default account, or of the accounts given.

    Requests go out in this order: the account listing's pages, the instrument lookup, then
    every page of the events, once. The symbol and the accounts are checked first, before
    anything is sent.

    Args:
        state: The client's state.
        symbol: The ticker; trimmed and upper-cased before it is sent.
        account_number: The caller's ``account_number``: ``None``, a ``str``, or a sequence of
            ``str``.

    Returns:
        The events of the accounts asked, in their order, each account's in Robinhood's
        order.

    Raises:
        TypeError: ``symbol`` isn't a ``str``, or ``account_number`` isn't a ``str``, or a sequence
            of ``str``; nothing is sent.
        ValueError: ``symbol`` is empty after trimming or holds a comma, or a number in
            ``account_number`` isn't ASCII letters and digits, or the sequence is empty, with
            nothing sent; or a number isn't one the listing holds, or matches two listed numbers
            only when letter case is ignored.
        DefaultAccountError: Without ``account_number``, Robinhood lists no account, or
            lists several and marks none or several as the default.
        UnknownSymbolError: Robinhood doesn't know the symbol.
        IncompleteResponseError: The instrument has no id.
        UnreadableFieldError: A listing entry or an event can't be read.
        UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
            hosts; the instrument lookup's answer isn't the shape it reads; or an event's
            ``account`` isn't an account URL, absent, null and ``""`` included.
        RequestFailedError: A request failed; no partial list is returned.
    """
    sent = normalize_symbol(symbol)
    numbers = checked_account_numbers(account_number)
    accounts = yield from read_accounts_asked(state, numbers)
    instrument_id = yield from instrument_id_for_symbol(state, sent)
    items = yield from paginate(state, EVENTS, params={"equity_instrument_id": instrument_id})
    kept: list[tuple[int, OptionEvent]] = []
    for item in items:
        event = _build_event(item, accounts)
        number = account_url_number(event.account)
        if number is None:
            raise not_an_account_url("an event", url=EVENTS, body=event.raw)
        asked = asked_account_number(number, accounts.asked, accounts.listed)
        if asked is not None:
            kept.append((accounts.asked.index(asked), event))
    # Callers get the events in the order of the accounts given; the sort is stable, so each
    # account's events keep Robinhood's order.
    kept.sort(key=lambda pair: pair[0])
    return [event for _, event in kept]


def _build_event(item: JSONValue, accounts: AccountsAsked) -> OptionEvent:
    """Build an event, its ``account_number`` the listed spelling its ``account`` URL matches.

    Raises:
        UnreadableFieldError: ``item`` holds a value a field can't read.
    """
    event = build(OptionEvent, item)
    number = account_url_number(event.account)
    if number is not None:
        number = asked_account_number(number, accounts.asked, accounts.listed)
    set_at_construction(event, _account_number=number)
    return event
