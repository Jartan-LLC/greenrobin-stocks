"""The user profile summary of one account: its equity, cash and dividend total.

It also holds the method of both clients that reads the summary.
"""

from decimal import Decimal

from greenrobin_stocks._accounts._records.dividends import read_dividends_of, total_dividends
from greenrobin_stocks._accounts._records.figures import build_from_figures
from greenrobin_stocks._accounts._selection import (
    AccountsAsked,
    read_chosen_account,
    read_portfolio,
)
from greenrobin_stocks._core import AsyncCore, ClientState, Routine, SyncCore, requires_login
from greenrobin_stocks._models.base import Model, guaranteed, number_field


class AccountSummary(Model):
    """The summary of one account: its equity, cash and dividend total, all that account's.

    It is computed from the account, its portfolio and its dividends. Its ``.raw`` holds each figure
    as a written decimal string. ``dividend_total`` is always set, ``0`` when no dividend counts.
    Every other field, and its ``.raw`` entry, may be ``None`` when its source is absent or null.

    Attributes:
        equity: The account's equity, from its portfolio.
        extended_hours_equity: The account's equity in extended hours, from its portfolio.
        cash: The account's ``portfolio_cash``, unrounded.
        dividend_total: The exact sum of the account's paid and reinvested dividends.
    """

    equity: Decimal | None = number_field()
    extended_hours_equity: Decimal | None = number_field()
    cash: Decimal | None = number_field()
    dividend_total: Decimal = guaranteed(number_field())


def account_summary(state: ClientState, account_number: str | None) -> Routine[AccountSummary]:
    """Summarize one account, resolved once: the one given, or the default account.

    The account is resolved first, then its portfolio and its dividends are read, so every
    figure is that one account's. A dividend is matched to the account as ``get_dividends``
    matches one, against the listing read for the account.

    Args:
        state: The client's state.
        account_number: The account's number, or ``None`` for the default; checked before
            anything is sent.

    Returns:
        The account's summary.

    Raises:
        TypeError: ``account_number`` isn't a ``str``; nothing is sent.
        ValueError: ``account_number`` isn't ASCII letters and digits, with nothing sent; or
            it isn't one of the listed accounts, or matches two of them only when letter
            case is ignored.
        DefaultAccountError: Without a number, Robinhood lists no account, or lists several and
            marks none or several as the default.
        UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
            hosts, or the portfolio or a dividend is of another account, or names none.
        UnreadableFieldError: A value can't be read, ``choose_account``'s cases included, a
            dividend isn't a JSON object or its ``account`` isn't text, or a paid or reinvested
            dividend has no amount; or, without a number, the default account has no number or
            one that isn't ASCII letters and digits.
    """
    chosen = yield from read_chosen_account(state, account_number)
    number = chosen.number
    portfolio = yield from read_portfolio(state, number, listed=chosen.listed)
    asked = AccountsAsked(asked=(number,), listed=chosen.listed)
    dividends = yield from read_dividends_of(state, asked)
    values = {
        "equity": portfolio.equity,
        "extended_hours_equity": portfolio.extended_hours_equity,
        "cash": chosen.account.portfolio_cash,
        "dividend_total": total_dividends(dividends),
    }
    return build_from_figures(AccountSummary, values)


class SyncMethods(SyncCore):
    """The account-summary method on ``Client``."""

    @requires_login
    def build_user_profile(self, *, account_number: str | None = None) -> AccountSummary:
        """Summarize one account: its equity, cash and dividend total.

        Args:
            account_number: The account's number, or ``None`` for the default account.

        Returns:
            The account's summary; ``AccountSummary`` says where each figure comes from.

        Raises:
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            TypeError: ``account_number`` isn't a ``str``.
            ValueError: ``account_number`` isn't ASCII letters and digits only, isn't one of
                the listed accounts, or matches two of them only when letter case is ignored.
            UnreadableFieldError: A value can't be read, a dividend isn't a JSON object or its
                ``account`` isn't text, or a paid or reinvested dividend has no amount; or a
                listed entry isn't a JSON object, or, without ``account_number``, has an
                ``is_default`` other than ``true``, ``false``, ``null`` or ``""``, or, given
                ``account_number``, has an ``account_number`` that isn't a string; or, without
                ``account_number``, the default account has no number or one that isn't ASCII
                letters and digits; or the account's entry holds a value its model can't read.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts, or the portfolio or a dividend is of another account, or names none.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
        """
        return self._run(account_summary(self._state, account_number))


class AsyncMethods(AsyncCore):
    """The account-summary method on ``AsyncClient``, as coroutines."""

    @requires_login
    async def build_user_profile(self, *, account_number: str | None = None) -> AccountSummary:
        """Summarize one account: its equity, cash and dividend total.

        Args:
            account_number: The account's number, or ``None`` for the default account.

        Returns:
            The account's summary; ``AccountSummary`` says where each figure comes from.

        Raises:
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            TypeError: ``account_number`` isn't a ``str``.
            ValueError: ``account_number`` isn't ASCII letters and digits only, isn't one of
                the listed accounts, or matches two of them only when letter case is ignored.
            UnreadableFieldError: A value can't be read, a dividend isn't a JSON object or its
                ``account`` isn't text, or a paid or reinvested dividend has no amount; or a
                listed entry isn't a JSON object, or, without ``account_number``, has an
                ``is_default`` other than ``true``, ``false``, ``null`` or ``""``, or, given
                ``account_number``, has an ``account_number`` that isn't a string; or, without
                ``account_number``, the default account has no number or one that isn't ASCII
                letters and digits; or the account's entry holds a value its model can't read.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts, or the portfolio or a dividend is of another account, or names none.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
        """
        return await self._run(account_summary(self._state, account_number))
