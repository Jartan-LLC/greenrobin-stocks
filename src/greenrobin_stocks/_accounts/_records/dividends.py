"""Dividends as response models, and the rules that read, total and summarize them.

``read_dividends_of`` reads each asked account's dividends with one filtered read, every
page, and checks that every dividend is of an account asked for; the total and the
per-instrument summary send no request.
"""

import datetime
from collections.abc import Iterable, Sequence
from decimal import Decimal

from greenrobin_stocks._accounts._records.figures import exact_sum, written
from greenrobin_stocks._accounts._records.urls import DIVIDENDS
from greenrobin_stocks._accounts._selection import (
    AccountsAsked,
    account_of_read,
    account_url_number,
    checked_account_numbers,
    read_accounts_asked,
)
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._models.base import (
    Model,
    UnreadableFieldError,
    boolean_field,
    build,
    count_field,
    date_field,
    id_field,
    number_field,
    text_field,
    timestamp_field,
)
from greenrobin_stocks._request import JSONValue, paginate

# The states whose amounts count toward a total.
COUNTED_STATES = frozenset({"paid", "reinvested"})


class Dividend(Model):
    """One dividend of one account, as Robinhood's dividend list gives it.

    It declares the fields below; every other key is in ``.raw``. Every field may be
    ``None`` when Robinhood leaves it out, sends it null or sends an empty string. Amounts
    are exact ``Decimal`` values, as Robinhood wrote them. ``state`` is text, so a state
    the library doesn't list, such as ``"pending"`` or ``"voided"``, still reads.

    Attributes:
        id: The dividend's id.
        cash_dividend_id: The id of the cash dividend it was paid from.
        url: The dividend's URL.
        account: The URL of the account it is paid to.
        account_number_rhs: The account's number at Robinhood Securities.
        instrument: The URL of the instrument that paid it.
        state: Its state, such as ``"paid"``, ``"reinvested"`` or ``"pending"``.
        amount: The amount paid.
        gross_amount: The amount before withholding and fees.
        fee: The fee taken.
        rate: The dividend per share.
        position: The shares the dividend was paid on.
        withholding: The tax withheld.
        nra_withholding: The tax withheld for a non-resident alien.
        record_date: The record date.
        payable_date: The payable date.
        ex_dividend_date: The ex-dividend date.
        paid_at: When it was paid.
        drip_enabled: Whether it was set to be reinvested.
        is_primary_account: Whether the account is the login's primary account.
        is_early_dividend: Whether it was paid early.
        days_early: How many days early it was paid.
    """

    id: str | None = id_field()
    cash_dividend_id: str | None = id_field()
    url: str | None = text_field()
    account: str | None = text_field()
    account_number_rhs: str | None = text_field()
    instrument: str | None = text_field()
    state: str | None = text_field()
    amount: Decimal | None = number_field()
    gross_amount: Decimal | None = number_field()
    fee: Decimal | None = number_field()
    rate: Decimal | None = number_field()
    position: Decimal | None = number_field()
    withholding: Decimal | None = number_field()
    nra_withholding: Decimal | None = number_field()
    record_date: datetime.date | None = date_field()
    payable_date: datetime.date | None = date_field()
    ex_dividend_date: datetime.date | None = date_field()
    paid_at: datetime.datetime | None = timestamp_field()
    drip_enabled: bool | None = boolean_field()
    is_primary_account: bool | None = boolean_field()
    is_early_dividend: bool | None = boolean_field()
    days_early: int | None = count_field()


class DividendSummary(Model):
    """One stock's dividend figures, computed from a list of dividends with no request.

    Its ``.raw`` holds the figures under their names as written decimal strings,
    ``None`` where a figure is absent. Every field may be ``None``.

    Attributes:
        dividend_rate: The ``rate`` of the stock's first dividend in the list, whatever
            its state.
        total_dividend: The ``amount`` of that same dividend.
        amount_paid_to_date: The exact sum of the stock's paid and reinvested amounts;
            pending, voided and other dividends are left out, and nothing is rounded.
    """

    dividend_rate: Decimal | None = number_field()
    total_dividend: Decimal | None = number_field()
    amount_paid_to_date: Decimal | None = number_field()


def read_dividends_of(state: ClientState, accounts: AccountsAsked) -> Routine[list[Dividend]]:
    """Read each asked account's dividends, every page, one filtered read per account in order.

    Each dividend is told by its own ``account`` URL, read on every item before anything
    else of it: its path must be ``/accounts/<number>/``, with or without the trailing slash,
    and the number must be the account its read was for, as ``account_of_read`` checks it. A
    dividend is never dropped, which would under-report a total.

    Args:
        state: The client's state.
        accounts: The accounts to read, and the listing's numbers to match a dividend's
            number against; ``listed`` empty compares exactly.

    Returns:
        Every dividend, account by account, each account's in Robinhood's order; no partial
        list on a failure.

    Raises:
        UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
            hosts; or a dividend is of another account than the one its read was for.
        UnreadableFieldError: A dividend isn't a JSON object, or its ``account`` isn't text,
            is absent or isn't an account URL; or it holds a value its model can't read.
    """
    found: list[Dividend] = []
    for number in accounts.asked:
        entries = yield from paginate(state, DIVIDENDS, params={"account_numbers": number})
        for entry in entries:
            named = _entry_account_number(entry)
            account_of_read(
                named, accounts.listed, (number,), record="a dividend", url=DIVIDENDS, body=entry
            )
            found.append(build(Dividend, entry))
    return found


def total_dividends(dividends: Iterable[Dividend]) -> Decimal:
    """Add the amounts of the paid and reinvested dividends, exactly.

    Any other state, such as ``"pending"`` or ``"voided"``, is left out, and its
    ``amount`` is never read. The sum is exact whatever the caller's ``decimal`` context.

    Args:
        dividends: The dividends to total.

    Returns:
        The exact sum; ``Decimal(0)`` when none counts.

    Raises:
        UnreadableFieldError: A paid or reinvested dividend has no ``amount``.
    """
    return exact_sum(
        _amount(dividend) for dividend in dividends if dividend.state in COUNTED_STATES
    )


def summarize_dividends(instrument: str, dividends: Sequence[Dividend]) -> DividendSummary | None:
    """Compute one stock's dividend figures from a list of dividends, with no request.

    Args:
        instrument: The stock's instrument URL.
        dividends: The dividends to read, in the order given.

    Returns:
        The summary of the dividends whose ``instrument`` is ``instrument``; ``None``
        when none is.

    Raises:
        UnreadableFieldError: A paid or reinvested dividend of the stock has no
            ``amount``.
    """
    matching = [dividend for dividend in dividends if dividend.instrument == instrument]
    if not matching:
        return None
    first = matching[0]
    return build(
        DividendSummary,
        {
            "dividend_rate": None if first.rate is None else written(first.rate),
            "total_dividend": None if first.amount is None else written(first.amount),
            "amount_paid_to_date": written(total_dividends(matching)),
        },
    )


def check_dividend_data(value: object) -> list[Dividend]:
    """Check ``get_dividends_by_instrument``'s ``dividend_data``, reading it once.

    Args:
        value: The caller's ``dividend_data``.

    Returns:
        Its dividends, as a list.

    Raises:
        TypeError: ``value`` isn't an iterable of ``Dividend`` models.
    """
    message = (
        "dividend_data must be an iterable of Dividend models: pass what get_dividends() returns"
    )
    if not isinstance(value, Iterable):
        raise TypeError(message)
    dividends: list[Dividend] = []
    for item in value:  # pyright: ignore[reportUnknownVariableType] -- each item is checked below
        if not isinstance(item, Dividend):
            raise TypeError(message)
        dividends.append(item)
    return dividends


def account_dividends(state: ClientState, account_number: object) -> Routine[list[Dividend]]:
    """Read the dividends of the default account, or of the account or accounts given.

    Args:
        state: The client's state.
        account_number: ``None`` for the default account, a number, or a sequence of them; its form
            is checked before anything is sent.

    Returns:
        As ``read_dividends_of`` returns them, in the order of the accounts given.

    Raises:
        TypeError: As ``checked_account_numbers`` raises it; nothing is sent.
        ValueError: As ``checked_account_numbers`` raises it, with nothing sent; or as
            ``read_accounts_asked`` raises it.
        DefaultAccountError: As ``read_accounts_asked`` raises it.
        UnexpectedResponseError: As ``read_accounts_asked`` or ``read_dividends_of``
            raises it.
        UnreadableFieldError: As ``read_accounts_asked`` or ``read_dividends_of`` raises
            it.
    """
    numbers = checked_account_numbers(account_number)
    accounts = yield from read_accounts_asked(state, numbers)
    return (yield from read_dividends_of(state, accounts))


def account_dividend_total(state: ClientState, account_number: object) -> Routine[Decimal]:
    """Total the dividends of the default account, or of the account or accounts given.

    Args:
        state: The client's state.
        account_number: As ``account_dividends`` takes it.

    Returns:
        The exact sum of the paid and reinvested amounts.

    Raises:
        TypeError: As ``account_dividends`` raises it.
        ValueError: As ``account_dividends`` raises it.
        DefaultAccountError: As ``account_dividends`` raises it.
        UnexpectedResponseError: As ``account_dividends`` raises it.
        UnreadableFieldError: As ``account_dividends`` raises it, or a counted dividend
            has no ``amount``.
    """
    dividends = yield from account_dividends(state, account_number)
    return total_dividends(dividends)


def instrument_summary(instrument: str, dividend_data: object) -> Routine[DividendSummary | None]:
    """Summarize one stock's dividends from the caller's list: a routine with no effect.

    It is a routine, though it sends nothing, because every client method runs one, as
    ``greenrobin_stocks._core.seam`` states; ``requires_login`` on the method still requires
    a login.

    Args:
        instrument: The stock's instrument URL.
        dividend_data: The caller's dividends; checked first.

    Returns:
        As ``summarize_dividends`` returns it.

    Raises:
        TypeError: ``dividend_data`` isn't an iterable of ``Dividend`` models.
        UnreadableFieldError: As ``summarize_dividends`` raises it.
    """
    dividends = check_dividend_data(dividend_data)
    yield from ()
    return summarize_dividends(instrument, dividends)


def _entry_account_number(entry: JSONValue) -> str:
    """Read the account number of a dividend as received, raising as ``Dividend`` would."""
    if not isinstance(entry, dict):
        msg = "Dividend: expected a JSON object"
        raise UnreadableFieldError(msg)
    url = entry.get("account")
    if url is not None and not isinstance(url, str):
        msg = "Dividend.account: expected a string"
        raise UnreadableFieldError(msg)
    number = account_url_number(url)
    if number is None:
        msg = "Dividend.account: expected an account URL"
        raise UnreadableFieldError(msg)
    return number


def _amount(dividend: Dividend) -> Decimal:
    if dividend.amount is None:
        msg = "Dividend.amount: expected a decimal number"
        raise UnreadableFieldError(msg)
    return dividend.amount
