"""The portfolio-history methods of ``Client`` and ``AsyncClient``, a thin pair over one routine."""

from greenrobin_stocks._accounts._history.arguments import SPANS, Span
from greenrobin_stocks._accounts._history.models import PortfolioHistoricalSeries
from greenrobin_stocks._accounts._history.routine import portfolio_history
from greenrobin_stocks._core import AsyncCore, SyncCore, requires_login


class SyncMethods(SyncCore):
    """The portfolio history on ``Client``."""

    @requires_login
    def get_historical_portfolio(
        self, *, span: Span = "week", account_number: str | None = None
    ) -> PortfolioHistoricalSeries:
        """Read an account's portfolio history: its equity over a span, point by point.

        The history is Robinhood's portfolio performance chart for the account. In the reads
        so far, its ``day`` and ``week`` histories included hours outside the regular session,
        overnight included. To keep regular hours, keep the points from 09:30 to 16:00 New
        York time. On a half day the market closes at 13:00;
        ``get_market_hours(market, date).closes_at`` gives each day's close.

        Args:
            span: How far back the history goes: {spans}. Defaults to ``week``.
            account_number: The number of one of the login's accounts, or ``None`` for the
                default account.

        Returns:
            The history, its points in ``points``.

        Raises:
            ValueError: ``span`` is outside its list, or ``account_number`` isn't ASCII
                letters and digits only, isn't one of the login's accounts, or matches two of
                them only when letter case is ignored.
            TypeError: ``account_number`` isn't a ``str``.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page of the account listing isn't a page of results,
                or links off Robinhood's hosts; or the chart's answer has no ``lines`` list of
                objects holding one ``returns`` line whose segments each hold a ``points``
                list, or its span list doesn't hold ``span``.
            UnreadableFieldError: The history holds a value its model can't read, or a
                listing entry isn't an object. With ``account_number``, an entry's
                ``account_number`` isn't a string; without it, an entry's ``is_default``
                can't be read, or the default account has no number or one that isn't ASCII
                letters and digits.
            LoginRequiredError: The client isn't logged in.
        """
        return self._run(portfolio_history(self._state, span=span, account_number=account_number))


class AsyncMethods(AsyncCore):
    """The portfolio history on ``AsyncClient``, as a coroutine."""

    @requires_login
    async def get_historical_portfolio(
        self, *, span: Span = "week", account_number: str | None = None
    ) -> PortfolioHistoricalSeries:
        """Read an account's portfolio history: its equity over a span, point by point.

        The history is Robinhood's portfolio performance chart for the account. In the reads
        so far, its ``day`` and ``week`` histories included hours outside the regular session,
        overnight included. To keep regular hours, keep the points from 09:30 to 16:00 New
        York time. On a half day the market closes at 13:00;
        ``get_market_hours(market, date).closes_at`` gives each day's close.

        Args:
            span: How far back the history goes: {spans}. Defaults to ``week``.
            account_number: The number of one of the login's accounts, or ``None`` for the
                default account.

        Returns:
            The history, its points in ``points``.

        Raises:
            ValueError: ``span`` is outside its list, or ``account_number`` isn't ASCII
                letters and digits only, isn't one of the login's accounts, or matches two of
                them only when letter case is ignored.
            TypeError: ``account_number`` isn't a ``str``.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page of the account listing isn't a page of results,
                or links off Robinhood's hosts; or the chart's answer has no ``lines`` list of
                objects holding one ``returns`` line whose segments each hold a ``points``
                list, or its span list doesn't hold ``span``.
            UnreadableFieldError: The history holds a value its model can't read, or a
                listing entry isn't an object. With ``account_number``, an entry's
                ``account_number`` isn't a string; without it, an entry's ``is_default``
                can't be read, or the default account has no number or one that isn't ASCII
                letters and digits.
            LoginRequiredError: The client isn't logged in.
        """
        return await self._run(
            portfolio_history(self._state, span=span, account_number=account_number)
        )


def _listed(values: tuple[str, ...]) -> str:
    return ", ".join(f"``{value}``" for value in values)


# The accepted values are listed from the one definition the annotation and the check share.
for _method in (SyncMethods.get_historical_portfolio, AsyncMethods.get_historical_portfolio):
    if _method.__doc__ is not None:
        _method.__doc__ = _method.__doc__.format(spans=_listed(SPANS))
