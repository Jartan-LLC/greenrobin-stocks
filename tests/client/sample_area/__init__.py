"""A sample slot, never shipped: it contributes the way an area's slot package does.

It has the five slot names and contributes one method for both clients, one guarded
method, a model, an exception and an export. ``tests.client.sample_package`` composes it,
with the fifteen shipped slots' checks, into test-side clients and a test-side package.
"""

from greenrobin_stocks._core import (
    AsyncCore,
    ClientState,
    GreenrobinStocksError,
    Routine,
    SyncCore,
    requires_login,
    send,
)

__all__ = ["SampleKind", "SampleNotFoundError", "SampleQuote"]

CLIENT_DOC = "The sample slot's section."

URL = "https://api.robinhood.com/sample/"


class SampleQuote:
    """A sample model: one symbol's quote."""

    def __init__(self, *, symbol: str, price: str) -> None:
        """Hold a quote's fields.

        Args:
            symbol: The quote's ticker symbol.
            price: The quote's price, as sent.
        """
        self.symbol = symbol
        self.price = price


class SampleNotFoundError(GreenrobinStocksError):
    """A sample exception: no sample quote exists for the symbol."""


class SampleKind:
    """A sample export that is neither a model nor an exception."""


def _get(state: ClientState, path: str) -> Routine[SampleQuote]:
    request = state.http.build_request("GET", f"{URL}{path}", headers=state.headers())
    response = yield from send(request)
    if response.status_code == 404:
        raise SampleNotFoundError(path)
    data = response.json()
    return SampleQuote(symbol=data["symbol"], price=data["price"])


class SyncMethods(SyncCore):
    """The sample slot's methods on ``Client``."""

    def get_sample_quote(self, symbol: str) -> SampleQuote:
        """Get the sample quote for a symbol.

        Args:
            symbol: The stock's ticker symbol.

        Returns:
            The symbol's sample quote.

        Raises:
            SampleNotFoundError: No quote exists for ``symbol``.
        """
        return self._run(_get(self._state, f"quotes/{symbol}/"))

    @requires_login
    def get_sample_account(self) -> SampleQuote:
        """Get the sample account's quote; needs a logged-in client."""
        return self._run(_get(self._state, "account/"))


class AsyncMethods(AsyncCore):
    """The sample slot's methods on ``AsyncClient``, as coroutines."""

    async def get_sample_quote(self, symbol: str) -> SampleQuote:
        """Get the sample quote for a symbol.

        Args:
            symbol: The stock's ticker symbol.

        Returns:
            The symbol's sample quote.

        Raises:
            SampleNotFoundError: No quote exists for ``symbol``.
        """
        return await self._run(_get(self._state, f"quotes/{symbol}/"))

    @requires_login
    async def get_sample_account(self) -> SampleQuote:
        """Get the sample account's quote; needs a logged-in client."""
        return await self._run(_get(self._state, "account/"))


def construct(state: ClientState) -> None:
    """The sample slot's construction hook; no constructor calls it (PD-5)."""
