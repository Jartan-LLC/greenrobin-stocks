"""Margin calls as response models, and the routine that reads every page of them.

It also holds the method of both clients that reads the margin calls.
"""

from greenrobin_stocks._accounts._records.urls import MARGIN_CALLS
from greenrobin_stocks._core import AsyncCore, ClientState, Routine, SyncCore, requires_login
from greenrobin_stocks._market_data import instrument_id_for_symbol, normalize_symbol
from greenrobin_stocks._models.base import Model, build
from greenrobin_stocks._request import paginate


class MarginCall(Model):
    """One margin call, as Robinhood's margin-call list gives it.

    It declares no field; read its data from ``.raw``.
    """


def read_margin_calls(state: ClientState, symbol: str | None) -> Routine[list[MarginCall]]:
    """Read every margin call Robinhood answers, or those of one stock, every page.

    Args:
        state: The client's state.
        symbol: The stock's symbol, trimmed and upper-cased and looked up once before the
            margin calls are read; ``None`` for every stock.

    Returns:
        Every page's margin calls, in order.

    Raises:
        TypeError: ``symbol`` isn't a ``str``; nothing is sent.
        ValueError: ``symbol`` is empty after trimming or holds a comma; nothing is sent.
        UnknownSymbolError: Robinhood doesn't know the symbol; no margin-call request is
            sent.
        IncompleteResponseError: The symbol's instrument has no id; no margin-call request
            is sent.
        UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
            hosts; or the instrument lookup's answer has no ``results`` list, more than one
            instrument, or a result that isn't an object.
        UnreadableFieldError: A margin call isn't an object.
    """
    params = None
    if symbol is not None:
        instrument_id = yield from instrument_id_for_symbol(state, normalize_symbol(symbol))
        params = {"equity_instrument_id": instrument_id}
    entries = yield from paginate(state, MARGIN_CALLS, params=params)
    return [build(MarginCall, entry) for entry in entries]


class SyncMethods(SyncCore):
    """The margin-call method on ``Client``."""

    @requires_login
    def get_margin_calls(self, *, symbol: str | None = None) -> list[MarginCall]:
        """Read every margin call, or one stock's, reading every page.

        Args:
            symbol: The stock's symbol, or ``None`` for every stock; trimmed and
                upper-cased.

        Returns:
            Every margin call, in Robinhood's order; ``[]`` when there is none.

        Raises:
            UnknownSymbolError: Robinhood doesn't know ``symbol``.
            IncompleteResponseError: The symbol's instrument has no id.
            TypeError: ``symbol`` isn't a ``str``.
            ValueError: ``symbol`` is empty after trimming or holds a comma.
            UnreadableFieldError: A margin call isn't an object.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; or the instrument lookup's answer has no ``results`` list,
                more than one instrument, or a result that isn't an object.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
        """
        return self._run(read_margin_calls(self._state, symbol))


class AsyncMethods(AsyncCore):
    """The margin-call method on ``AsyncClient``, as coroutines."""

    @requires_login
    async def get_margin_calls(self, *, symbol: str | None = None) -> list[MarginCall]:
        """Read every margin call, or one stock's, reading every page.

        Args:
            symbol: The stock's symbol, or ``None`` for every stock; trimmed and
                upper-cased.

        Returns:
            Every margin call, in Robinhood's order; ``[]`` when there is none.

        Raises:
            UnknownSymbolError: Robinhood doesn't know ``symbol``.
            IncompleteResponseError: The symbol's instrument has no id.
            TypeError: ``symbol`` isn't a ``str``.
            ValueError: ``symbol`` is empty after trimming or holds a comma.
            UnreadableFieldError: A margin call isn't an object.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; or the instrument lookup's answer has no ``results`` list,
                more than one instrument, or a result that isn't an object.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
        """
        return await self._run(read_margin_calls(self._state, symbol))
