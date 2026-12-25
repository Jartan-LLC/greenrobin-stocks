"""Dividends as response models, and the rules that read, total and summarize them.

``read_dividends_of`` reads each asked account's dividends with one filtered read, every
page, and checks that every dividend is of an account asked for; the total and the
per-instrument summary send no request.

It also holds the methods of both clients that read the dividends.
"""

import datetime
from collections.abc import Iterable, Sequence
from decimal import Decimal
from typing import cast

from greenrobin_stocks._accounts._records.account_reads import EntryAccount, read_each_account
from greenrobin_stocks._accounts._records.figures import build_from_figures, exact_sum
from greenrobin_stocks._accounts._records.urls import DIVIDENDS
from greenrobin_stocks._accounts._selection import (
    AccountsAsked,
    account_url_number,
    asked_account_number,
    checked_account_numbers,
    not_an_account_url,
    read_accounts_asked,
)
from greenrobin_stocks._core import AsyncCore, ClientState, Routine, SyncCore, requires_login
from greenrobin_stocks._market_data import check_instrument_url
from greenrobin_stocks._models.base import (
    Model,
    UnreadableFieldError,
    boolean_field,
    count_field,
    date_field,
    guaranteed,
    id_field,
    number_field,
    set_at_construction,
    text_field,
    timestamp_field,
)
from greenrobin_stocks._models.model import read_field
from greenrobin_stocks._request import JSONValue

# The states whose amounts count toward a total.
COUNTED_STATES = frozenset({"paid", "reinvested"})


class Dividend(Model):
    """One dividend of one account, as Robinhood's dividend list gives it.

    ``account_number`` is the number of the account it is paid to, read from its ``account`` URL. It
    declares the fields below; every other key is in ``.raw``. Every field but ``account``, which
    the read checks is an account URL, may be ``None`` when Robinhood leaves it out, sends it null
    or sends an empty string. Amounts are exact ``Decimal`` values, as Robinhood wrote them.
    ``state`` is text, so a state the library doesn't list, such as ``"pending"`` or ``"voided"``,
    still reads.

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
    account: str = guaranteed(text_field())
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

    @property
    def account_number(self) -> str | None:
        """The number of the account the dividend is of, read from its ``account`` URL.

        In the listing's spelling: the read matches the number against the account listing,
        and this is the listed number it matched, as ``StockHolding.account_number`` holds it.
        ``None`` on a model not built by a client method.
        """
        return cast("str | None", vars(self).get("_account_number"))


class DividendSummary(Model):
    """One stock's dividend figures, computed from a list of dividends with no request.

    Its ``.raw`` holds the figures under their names as written decimal strings,
    ``None`` where a figure is absent. Every field but
    ``amount_paid_to_date``, a sum that is ``0`` when no dividend counts, may be ``None``.

    Attributes:
        dividend_rate: The ``rate`` of the stock's first dividend in the list, whatever
            its state.
        first_dividend_amount: The ``amount`` of that same dividend: one dividend's amount,
            not a total, which is ``amount_paid_to_date``. "First" is by the list's order: for
            ``get_dividends()``'s list, the order Robinhood lists the dividends in, which
            Robinhood doesn't guarantee, so the first isn't always the latest.
        amount_paid_to_date: The exact sum of the stock's paid and reinvested amounts;
            pending, voided and other dividends are left out, and nothing is rounded.
    """

    dividend_rate: Decimal | None = number_field()
    first_dividend_amount: Decimal | None = number_field()
    amount_paid_to_date: Decimal = guaranteed(number_field())


def read_dividends_of(state: ClientState, accounts: AccountsAsked) -> Routine[list[Dividend]]:
    """Read each asked account's dividends, every page, one filtered read per account in order.

    Each dividend is told by its own ``account`` URL, read on every item before anything
    else of it: its path must be ``/accounts/<number>/``, with or without the trailing slash,
    and the number must be the account its read was for, as ``account_of_read`` checks it. A
    dividend is never dropped, which would under-report a total. Each dividend's
    ``account_number`` is set to the listed spelling that check matched.

    Args:
        state: The client's state.
        accounts: The accounts to read, and the listing's numbers to match a dividend's
            number against; ``listed`` empty compares exactly.

    Returns:
        Every dividend, account by account, each account's in Robinhood's order; no partial
        list on a failure.

    Raises:
        UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
            hosts; or a dividend is of another account than the one its read was for, or its
            ``account`` is absent or isn't an account URL.
        UnreadableFieldError: A dividend isn't a JSON object, or its ``account`` isn't text;
            or it holds a value its model can't read.
    """
    dividends = yield from read_each_account(
        state,
        accounts,
        Dividend,
        EntryAccount(_entry_account_number),
        record="a dividend",
        read=lambda number: (DIVIDENDS, {"account_numbers": number}),
    )
    for dividend in dividends:
        _set_account_number(dividend, accounts)
    return dividends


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
    return build_from_figures(
        DividendSummary,
        {
            "dividend_rate": first.rate,
            "first_dividend_amount": first.amount,
            "amount_paid_to_date": total_dividends(matching),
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
    remedy = "pass what get_dividends() returns"
    whole = (
        f"dividend_data must be an iterable of Dividend models, not {type(value).__name__}; "
        f"{remedy}"
    )
    if not isinstance(value, Iterable):
        raise TypeError(whole)
    items = cast("Iterable[object]", value)
    # A text is named whole, since its first character or byte is no entry the caller passed.
    is_text = isinstance(value, str | bytes | bytearray)
    dividends: list[Dividend] = []
    for index, item in enumerate(items):
        if not isinstance(item, Dividend):
            # Refused here, not before the loop, so an empty text gives [] as any empty iterable
            # does.
            if is_text:
                raise TypeError(whole)
            msg = (
                f"entry {index} of dividend_data must be a Dividend, not {type(item).__name__}; "
                f"{remedy}"
            )
            raise TypeError(msg)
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
        instrument: The stock's instrument URL, as ``Dividend.instrument`` holds it; checked
            first.
        dividend_data: The caller's dividends; checked after ``instrument``.

    Returns:
        As ``summarize_dividends`` returns it.

    Raises:
        TypeError: ``instrument`` isn't a ``str``, or ``dividend_data`` isn't an iterable of
            ``Dividend`` models.
        ValueError: As ``check_instrument_url`` raises it for ``instrument``.
        UnreadableFieldError: As ``summarize_dividends`` raises it.
    """
    check_instrument_url(instrument, argument="instrument")
    dividends = check_dividend_data(dividend_data)
    yield from ()
    return summarize_dividends(instrument, dividends)


def _entry_account_number(entry: JSONValue) -> str:
    """Read the account number of a dividend as received.

    An entry that isn't a JSON object, or an ``account`` that isn't text, raises
    ``UnreadableFieldError`` as ``Dividend`` would; an ``account`` absent, null, empty or not
    an account URL raises ``UnexpectedResponseError`` with the entry as ``body``.
    """
    url = read_field(Dividend, entry, "account")
    number = account_url_number(url if isinstance(url, str) else None)
    if number is None:
        raise not_an_account_url("a dividend", url=DIVIDENDS, body=entry)
    return number


def _set_account_number(dividend: Dividend, accounts: AccountsAsked) -> None:
    """Set a checked dividend's ``account_number``: the number its URL names, as listed."""
    number = account_url_number(dividend.account)
    if number is not None:
        number = asked_account_number(number, accounts.asked, accounts.listed)
    set_at_construction(dividend, _account_number=number)


def _amount(dividend: Dividend) -> Decimal:
    if dividend.amount is None:
        raise UnreadableFieldError(model="Dividend", path="amount", expected="a decimal number")
    return dividend.amount


class SyncMethods(SyncCore):
    """The dividend methods on ``Client``."""

    @requires_login
    def get_dividends(self, *, account_number: str | Sequence[str] | None = None) -> list[Dividend]:
        """Read the default account's dividends, or those of the account or accounts given.

        Dividends of every state are read, and every page.

        Args:
            account_number: The account or accounts to read (a ``str``, or a sequence of ``str``);
                ``None`` reads the default account.

        Returns:
            The dividends, in the order of the accounts given, each account's records in
            Robinhood's order; ``[]`` when there is none.

        Raises:
            TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; a set or a
                generator raises it too.
            ValueError: A number in ``account_number`` isn't ASCII letters and digits, the sequence
                is empty, or a number isn't one the listing holds, or matches two listed numbers
                only when letter case is ignored; a sequence's entry is named ``account_number[i]``.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            UnreadableFieldError: A dividend returned holds a value its model can't read, or a
                dividend isn't a JSON object or its ``account`` isn't text; or a listed entry
                isn't a JSON object, or, without ``account_number``, has an ``is_default`` other
                than ``true``, ``false``, ``null`` or ``""``, or, given ``account_number``, has an
                ``account_number`` that isn't a string; or, without ``account_number``, the default
                account has no number or one that isn't ASCII letters and digits.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; or a dividend is of an account not asked for, or names none.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
        """
        return self._run(account_dividends(self._state, account_number))

    @requires_login
    def get_total_dividends(self, *, account_number: str | Sequence[str] | None = None) -> Decimal:
        """Add up the paid and reinvested dividends, exactly, reading every page.

        It totals the default account's dividends, or those of the account or accounts given.
        Other states, such as ``"pending"``, don't count, and nothing is rounded.

        Args:
            account_number: The account or accounts to read (a ``str``, or a sequence of ``str``);
                ``None`` reads the default account.

        Returns:
            The exact total; ``Decimal(0)`` when no dividend counts.

        Raises:
            TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; a set or a
                generator raises it too.
            ValueError: A number in ``account_number`` isn't ASCII letters and digits, the sequence
                is empty, or a number isn't one the listing holds, or matches two listed numbers
                only when letter case is ignored; a sequence's entry is named ``account_number[i]``.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            UnreadableFieldError: A dividend totalled holds a value its model can't read, a
                paid or reinvested one has no amount, or a dividend isn't a JSON object or its
                ``account`` isn't text; or a listed entry isn't a JSON object, or, without
                ``account_number``, has an ``is_default`` other than ``true``, ``false``, ``null``
                or ``""``, or, given ``account_number``, has an ``account_number`` that isn't a
                string; or, without ``account_number``, the default account has no number or one
                that isn't ASCII letters and digits.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; or a dividend is of an account not asked for, or names none.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
        """
        return self._run(account_dividend_total(self._state, account_number))

    @requires_login
    def get_dividends_by_instrument(
        self, instrument: str, dividend_data: Iterable[Dividend]
    ) -> DividendSummary | None:
        """Compute one stock's dividend figures from the dividends ``get_dividends`` read.

        It sends no request. ``DividendSummary`` says how each figure is computed.

        Args:
            instrument: The stock's instrument URL, the one a ``Dividend.instrument`` holds,
                not its symbol.
            dividend_data: What ``get_dividends()`` returns.

        Returns:
            The stock's figures; ``None`` when no dividend in ``dividend_data`` is the
            stock's.

        Raises:
            TypeError: ``instrument`` isn't a ``str``, or ``dividend_data`` isn't an iterable
                of ``Dividend`` models.
            ValueError: ``instrument`` isn't an https URL on Robinhood's hosts with the path
                ``/instruments/<id>/`` and no query, fragment, user name or password.
            UnreadableFieldError: A paid or reinvested dividend of the stock has no amount.
            LoginRequiredError: The client isn't logged in.
        """
        return self._run(instrument_summary(instrument, dividend_data))


class AsyncMethods(AsyncCore):
    """The dividend methods on ``AsyncClient``, as coroutines."""

    @requires_login
    async def get_dividends(
        self, *, account_number: str | Sequence[str] | None = None
    ) -> list[Dividend]:
        """Read the default account's dividends, or those of the account or accounts given.

        Dividends of every state are read, and every page.

        Args:
            account_number: The account or accounts to read (a ``str``, or a sequence of ``str``);
                ``None`` reads the default account.

        Returns:
            The dividends, in the order of the accounts given, each account's records in
            Robinhood's order; ``[]`` when there is none.

        Raises:
            TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; a set or a
                generator raises it too.
            ValueError: A number in ``account_number`` isn't ASCII letters and digits, the sequence
                is empty, or a number isn't one the listing holds, or matches two listed numbers
                only when letter case is ignored; a sequence's entry is named ``account_number[i]``.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            UnreadableFieldError: A dividend returned holds a value its model can't read, or a
                dividend isn't a JSON object or its ``account`` isn't text; or a listed entry
                isn't a JSON object, or, without ``account_number``, has an ``is_default`` other
                than ``true``, ``false``, ``null`` or ``""``, or, given ``account_number``, has an
                ``account_number`` that isn't a string; or, without ``account_number``, the default
                account has no number or one that isn't ASCII letters and digits.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; or a dividend is of an account not asked for, or names none.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
        """
        return await self._run(account_dividends(self._state, account_number))

    @requires_login
    async def get_total_dividends(
        self, *, account_number: str | Sequence[str] | None = None
    ) -> Decimal:
        """Add up the paid and reinvested dividends, exactly, reading every page.

        It totals the default account's dividends, or those of the account or accounts given.
        Other states, such as ``"pending"``, don't count, and nothing is rounded.

        Args:
            account_number: The account or accounts to read (a ``str``, or a sequence of ``str``);
                ``None`` reads the default account.

        Returns:
            The exact total; ``Decimal(0)`` when no dividend counts.

        Raises:
            TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; a set or a
                generator raises it too.
            ValueError: A number in ``account_number`` isn't ASCII letters and digits, the sequence
                is empty, or a number isn't one the listing holds, or matches two listed numbers
                only when letter case is ignored; a sequence's entry is named ``account_number[i]``.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            UnreadableFieldError: A dividend totalled holds a value its model can't read, a
                paid or reinvested one has no amount, or a dividend isn't a JSON object or its
                ``account`` isn't text; or a listed entry isn't a JSON object, or, without
                ``account_number``, has an ``is_default`` other than ``true``, ``false``, ``null``
                or ``""``, or, given ``account_number``, has an ``account_number`` that isn't a
                string; or, without ``account_number``, the default account has no number or one
                that isn't ASCII letters and digits.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; or a dividend is of an account not asked for, or names none.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
        """
        return await self._run(account_dividend_total(self._state, account_number))

    @requires_login
    async def get_dividends_by_instrument(
        self, instrument: str, dividend_data: Iterable[Dividend]
    ) -> DividendSummary | None:
        """Compute one stock's dividend figures from the dividends ``get_dividends`` read.

        It sends no request. ``DividendSummary`` says how each figure is computed.

        Args:
            instrument: The stock's instrument URL, the one a ``Dividend.instrument`` holds,
                not its symbol.
            dividend_data: What ``get_dividends()`` returns.

        Returns:
            The stock's figures; ``None`` when no dividend in ``dividend_data`` is the
            stock's.

        Raises:
            TypeError: ``instrument`` isn't a ``str``, or ``dividend_data`` isn't an iterable
                of ``Dividend`` models.
            ValueError: ``instrument`` isn't an https URL on Robinhood's hosts with the path
                ``/instruments/<id>/`` and no query, fragment, user name or password.
            UnreadableFieldError: A paid or reinvested dividend of the stock has no amount.
            LoginRequiredError: The client isn't logged in.
        """
        return await self._run(instrument_summary(instrument, dividend_data))
