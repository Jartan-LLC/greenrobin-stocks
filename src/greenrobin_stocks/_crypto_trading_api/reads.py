"""Crypto data through the official Crypto Trading API: the account, pairs, holdings and prices.

Every read sends only signed GETs to the v1 endpoints, through LI-002's
``signed_request`` and ``signed_pages``; none falls back to the app's private crypto
endpoints or the session's request path. A paginated read follows every ``next`` link and
returns every page's results, or raises. Several symbols go in the path's query, the
``symbol`` key repeated once per symbol, and come back matched by their ``symbol`` field,
in the order asked, an unknown one marked ``UnknownSymbol`` in its place.

LI-003, for the official API's order scope, is ``trading_pairs_for_symbols`` and
``read_account``, in no ``__all__``.
"""

from collections.abc import Iterable, Sequence
from decimal import Decimal
from typing import TypeVar
from urllib.parse import urlencode

from greenrobin_stocks._core import AsyncCore, ClientState, Routine, SyncCore
from greenrobin_stocks._crypto_trading_api.read_models import (
    CryptoApiAccount,
    CryptoApiBidAsk,
    CryptoApiEstimatedPrice,
    CryptoApiHolding,
    CryptoApiTradingPair,
)
from greenrobin_stocks._crypto_trading_api.signed import signed_pages, signed_request
from greenrobin_stocks._market_data import (
    IncompleteResponseError,
    Symbols,
    UnknownSymbol,
    normalize_symbol,
    normalize_symbols,
)
from greenrobin_stocks._models.base import Model, build
from greenrobin_stocks._models.numeric_input import check_number, plain_decimal
from greenrobin_stocks._request import JSONValue

_M = TypeVar("_M", bound=Model)

ACCOUNT_PATH = "/api/v1/crypto/trading/accounts/"
TRADING_PAIRS_PATH = "/api/v1/crypto/trading/trading_pairs/"
HOLDINGS_PATH = "/api/v1/crypto/trading/holdings/"
BEST_BID_ASK_PATH = "/api/v1/crypto/marketdata/best_bid_ask/"
ESTIMATED_PRICE_PATH = "/api/v1/crypto/marketdata/estimated_price/"

# The single sides of the book an estimated price is asked for; v1's "both" isn't one.
ESTIMATE_SIDES = ("bid", "ask")


def _symbols_query(symbols: Iterable[str]) -> str:
    return urlencode([("symbol", symbol) for symbol in symbols])


def _results(answer: JSONValue | None, *, subject: str | None = None) -> list[JSONValue]:
    results = answer.get("results") if isinstance(answer, dict) else None
    if not isinstance(results, list):
        raise IncompleteResponseError("results", subject=subject)
    return results


def _by_symbol(
    symbols: Sequence[str], items: Iterable[JSONValue], model: type[_M]
) -> list[_M | UnknownSymbol]:
    """Match each result to the symbol its ``symbol`` field names, never by position.

    Raises:
        IncompleteResponseError: A result names no symbol, a symbol not asked, or a symbol
            another result already answered.
    """
    asked = set(symbols)
    found: dict[str, _M] = {}
    for item in items:
        symbol = item.get("symbol") if isinstance(item, dict) else None
        if not isinstance(symbol, str) or not symbol:
            raise IncompleteResponseError("symbol")
        if symbol not in asked:
            # The unasked symbol is a value from the answer, so the error names none.
            raise IncompleteResponseError("symbol")
        if symbol in found:
            raise IncompleteResponseError("symbol", subject=symbol)
        found[symbol] = build(model, item)
    return [found[symbol] if symbol in found else UnknownSymbol(symbol) for symbol in symbols]


def trading_pairs_for_symbols(
    state: ClientState, symbols: Sequence[str]
) -> Routine[list[CryptoApiTradingPair | UnknownSymbol]]:
    """Read the v1 trading pairs of symbols already normalized, matched in their order.

    Args:
        state: The client's state.
        symbols: The distinct symbols, trimmed and upper-cased; they are sent as given.

    Returns:
        One entry per symbol, in order: its pair, or ``UnknownSymbol`` when the answer
        leaves it out. ``[]``, with nothing sent, for no symbols.

    Raises:
        IncompleteResponseError: A result names no symbol, one not asked, or one twice.
        UnreadableFieldError: A pair holds a value its model can't read.
        CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
        CryptoApiKeysRefusedError: Robinhood answered a page 401.
        RequestRefusedError: Robinhood refused a page with another status.
        UnexpectedResponseError: A page isn't an object with a ``results`` list, or its
            ``next`` link leaves the official host.
        RequestTimeoutError: A page got no answer in time.
        ConnectionFailedError: A page couldn't reach Robinhood.
    """
    if not symbols:
        return []
    items = yield from signed_pages(state, f"{TRADING_PAIRS_PATH}?{_symbols_query(symbols)}")
    return _by_symbol(symbols, items, CryptoApiTradingPair)


def read_account(state: ClientState) -> Routine[CryptoApiAccount]:
    """Read the v1 crypto trading account the client's keys belong to.

    Args:
        state: The client's state.

    Returns:
        The account.

    Raises:
        UnreadableFieldError: The answer isn't an object, or holds a value the model
            can't read.
        CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
        CryptoApiKeysRefusedError: Robinhood answered 401.
        RequestRefusedError: Robinhood refused the request with another status.
        UnexpectedResponseError: The answer isn't JSON.
        RequestTimeoutError: No answer came in time.
        ConnectionFailedError: The request couldn't reach Robinhood.
    """
    answer = yield from signed_request(state, "GET", ACCOUNT_PATH)
    return build(CryptoApiAccount, answer)


def _trading_pairs(state: ClientState) -> Routine[list[CryptoApiTradingPair]]:
    items = yield from signed_pages(state, TRADING_PAIRS_PATH)
    return [build(CryptoApiTradingPair, item) for item in items]


def _trading_pairs_by_symbols(
    state: ClientState, input_symbols: object
) -> Routine[list[CryptoApiTradingPair | UnknownSymbol]]:
    symbols = normalize_symbols(input_symbols)
    return (yield from trading_pairs_for_symbols(state, symbols))


def _holdings(state: ClientState) -> Routine[list[CryptoApiHolding]]:
    items = yield from signed_pages(state, HOLDINGS_PATH)
    return [build(CryptoApiHolding, item) for item in items]


def _best_bid_ask(
    state: ClientState, input_symbols: object
) -> Routine[list[CryptoApiBidAsk | UnknownSymbol]]:
    symbols = normalize_symbols(input_symbols)
    if not symbols:
        return []
    answer = yield from signed_request(
        state, "GET", f"{BEST_BID_ASK_PATH}?{_symbols_query(symbols)}"
    )
    return _by_symbol(symbols, _results(answer), CryptoApiBidAsk)


def _checked_quantity(quantity: object) -> Decimal:
    checked = check_number(quantity, "quantity")
    if checked <= 0:
        msg = f"quantity must be greater than zero, not {plain_decimal(checked)}"
        raise ValueError(msg)
    return checked


def _check_side(side: object) -> str:
    if not isinstance(side, str):
        msg = f"side must be a str, one of 'bid' or 'ask', not {type(side).__name__}"
        raise TypeError(msg)
    if side not in ESTIMATE_SIDES:
        msg = f"side must be 'bid' or 'ask', not {side!r}"
        raise ValueError(msg)
    return side


def _same_quantity(estimate: CryptoApiEstimatedPrice, quantity: Decimal) -> bool:
    # A JSON number arrives as a float, so a longer quantity matches at the float's precision.
    answered = estimate.raw.get("quantity")
    return estimate.quantity == quantity or (
        isinstance(answered, float) and answered == float(quantity)
    )


def _estimated_price(
    state: ClientState, symbol: object, quantity: object, side: object
) -> Routine[CryptoApiEstimatedPrice]:
    checked_symbol = normalize_symbol(symbol)
    checked_quantity = _checked_quantity(quantity)
    checked_side = _check_side(side)
    query = urlencode(
        [
            ("symbol", checked_symbol),
            ("side", checked_side),
            ("quantity", plain_decimal(checked_quantity)),
        ]
    )
    answer = yield from signed_request(state, "GET", f"{ESTIMATED_PRICE_PATH}?{query}")
    results = _results(answer, subject=checked_symbol)
    if len(results) != 1:
        raise IncompleteResponseError("results", subject=checked_symbol)
    estimate = build(CryptoApiEstimatedPrice, results[0])
    if (
        estimate.symbol != checked_symbol
        or estimate.side != checked_side
        or not _same_quantity(estimate, checked_quantity)
    ):
        raise IncompleteResponseError("results", subject=checked_symbol)
    return estimate


class SyncMethods(SyncCore):
    """The official Crypto Trading API reads on ``Client``."""

    def get_crypto_api_account(self) -> CryptoApiAccount:
        """Read the crypto trading account your API keys belong to, through the official API.

        The request is signed with the keys the client holds; no app login is needed. A
        user without a crypto account gets Robinhood's refusal, raised.

        Returns:
            The account, with its buying power as an exact ``Decimal``.

        Raises:
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401).
            RequestRefusedError: Robinhood refused the request with another status.
            UnreadableFieldError: The answer holds a value the model can't read.
            UnexpectedResponseError: The answer isn't JSON.
            RequestTimeoutError: No answer came in time.
            ConnectionFailedError: The request couldn't reach Robinhood.
        """
        return self._run(read_account(self._state))

    def get_crypto_api_trading_pairs(self) -> list[CryptoApiTradingPair]:
        """Read every trading pair the official API trades, with its increments and limits.

        Every page is read; the call returns every pair, in Robinhood's order, or raises.

        Returns:
            The pairs; ``[]`` when there are none.

        Raises:
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401).
            RequestRefusedError: Robinhood refused a page with another status.
            UnexpectedResponseError: A page isn't an object with a ``results`` list, or a
                ``next`` link leaves the official host.
            UnreadableFieldError: A pair holds a value its model can't read.
            RequestTimeoutError: A page got no answer in time.
            ConnectionFailedError: A page couldn't reach Robinhood.
        """
        return self._run(_trading_pairs(self._state))

    def get_crypto_api_trading_pairs_by_symbols(
        self, input_symbols: Symbols
    ) -> list[CryptoApiTradingPair | UnknownSymbol]:
        """Read the trading pairs of the symbols you name, such as ``"BTC-USD"``.

        Each symbol is trimmed, upper-cased and sent once; a single ``str`` is one symbol.

        Args:
            input_symbols: One pair symbol, or an iterable of them.

        Returns:
            One entry per distinct symbol, in the order first asked: its pair, or
            ``UnknownSymbol`` when Robinhood's answer leaves it out. ``[]``, with nothing
            sent, for an empty iterable.

        Raises:
            TypeError: ``input_symbols`` or one of its items isn't a ``str``; nothing is sent.
            ValueError: A symbol is empty after trimming; nothing is sent.
            IncompleteResponseError: A result names no symbol, one not asked, or one twice.
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401).
            RequestRefusedError: Robinhood refused a page with another status.
            UnexpectedResponseError: A page isn't an object with a ``results`` list, or a
                ``next`` link leaves the official host.
            UnreadableFieldError: A pair holds a value its model can't read.
            RequestTimeoutError: A page got no answer in time.
            ConnectionFailedError: A page couldn't reach Robinhood.
        """
        return self._run(_trading_pairs_by_symbols(self._state, input_symbols))

    def get_crypto_api_holdings(self) -> list[CryptoApiHolding]:
        """Read every crypto asset the account holds, through the official API.

        Every page is read; the call returns every holding, or raises.

        Returns:
            The holdings, quantities as exact ``Decimal``; ``[]`` when there are none.

        Raises:
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401).
            RequestRefusedError: Robinhood refused a page with another status.
            UnexpectedResponseError: A page isn't an object with a ``results`` list, or a
                ``next`` link leaves the official host.
            UnreadableFieldError: A holding holds a value its model can't read.
            RequestTimeoutError: A page got no answer in time.
            ConnectionFailedError: A page couldn't reach Robinhood.
        """
        return self._run(_holdings(self._state))

    def get_crypto_api_best_bid_ask(
        self, input_symbols: Symbols
    ) -> list[CryptoApiBidAsk | UnknownSymbol]:
        """Read the best bid and ask, with Robinhood's spreads, of the pairs you name.

        Each symbol is trimmed, upper-cased and sent once; a single ``str`` is one symbol.

        Args:
            input_symbols: One pair symbol, such as ``"BTC-USD"``, or an iterable of them.

        Returns:
            One entry per distinct symbol, in the order first asked: its prices, or
            ``UnknownSymbol`` when Robinhood's answer leaves it out. ``[]``, with nothing
            sent, for an empty iterable.

        Raises:
            TypeError: ``input_symbols`` or one of its items isn't a ``str``; nothing is sent.
            ValueError: A symbol is empty after trimming; nothing is sent.
            IncompleteResponseError: The answer has no ``results`` list, or a result names
                no symbol, one not asked, or one twice.
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401).
            RequestRefusedError: Robinhood refused the request with another status.
            UnexpectedResponseError: The answer isn't JSON.
            UnreadableFieldError: A result holds a value its model can't read.
            RequestTimeoutError: No answer came in time.
            ConnectionFailedError: The request couldn't reach Robinhood.
        """
        return self._run(_best_bid_ask(self._state, input_symbols))

    def get_crypto_api_estimated_price(
        self, symbol: str, quantity: Decimal | str | int, side: str
    ) -> CryptoApiEstimatedPrice:
        """Read the estimated price of a quantity of one pair on one side of the book.

        The quantity is sent exactly as given, never rounded: ``Decimal("0.00012300")`` is
        sent as ``0.00012300``. Every argument is checked before anything is sent.

        Args:
            symbol: The pair's symbol, such as ``"BTC-USD"``; trimmed and upper-cased.
            quantity: The quantity, greater than zero, as a ``Decimal``, a ``str`` or an
                ``int``.
            side: ``"bid"`` for the price you would sell at, or ``"ask"`` for the price you
                would buy at.

        Returns:
            The estimate for the symbol, side and quantity sent.

        Raises:
            TypeError: ``symbol`` or ``side`` isn't a ``str``, or ``quantity`` is a
                ``bool``, a ``float`` or another type; nothing is sent.
            ValueError: ``symbol`` is empty after trimming, ``quantity`` isn't a finite
                decimal number greater than zero, or ``side`` is neither ``"bid"`` nor
                ``"ask"``; nothing is sent.
            IncompleteResponseError: The answer doesn't hold exactly one estimate for the
                symbol, side and quantity sent, a symbol Robinhood leaves out included.
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401).
            RequestRefusedError: Robinhood refused the request with another status, an
                unknown symbol it refuses included.
            UnexpectedResponseError: The answer isn't JSON.
            UnreadableFieldError: The estimate holds a value its model can't read.
            RequestTimeoutError: No answer came in time.
            ConnectionFailedError: The request couldn't reach Robinhood.
        """
        return self._run(_estimated_price(self._state, symbol, quantity, side))


class AsyncMethods(AsyncCore):
    """The official Crypto Trading API reads on ``AsyncClient``, as coroutines."""

    async def get_crypto_api_account(self) -> CryptoApiAccount:
        """Read the crypto trading account your API keys belong to, as ``Client``'s does.

        Returns:
            The account.

        Raises:
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401).
            RequestRefusedError: Robinhood refused the request with another status.
            UnreadableFieldError: The answer holds a value the model can't read.
        """
        return await self._run(read_account(self._state))

    async def get_crypto_api_trading_pairs(self) -> list[CryptoApiTradingPair]:
        """Read every trading pair the official API trades, as ``Client``'s does.

        Returns:
            The pairs; ``[]`` when there are none.

        Raises:
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401).
            RequestRefusedError: Robinhood refused a page with another status.
            UnexpectedResponseError: A page isn't an object with a ``results`` list, or a
                ``next`` link leaves the official host.
        """
        return await self._run(_trading_pairs(self._state))

    async def get_crypto_api_trading_pairs_by_symbols(
        self, input_symbols: Symbols
    ) -> list[CryptoApiTradingPair | UnknownSymbol]:
        """Read the trading pairs of the symbols you name, as ``Client``'s does.

        Args:
            input_symbols: One pair symbol, or an iterable of them.

        Returns:
            One entry per distinct symbol, in the order first asked: its pair, or
            ``UnknownSymbol``.

        Raises:
            TypeError: ``input_symbols`` or one of its items isn't a ``str``; nothing is sent.
            ValueError: A symbol is empty after trimming; nothing is sent.
            IncompleteResponseError: A result names no symbol, one not asked, or one twice.
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401).
        """
        return await self._run(_trading_pairs_by_symbols(self._state, input_symbols))

    async def get_crypto_api_holdings(self) -> list[CryptoApiHolding]:
        """Read every crypto asset the account holds, as ``Client``'s does.

        Returns:
            The holdings; ``[]`` when there are none.

        Raises:
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401).
            RequestRefusedError: Robinhood refused a page with another status.
            UnexpectedResponseError: A page isn't an object with a ``results`` list, or a
                ``next`` link leaves the official host.
        """
        return await self._run(_holdings(self._state))

    async def get_crypto_api_best_bid_ask(
        self, input_symbols: Symbols
    ) -> list[CryptoApiBidAsk | UnknownSymbol]:
        """Read the best bid and ask of the pairs you name, as ``Client``'s does.

        Args:
            input_symbols: One pair symbol, or an iterable of them.

        Returns:
            One entry per distinct symbol, in the order first asked: its prices, or
            ``UnknownSymbol``.

        Raises:
            TypeError: ``input_symbols`` or one of its items isn't a ``str``; nothing is sent.
            ValueError: A symbol is empty after trimming; nothing is sent.
            IncompleteResponseError: The answer doesn't fit the symbols sent.
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401).
        """
        return await self._run(_best_bid_ask(self._state, input_symbols))

    async def get_crypto_api_estimated_price(
        self, symbol: str, quantity: Decimal | str | int, side: str
    ) -> CryptoApiEstimatedPrice:
        """Read the estimated price of a quantity on one side, as ``Client``'s does.

        The quantity is sent exactly as given, never rounded.

        Args:
            symbol: The pair's symbol, such as ``"BTC-USD"``.
            quantity: The quantity, greater than zero, as a ``Decimal``, a ``str`` or an
                ``int``.
            side: ``"bid"`` or ``"ask"``.

        Returns:
            The estimate for the symbol, side and quantity sent.

        Raises:
            TypeError: An argument has a type it can't take; nothing is sent.
            ValueError: An argument has a value it can't take; nothing is sent.
            IncompleteResponseError: The answer doesn't hold exactly one estimate for the
                symbol, side and quantity sent.
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401).
        """
        return await self._run(_estimated_price(self._state, symbol, quantity, side))
