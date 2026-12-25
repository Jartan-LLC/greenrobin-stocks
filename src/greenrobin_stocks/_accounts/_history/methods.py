"""The portfolio-history methods of ``Client`` and ``AsyncClient``, a thin pair over one routine."""

from greenrobin_stocks._accounts._history.arguments import Span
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
            span: How far back the history goes: ``day``, ``week``, ``month``, ``3month``,
                ``ytd``, ``year`` or ``all``.
            account_number: The account's number; ``None`` reads the default account.

        Returns:
            The history, its points in ``points``.

        Raises:
            ValueError: ``span`` isn't one of its values, or ``account_number`` isn't ASCII
                letters and digits only, or isn't one of the listed accounts.
            TypeError: ``span`` or ``account_number`` isn't a ``str``.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page of the account listing isn't a page of results, or links
                off Robinhood's hosts; or the chart's answer has no ``lines`` list of objects
                holding one ``returns`` line whose segments each hold a ``points`` list, names
                another account than the one read or none, or its span list doesn't hold ``span``.
            UnreadableFieldError: Robinhood answered with a value a field can't read, in the account
                listing or the history.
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
            span: How far back the history goes: ``day``, ``week``, ``month``, ``3month``,
                ``ytd``, ``year`` or ``all``.
            account_number: The account's number; ``None`` reads the default account.

        Returns:
            The history, its points in ``points``.

        Raises:
            ValueError: ``span`` isn't one of its values, or ``account_number`` isn't ASCII
                letters and digits only, or isn't one of the listed accounts.
            TypeError: ``span`` or ``account_number`` isn't a ``str``.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page of the account listing isn't a page of results, or links
                off Robinhood's hosts; or the chart's answer has no ``lines`` list of objects
                holding one ``returns`` line whose segments each hold a ``points`` list, names
                another account than the one read or none, or its span list doesn't hold ``span``.
            UnreadableFieldError: Robinhood answered with a value a field can't read, in the account
                listing or the history.
            LoginRequiredError: The client isn't logged in.
        """
        return await self._run(
            portfolio_history(self._state, span=span, account_number=account_number)
        )
