"""The user profile summary of one account: its equity, cash and dividend total."""

from decimal import Decimal
from typing import cast

from greenrobin_stocks._accounts._records.dividends import (
    dividends_of_account,
    read_dividends,
    total_dividends,
)
from greenrobin_stocks._accounts._records.figures import written
from greenrobin_stocks._accounts._selection import read_portfolio, resolve_account
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._models.base import Model, build, number_field


class AccountSummary(Model):
    """The summary of one account: its equity, cash and dividend total, all that account's.

    It is computed from the account, its portfolio and its dividends. Its ``.raw`` holds
    ``equity``, ``extended_hours_equity`` and ``cash`` as Robinhood wrote them, and
    ``dividend_total`` as a written decimal string. Every field may be ``None`` when its
    source is absent or null.

    Attributes:
        equity: The account's equity, from its portfolio.
        extended_hours_equity: The account's equity in extended hours, from its portfolio.
        cash: The account's ``portfolio_cash``, unrounded.
        dividend_total: The exact sum of the account's paid and reinvested dividends.
    """

    equity: Decimal | None = number_field()
    extended_hours_equity: Decimal | None = number_field()
    cash: Decimal | None = number_field()
    dividend_total: Decimal | None = number_field()


def account_summary(state: ClientState, account_number: str | None) -> Routine[AccountSummary]:
    """Summarize one account, resolved once: the one given, or the marked default.

    The account is resolved first, then its portfolio and the dividends are read, so every
    figure is that one account's.

    Args:
        state: The client's state.
        account_number: The account's number, or ``None`` for the default; checked before
            anything is sent.

    Returns:
        The account's summary.

    Raises:
        TypeError: ``account_number`` isn't a ``str``; nothing is sent.
        ValueError: ``account_number`` isn't ASCII letters and digits; nothing is sent.
        DefaultAccountError: Without a number, none or several accounts are marked.
        UnreadableFieldError: A value can't be read, or a dividend can't be attributed to
            an account.
    """
    account = yield from resolve_account(state, account_number)
    # resolve_account guarantees the number is present.
    number = cast("str", account.account_number)
    portfolio = yield from read_portfolio(state, number)
    dividends = yield from read_dividends(state)
    total = total_dividends(dividends_of_account(dividends, number))
    return build(
        AccountSummary,
        {
            "equity": portfolio.raw.get("equity"),
            "extended_hours_equity": portfolio.raw.get("extended_hours_equity"),
            "cash": account.raw.get("portfolio_cash"),
            "dividend_total": written(total),
        },
    )
