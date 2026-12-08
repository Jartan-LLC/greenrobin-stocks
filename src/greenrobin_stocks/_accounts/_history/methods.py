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

        With no ``account_number``, the call returns the history of the account Robinhood
        marks as the default, wherever it is listed, and raises ``DefaultAccountError``
        when none or several are marked. With one, it returns that account's history, with
        no listing read. The listing is read again on every call: nothing is remembered.

        Every argument is checked before anything is sent, the listing included.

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
                ``account_number`` isn't ASCII letters and digits only; nothing is sent.
            TypeError: ``account_number`` isn't a ``str``; nothing is sent.
            DefaultAccountError: Without ``account_number``, none or several accounts are
                marked as the default; no history request is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status (a 404 from a retired endpoint
                included, with Robinhood's status), ``RequestTimeoutError`` or
                ``UnexpectedResponseError`` for a body that can't be read, says how.
            UnreadableFieldError: The history or, without ``account_number``, the default
                account holds a value its model can't read, the default account has no number
                or one that isn't ASCII letters and digits, or a listed entry isn't a JSON
                object or its ``is_default`` is neither ``true``, ``false``, null, ``""`` nor
                absent.
            LoginRequiredError: The client isn't logged in; nothing is sent.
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

        With no ``account_number``, the call returns the history of the account Robinhood
        marks as the default, wherever it is listed, and raises ``DefaultAccountError``
        when none or several are marked. With one, it returns that account's history, with
        no listing read. The listing is read again on every call: nothing is remembered.

        Every argument is checked before anything is sent, the listing included.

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
                ``account_number`` isn't ASCII letters and digits only; nothing is sent.
            TypeError: ``account_number`` isn't a ``str``; nothing is sent.
            DefaultAccountError: Without ``account_number``, none or several accounts are
                marked as the default; no history request is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status (a 404 from a retired endpoint
                included, with Robinhood's status), ``RequestTimeoutError`` or
                ``UnexpectedResponseError`` for a body that can't be read, says how.
            UnreadableFieldError: The history or, without ``account_number``, the default
                account holds a value its model can't read, the default account has no number
                or one that isn't ASCII letters and digits, or a listed entry isn't a JSON
                object or its ``is_default`` is neither ``true``, ``false``, null, ``""`` nor
                absent.
            LoginRequiredError: The client isn't logged in; nothing is sent.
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
