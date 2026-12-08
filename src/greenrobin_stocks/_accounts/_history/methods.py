"""The portfolio-history methods of ``Client`` and ``AsyncClient``, a thin pair over one routine."""

from greenrobin_stocks._accounts._history.arguments import (
    BOUNDS,
    INTERVALS,
    SPANS,
    Bounds,
    Interval,
    Span,
)
from greenrobin_stocks._accounts._history.models import PortfolioHistoricalSeries
from greenrobin_stocks._accounts._history.routine import portfolio_history
from greenrobin_stocks._core import AsyncCore, SyncCore, requires_login


class SyncMethods(SyncCore):
    """The portfolio history on ``Client``."""

    @requires_login
    def get_historical_portfolio(
        self,
        *,
        interval: Interval = "hour",
        span: Span = "week",
        bounds: Bounds = "regular",
        account_number: str | None = None,
    ) -> PortfolioHistoricalSeries:
        """Read an account's portfolio history: its values over a span, interval by interval.

        Args:
            interval: The length of each data point: {intervals}. Defaults to ``hour``.
            span: How far back the history goes: {spans}. Defaults to ``week``.
            bounds: Which hours the history covers: {bounds}. Defaults to ``regular``.
                ``extended`` and ``trading`` need ``span="day"``.
            account_number: The account's number, or ``None`` for the default account.

        Returns:
            The history, its data points in ``equity_historicals``.

        Raises:
            ValueError: ``interval``, ``span`` or ``bounds`` is outside its list,
                ``extended`` or ``trading`` bounds come with another span, or
                ``account_number`` isn't ASCII letters and digits only.
            TypeError: ``account_number`` isn't a ``str``.
            DefaultAccountError: Without ``account_number``, none or several accounts are
                marked as the default.
            RequestFailedError: A request failed.
            UnreadableFieldError: The history holds a value its model can't read or, without
                ``account_number``, the listing or the default account can't be read.
            LoginRequiredError: The client isn't logged in.
        """
        return self._run(
            portfolio_history(
                self._state,
                interval=interval,
                span=span,
                bounds=bounds,
                account_number=account_number,
            )
        )


class AsyncMethods(AsyncCore):
    """The portfolio history on ``AsyncClient``, as a coroutine."""

    @requires_login
    async def get_historical_portfolio(
        self,
        *,
        interval: Interval = "hour",
        span: Span = "week",
        bounds: Bounds = "regular",
        account_number: str | None = None,
    ) -> PortfolioHistoricalSeries:
        """Read an account's portfolio history: its values over a span, interval by interval.

        Args:
            interval: The length of each data point: {intervals}. Defaults to ``hour``.
            span: How far back the history goes: {spans}. Defaults to ``week``.
            bounds: Which hours the history covers: {bounds}. Defaults to ``regular``.
                ``extended`` and ``trading`` need ``span="day"``.
            account_number: The account's number, or ``None`` for the default account.

        Returns:
            The history, its data points in ``equity_historicals``.

        Raises:
            ValueError: ``interval``, ``span`` or ``bounds`` is outside its list,
                ``extended`` or ``trading`` bounds come with another span, or
                ``account_number`` isn't ASCII letters and digits only.
            TypeError: ``account_number`` isn't a ``str``.
            DefaultAccountError: Without ``account_number``, none or several accounts are
                marked as the default.
            RequestFailedError: A request failed.
            UnreadableFieldError: The history holds a value its model can't read or, without
                ``account_number``, the listing or the default account can't be read.
            LoginRequiredError: The client isn't logged in.
        """
        return await self._run(
            portfolio_history(
                self._state,
                interval=interval,
                span=span,
                bounds=bounds,
                account_number=account_number,
            )
        )


def _listed(values: tuple[str, ...]) -> str:
    return ", ".join(f"``{value}``" for value in values)


# The accepted values are listed from the one definition the annotations and the check share.
for _method in (SyncMethods.get_historical_portfolio, AsyncMethods.get_historical_portfolio):
    if _method.__doc__ is not None:
        _method.__doc__ = _method.__doc__.format(
            intervals=_listed(INTERVALS), spans=_listed(SPANS), bounds=_listed(BOUNDS)
        )
