"""The portfolio-history routine and its URL.

The routine checks its arguments before its first request, resolves the account once and
sends one request. It catches nothing, logs nothing and remembers nothing: a call without
an account number reads the listing again.
"""

from typing import cast

from greenrobin_stocks._accounts._history.arguments import check_history_arguments
from greenrobin_stocks._accounts._history.models import PortfolioHistoricalSeries
from greenrobin_stocks._accounts._selection import resolve_account_number
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._models.base import build
from greenrobin_stocks._request import request

HISTORICALS_URL = "https://api.robinhood.com/portfolios/historicals/"


def portfolio_history(
    state: ClientState,
    *,
    interval: object,
    span: object,
    bounds: object,
    account_number: str | None,
) -> Routine[PortfolioHistoricalSeries]:
    """Read the portfolio history of the account asked for, or of the marked default.

    Args:
        state: The client's state.
        interval: The length of each data point; checked before anything is sent.
        span: How far back the history goes; checked before anything is sent.
        bounds: Which hours the history covers; checked before anything is sent.
        account_number: The account's number, or ``None`` for the default account.

    Returns:
        The history.

    Raises:
        ValueError: An argument outside its list, or a refused ``account_number``.
        TypeError: ``account_number`` isn't a ``str``.
        DefaultAccountError: Without a number, none or several accounts are marked.
        UnreadableFieldError: A value can't be read.
    """
    check_history_arguments(interval, span, bounds)
    number = yield from resolve_account_number(state, account_number)
    # Each value passed the check, so it is one of its list's strings, sent as given.
    params = cast("dict[str, str]", {"interval": interval, "span": span, "bounds": bounds})
    answer = yield from request(state, "GET", f"{HISTORICALS_URL}{number}/", params=params)
    return build(PortfolioHistoricalSeries, answer)
