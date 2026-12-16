"""Crypto data through the official Crypto Trading API: the account, pairs, holdings and prices.

Every read sends only signed GETs, through ``signed_request`` and ``signed_pages``; none falls
back to the app's private crypto endpoints or the session's request path.

The reads go to the v1 endpoints, except the holdings read, which goes to v2. v2's holdings take
the account's number, so the holdings read first reads the account the keys belong to, for that
number alone (``read_account_number``).

A paginated read follows every ``next`` link and returns every page's results, or raises. Several
symbols go in requests of at most ``SYMBOLS_PER_REQUEST``, one after another, the ``symbol`` key
repeated once per symbol in each path's query. Each request's results come back matched by their
``symbol`` field against the symbols it sent, and the call returns them in the order asked, one
an answer leaves out marked ``UnknownSymbol`` in its place; a failure of any request raises for
the whole call. Robinhood refuses the whole request for a symbol it doesn't list, and best bid/ask
also for one it doesn't quote, rather than leave it out; the mark is there in case an answer
leaves a symbol out anyway.

A list read raises ``UnexpectedResponseError`` for a page or answer with no ``results`` list, a
``next`` link off the official host or back to a page already read, or results it can't match to
what it asked for. Every other answer or result is built into its model. A model raises
``UnreadableFieldError`` for an answer that isn't an object or holds a value it can't read, and
reads a missing field as ``None``. ``_estimated_price`` also raises ``IncompleteResponseError``
for an estimate with no ``symbol``, ``side`` or ``quantity``. ``read_account_number`` reads the
account answer itself, without a model, and checks its number, as its docstring says.

``read_account_number`` and ``trading_pairs_for_normalized_symbols``, which other modules
import, are in no ``__all__``.
"""

from collections.abc import Iterable, Iterator, Sequence
from decimal import Decimal
from typing import Literal, TypeAlias, TypeVar, cast, get_args
from urllib.parse import urlencode

from greenrobin_stocks._core import AsyncCore, ClientState, Routine, SyncCore
from greenrobin_stocks._crypto_trading_api.checks import positive
from greenrobin_stocks._crypto_trading_api.read_models import (
    CryptoApiAccount,
    CryptoApiBidAsk,
    CryptoApiEstimatedPrice,
    CryptoApiHolding,
    CryptoApiTradingPair,
)
from greenrobin_stocks._crypto_trading_api.routes import OFFICIAL_HOST
from greenrobin_stocks._crypto_trading_api.signed import signed_pages, signed_request
from greenrobin_stocks._inputs.numeric_input import plain_decimal
from greenrobin_stocks._market_data import (
    Symbols,
    UnknownSymbol,
    normalize_symbol,
    normalize_symbols,
)
from greenrobin_stocks._models.base import Model, build
from greenrobin_stocks._orders.choices import check_choice
from greenrobin_stocks._request import IncompleteResponseError, JSONValue, UnexpectedResponseError

_M = TypeVar("_M", bound=Model)

ACCOUNT_PATH = "/api/v1/crypto/trading/accounts/"
TRADING_PAIRS_PATH = "/api/v1/crypto/trading/trading_pairs/"
HOLDINGS_PATH = "/api/v2/crypto/trading/holdings/"
# Robinhood refuses more than 100 symbols in one best bid/ask request (400, "Too many symbols
# requested"), so both symbol reads send at most this many a request.
SYMBOLS_PER_REQUEST = 100
BEST_BID_ASK_PATH = "/api/v1/crypto/marketdata/best_bid_ask/"
ESTIMATED_PRICE_PATH = "/api/v1/crypto/marketdata/estimated_price/"

# The single sides of the book an estimated price is asked for; v1's "both" isn't one.
EstimateSide: TypeAlias = Literal["bid", "ask"]
ESTIMATE_SIDES: tuple[str, ...] = get_args(EstimateSide)


def _symbols_query(symbols: Iterable[str]) -> str:
    return urlencode([("symbol", symbol) for symbol in symbols])


def _chunks(symbols: Sequence[str]) -> Iterator[Sequence[str]]:
    """Yield ``symbols`` in consecutive slices of at most ``SYMBOLS_PER_REQUEST``, in order."""
    for start in range(0, len(symbols), SYMBOLS_PER_REQUEST):
        yield symbols[start : start + SYMBOLS_PER_REQUEST]


def _unexpected(path: str, body: object, detail: str) -> UnexpectedResponseError:
    return UnexpectedResponseError(method="GET", url=OFFICIAL_HOST + path, body=body, detail=detail)


def _results(answer: JSONValue | None, path: str) -> list[JSONValue]:
    """Return the answer's ``results`` list.

    Raises:
        UnexpectedResponseError: The answer isn't an object with a ``results`` list.
    """
    results = answer.get("results") if isinstance(answer, dict) else None
    if not isinstance(results, list):
        raise _unexpected(path, answer, "no results list")
    return results


def _by_symbol(
    symbols: Sequence[str], items: Sequence[JSONValue], model: type[_M], *, path: str, body: object
) -> list[_M | UnknownSymbol]:
    """Match each result to the symbol its ``symbol`` field names, never by position.

    Raises:
        UnexpectedResponseError: A result isn't an object, names no symbol or a symbol not
            asked, or names a symbol another result already answered; the error's
            ``body`` is ``body``.
    """
    asked = set(symbols)
    found: dict[str, _M] = {}
    for item in items:
        if not isinstance(item, dict):
            raise _unexpected(path, body, "a result isn't an object")
        symbol = item.get("symbol")
        # The detail is fixed: a symbol not asked is a value from the answer.
        if not isinstance(symbol, str) or symbol not in asked:
            raise _unexpected(path, body, "a result's symbol matches no symbol sent")
        if symbol in found:
            raise _unexpected(path, body, "two results have the same symbol")
        found[symbol] = build(model, item)
    return [found[symbol] if symbol in found else UnknownSymbol(symbol) for symbol in symbols]


def trading_pairs_for_normalized_symbols(
    state: ClientState, symbols: Sequence[str]
) -> Routine[list[CryptoApiTradingPair | UnknownSymbol]]:
    """Read the v1 trading pairs of symbols already normalized, matched in their order.

    The symbols go in requests of at most ``SYMBOLS_PER_REQUEST``, one after another, each
    with its pages read before the next is sent; each request's results are matched against
    the symbols it sent. Raises what ``signed_pages`` raises, and the errors below; a failure
    of any request raises for the whole call.

    Args:
        state: The client's state.
        symbols: The distinct symbols, trimmed and upper-cased; they are sent as given.

    Returns:
        One entry per symbol, in order: its pair, or ``UnknownSymbol`` when the answer
        leaves it out. ``[]``, with nothing sent, for no symbols.

    Raises:
        UnexpectedResponseError: A result isn't an object, or names no symbol, one its
            request didn't send, or one twice.
        UnreadableFieldError: A pair holds a value its model can't read.
    """
    pairs: list[CryptoApiTradingPair | UnknownSymbol] = []
    for chunk in _chunks(symbols):
        path = f"{TRADING_PAIRS_PATH}?{_symbols_query(chunk)}"
        items = yield from signed_pages(state, path)
        pairs += _by_symbol(chunk, items, CryptoApiTradingPair, path=TRADING_PAIRS_PATH, body=items)
    return pairs


def _account(state: ClientState) -> Routine[CryptoApiAccount]:
    """Read the v1 crypto trading account the client's keys belong to.

    Raises what ``signed_request`` raises, and ``UnreadableFieldError`` when the answer
    isn't an object or holds a value the model can't read.
    """
    answer = yield from signed_request(state, "GET", ACCOUNT_PATH)
    return build(CryptoApiAccount, answer)


def read_account_number(state: ClientState) -> Routine[str]:
    """Read the number of the account the client's keys belong to; only that field is read.

    Not ``CryptoApiAccount``: building it would let an account value the call doesn't use stop
    a call that needs only the number.

    Raises:
        UnexpectedResponseError: The account answer isn't a JSON object.
        IncompleteResponseError: It has no ``account_number``, or an empty one or one that
            isn't text.
    """
    answer = yield from signed_request(state, "GET", ACCOUNT_PATH)
    if not isinstance(answer, dict):
        raise _unexpected(ACCOUNT_PATH, answer, "the account answer isn't an object")
    number = answer.get("account_number")
    if not isinstance(number, str) or not number.strip():
        raise IncompleteResponseError("account_number")
    return number


def _trading_pairs(state: ClientState) -> Routine[list[CryptoApiTradingPair]]:
    items = yield from signed_pages(state, TRADING_PAIRS_PATH)
    return [build(CryptoApiTradingPair, item) for item in items]


def _trading_pairs_by_symbols(
    state: ClientState, input_symbols: object
) -> Routine[list[CryptoApiTradingPair | UnknownSymbol]]:
    symbols = normalize_symbols(input_symbols)
    return (yield from trading_pairs_for_normalized_symbols(state, symbols))


def _holdings(state: ClientState) -> Routine[list[CryptoApiHolding]]:
    number = yield from read_account_number(state)
    items = yield from signed_pages(state, HOLDINGS_PATH, params={"account_number": number})
    return [build(CryptoApiHolding, item) for item in items]


def _best_bid_ask(
    state: ClientState, input_symbols: object
) -> Routine[list[CryptoApiBidAsk | UnknownSymbol]]:
    quotes: list[CryptoApiBidAsk | UnknownSymbol] = []
    for chunk in _chunks(normalize_symbols(input_symbols)):
        path = f"{BEST_BID_ASK_PATH}?{_symbols_query(chunk)}"
        answer = yield from signed_request(state, "GET", path)
        results = _results(answer, BEST_BID_ASK_PATH)
        quotes += _by_symbol(chunk, results, CryptoApiBidAsk, path=BEST_BID_ASK_PATH, body=answer)
    return quotes


def _same_quantity(estimate: CryptoApiEstimatedPrice, quantity: Decimal) -> bool:
    # The model reads the echoed quantity exactly; an echo written to a float's precision,
    # shorter than the quantity sent, still matches as floats.
    answered = estimate.raw.get("quantity")
    return estimate.quantity == quantity or (
        isinstance(answered, float) and answered == float(quantity)
    )


def _estimated_price(
    state: ClientState, symbol: object, quantity: object, side: object
) -> Routine[CryptoApiEstimatedPrice]:
    checked_symbol = normalize_symbol(symbol)
    checked_quantity = positive(quantity, "quantity")
    checked_side = check_choice(side, "side", ESTIMATE_SIDES)
    query = urlencode(
        [
            ("symbol", checked_symbol),
            ("side", checked_side),
            ("quantity", plain_decimal(checked_quantity)),
        ]
    )
    answer = yield from signed_request(state, "GET", f"{ESTIMATED_PRICE_PATH}?{query}")
    results = _results(answer, ESTIMATED_PRICE_PATH)
    if len(results) != 1:
        raise _unexpected(ESTIMATED_PRICE_PATH, answer, "not exactly one estimate")
    estimate = build(CryptoApiEstimatedPrice, results[0])
    for field, value in (
        ("symbol", estimate.symbol),
        ("side", estimate.side),
        ("quantity", estimate.quantity),
    ):
        # This refusal is what lets the three fields be typed without None.
        if cast("str | Decimal | None", value) is None:
            raise IncompleteResponseError(field, subject=checked_symbol)
    if (
        estimate.symbol != checked_symbol
        or estimate.side != checked_side
        or not _same_quantity(estimate, checked_quantity)
    ):
        raise _unexpected(
            ESTIMATED_PRICE_PATH,
            answer,
            "the estimate isn't for the symbol, side and quantity sent",
        )
    return estimate


class SyncMethods(SyncCore):
    """The official Crypto Trading API reads on ``Client``."""

    def get_crypto_api_account(self) -> CryptoApiAccount:
        """Read the crypto trading account your API keys belong to, through the official API.

        The request is signed with the keys the client holds; no app login is needed.

        Returns:
            The account; ``CryptoApiAccount`` says how exact its amounts are.

        Raises:
            CryptoApiKeysMissingError: The client holds no keys.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401).
            RequestRefusedError: Robinhood refused the request with another status.
            UnreadableFieldError: The answer isn't an object, or holds a value the model
                can't read.
            UnexpectedResponseError: The answer isn't JSON.
            RequestTimeoutError: No answer came in time.
            ConnectionFailedError: The request couldn't reach Robinhood.
        """
        return self._run(_account(self._state))

    def get_crypto_api_trading_pairs(self) -> list[CryptoApiTradingPair]:
        """Read every trading pair the official API trades, with its increments and limits.

        Every page is read, and the pairs come back as Robinhood lists them.

        Returns:
            The pairs; ``[]`` when there are none.

        Raises:
            CryptoApiKeysMissingError: The client holds no keys.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401).
            RequestRefusedError: Robinhood refused a page with another status.
            UnexpectedResponseError: A page isn't an object with a ``results`` list, or a
                ``next`` link leaves the official host or repeats a page.
            UnreadableFieldError: A pair holds a value its model can't read.
            RequestTimeoutError: A page got no answer in time.
            ConnectionFailedError: A page couldn't reach Robinhood.
        """
        return self._run(_trading_pairs(self._state))

    def get_crypto_api_trading_pairs_by_symbols(
        self, input_symbols: Symbols
    ) -> list[CryptoApiTradingPair | UnknownSymbol]:
        """Read the trading pairs of the symbols you name, such as ``"BTC-USD"``.

        Each symbol is trimmed, upper-cased and sent once; a single ``str`` is one symbol. The
        symbols go in requests of at most 100, one after another, each with all its pages,
        and the pairs come back in the order asked.

        Args:
            input_symbols: One pair symbol, or an iterable of them.

        Returns:
            One entry per distinct symbol, in the order first asked: its pair, or
            ``UnknownSymbol`` when Robinhood's answer leaves it out. ``[]``, with nothing
            sent, for an empty iterable.

        Raises:
            TypeError: ``input_symbols`` or one of its items isn't a ``str``.
            ValueError: A symbol is empty after trimming or holds a comma.
            CryptoApiKeysMissingError: The client holds no keys.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401).
            RequestRefusedError: Robinhood refused a page with another status, such as 400 for a
                symbol it doesn't list.
            UnexpectedResponseError: A page isn't an object with a ``results`` list, or a
                ``next`` link leaves the official host or repeats a page; or a result isn't
                an object, or names no symbol, one its request didn't send, or one twice.
            UnreadableFieldError: A pair holds a value its model can't read.
            RequestTimeoutError: A page got no answer in time.
            ConnectionFailedError: A page couldn't reach Robinhood.
        """
        return self._run(_trading_pairs_by_symbols(self._state, input_symbols))

    def get_crypto_api_holdings(self) -> list[CryptoApiHolding]:
        """Read every crypto asset the account holds, through the official API.

        The account's number is read first, from the account the API keys belong to; the
        holdings are read on that account. Every page is read, and a failure on any page
        raises: no partial list is returned.

        Returns:
            The holdings, quantities as ``Decimal`` (``CryptoApiHolding`` says how exact);
            ``[]`` when there are none.

        Raises:
            CryptoApiKeysMissingError: The client holds no keys.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401).
            RequestRefusedError: Robinhood refused the account read or a page with another
                status.
            UnexpectedResponseError: A page isn't an object with a ``results`` list, or a
                ``next`` link leaves the official host or repeats a page, or the account
                answer isn't JSON or isn't an object.
            IncompleteResponseError: The account answer has no ``account_number``, or an
                empty one or one that isn't text.
            UnreadableFieldError: A holding holds a value its model can't read.
            RequestTimeoutError: The account read or a page got no answer in time.
            ConnectionFailedError: The account read or a page couldn't reach Robinhood.
        """
        return self._run(_holdings(self._state))

    def get_crypto_api_best_bid_ask(
        self, input_symbols: Symbols
    ) -> list[CryptoApiBidAsk | UnknownSymbol]:
        """Read the best bid and ask, with Robinhood's spreads, of the pairs you name.

        Each symbol is trimmed, upper-cased and sent once; a single ``str`` is one symbol. The
        symbols go in requests of at most 100, one after another, and the prices come back in
        the order asked.

        Args:
            input_symbols: One pair symbol, such as ``"BTC-USD"``, or an iterable of them.

        Returns:
            One entry per distinct symbol, in the order first asked: its prices, or
            ``UnknownSymbol`` when Robinhood's answer leaves it out. ``[]``, with nothing
            sent, for an empty iterable.

        Raises:
            TypeError: ``input_symbols`` or one of its items isn't a ``str``.
            ValueError: A symbol is empty after trimming or holds a comma.
            CryptoApiKeysMissingError: The client holds no keys.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401).
            RequestRefusedError: Robinhood refused a request with another status, such as 400
                for a symbol it doesn't list or won't quote.
            UnexpectedResponseError: An answer isn't JSON or has no ``results`` list, or a
                result isn't an object, or names no symbol, one its request didn't send, or
                one twice; ``status`` is ``None`` unless the answer isn't JSON.
            UnreadableFieldError: A result holds a value its model can't read.
            RequestTimeoutError: A request got no answer in time.
            ConnectionFailedError: A request couldn't reach Robinhood.
        """
        return self._run(_best_bid_ask(self._state, input_symbols))

    def get_crypto_api_estimated_price(
        self, symbol: str, quantity: Decimal | str | int, side: EstimateSide
    ) -> CryptoApiEstimatedPrice:
        """Read the estimated price of a quantity of one pair on one side of the book.

        The quantity is sent exactly as given, never rounded: ``Decimal("0.00012300")`` is
        sent as ``0.00012300``.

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
                ``bool``, a ``float`` or another type.
            ValueError: ``symbol`` is empty after trimming or holds a comma, ``quantity``
                isn't a finite decimal number greater than zero, or ``side`` is neither
                ``"bid"`` nor ``"ask"``.
            IncompleteResponseError: The estimate has no ``symbol``, ``side`` or
                ``quantity``.
            CryptoApiKeysMissingError: The client holds no keys.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401).
            RequestRefusedError: Robinhood refused the request with another status, such as 500
                for a symbol it doesn't list or won't quote.
            UnexpectedResponseError: The answer isn't JSON or has no ``results`` list, or
                doesn't hold exactly one estimate for the symbol, side and quantity sent, a
                symbol Robinhood leaves out included; ``status`` is ``None`` unless the answer
                isn't JSON.
            UnreadableFieldError: The estimate holds a value its model can't read.
            RequestTimeoutError: No answer came in time.
            ConnectionFailedError: The request couldn't reach Robinhood.
        """
        return self._run(_estimated_price(self._state, symbol, quantity, side))


class AsyncMethods(AsyncCore):
    """The official Crypto Trading API reads on ``AsyncClient``, as coroutines."""

    async def get_crypto_api_account(self) -> CryptoApiAccount:
        """Read the crypto trading account your API keys belong to, through the official API.

        The request is signed with the keys the client holds; no app login is needed.

        Returns:
            The account; ``CryptoApiAccount`` says how exact its amounts are.

        Raises:
            CryptoApiKeysMissingError: The client holds no keys.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401).
            RequestRefusedError: Robinhood refused the request with another status.
            UnreadableFieldError: The answer isn't an object, or holds a value the model
                can't read.
            UnexpectedResponseError: The answer isn't JSON.
            RequestTimeoutError: No answer came in time.
            ConnectionFailedError: The request couldn't reach Robinhood.
        """
        return await self._run(_account(self._state))

    async def get_crypto_api_trading_pairs(self) -> list[CryptoApiTradingPair]:
        """Read every trading pair the official API trades, with its increments and limits.

        Every page is read, and the pairs come back as Robinhood lists them.

        Returns:
            The pairs; ``[]`` when there are none.

        Raises:
            CryptoApiKeysMissingError: The client holds no keys.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401).
            RequestRefusedError: Robinhood refused a page with another status.
            UnexpectedResponseError: A page isn't an object with a ``results`` list, or a
                ``next`` link leaves the official host or repeats a page.
            UnreadableFieldError: A pair holds a value its model can't read.
            RequestTimeoutError: A page got no answer in time.
            ConnectionFailedError: A page couldn't reach Robinhood.
        """
        return await self._run(_trading_pairs(self._state))

    async def get_crypto_api_trading_pairs_by_symbols(
        self, input_symbols: Symbols
    ) -> list[CryptoApiTradingPair | UnknownSymbol]:
        """Read the trading pairs of the symbols you name, such as ``"BTC-USD"``.

        Each symbol is trimmed, upper-cased and sent once; a single ``str`` is one symbol. The
        symbols go in requests of at most 100, one after another, each with all its pages,
        and the pairs come back in the order asked.

        Args:
            input_symbols: One pair symbol, or an iterable of them.

        Returns:
            One entry per distinct symbol, in the order first asked: its pair, or
            ``UnknownSymbol`` when Robinhood's answer leaves it out. ``[]``, with nothing
            sent, for an empty iterable.

        Raises:
            TypeError: ``input_symbols`` or one of its items isn't a ``str``.
            ValueError: A symbol is empty after trimming or holds a comma.
            CryptoApiKeysMissingError: The client holds no keys.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401).
            RequestRefusedError: Robinhood refused a page with another status, such as 400 for a
                symbol it doesn't list.
            UnexpectedResponseError: A page isn't an object with a ``results`` list, or a
                ``next`` link leaves the official host or repeats a page; or a result isn't
                an object, or names no symbol, one its request didn't send, or one twice.
            UnreadableFieldError: A pair holds a value its model can't read.
            RequestTimeoutError: A page got no answer in time.
            ConnectionFailedError: A page couldn't reach Robinhood.
        """
        return await self._run(_trading_pairs_by_symbols(self._state, input_symbols))

    async def get_crypto_api_holdings(self) -> list[CryptoApiHolding]:
        """Read every crypto asset the account holds, through the official API.

        The account's number is read first, from the account the API keys belong to; the
        holdings are read on that account. Every page is read, and a failure on any page
        raises: no partial list is returned.

        Returns:
            The holdings, quantities as ``Decimal`` (``CryptoApiHolding`` says how exact);
            ``[]`` when there are none.

        Raises:
            CryptoApiKeysMissingError: The client holds no keys.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401).
            RequestRefusedError: Robinhood refused the account read or a page with another
                status.
            UnexpectedResponseError: A page isn't an object with a ``results`` list, or a
                ``next`` link leaves the official host or repeats a page, or the account
                answer isn't JSON or isn't an object.
            IncompleteResponseError: The account answer has no ``account_number``, or an
                empty one or one that isn't text.
            UnreadableFieldError: A holding holds a value its model can't read.
            RequestTimeoutError: The account read or a page got no answer in time.
            ConnectionFailedError: The account read or a page couldn't reach Robinhood.
        """
        return await self._run(_holdings(self._state))

    async def get_crypto_api_best_bid_ask(
        self, input_symbols: Symbols
    ) -> list[CryptoApiBidAsk | UnknownSymbol]:
        """Read the best bid and ask, with Robinhood's spreads, of the pairs you name.

        Each symbol is trimmed, upper-cased and sent once; a single ``str`` is one symbol. The
        symbols go in requests of at most 100, one after another, and the prices come back in
        the order asked.

        Args:
            input_symbols: One pair symbol, such as ``"BTC-USD"``, or an iterable of them.

        Returns:
            One entry per distinct symbol, in the order first asked: its prices, or
            ``UnknownSymbol`` when Robinhood's answer leaves it out. ``[]``, with nothing
            sent, for an empty iterable.

        Raises:
            TypeError: ``input_symbols`` or one of its items isn't a ``str``.
            ValueError: A symbol is empty after trimming or holds a comma.
            CryptoApiKeysMissingError: The client holds no keys.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401).
            RequestRefusedError: Robinhood refused a request with another status, such as 400
                for a symbol it doesn't list or won't quote.
            UnexpectedResponseError: An answer isn't JSON or has no ``results`` list, or a
                result isn't an object, or names no symbol, one its request didn't send, or
                one twice; ``status`` is ``None`` unless the answer isn't JSON.
            UnreadableFieldError: A result holds a value its model can't read.
            RequestTimeoutError: A request got no answer in time.
            ConnectionFailedError: A request couldn't reach Robinhood.
        """
        return await self._run(_best_bid_ask(self._state, input_symbols))

    async def get_crypto_api_estimated_price(
        self, symbol: str, quantity: Decimal | str | int, side: EstimateSide
    ) -> CryptoApiEstimatedPrice:
        """Read the estimated price of a quantity of one pair on one side of the book.

        The quantity is sent exactly as given, never rounded: ``Decimal("0.00012300")`` is
        sent as ``0.00012300``.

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
                ``bool``, a ``float`` or another type.
            ValueError: ``symbol`` is empty after trimming or holds a comma, ``quantity``
                isn't a finite decimal number greater than zero, or ``side`` is neither
                ``"bid"`` nor ``"ask"``.
            IncompleteResponseError: The estimate has no ``symbol``, ``side`` or
                ``quantity``.
            CryptoApiKeysMissingError: The client holds no keys.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401).
            RequestRefusedError: Robinhood refused the request with another status, such as 500
                for a symbol it doesn't list or won't quote.
            UnexpectedResponseError: The answer isn't JSON or has no ``results`` list, or
                doesn't hold exactly one estimate for the symbol, side and quantity sent, a
                symbol Robinhood leaves out included; ``status`` is ``None`` unless the answer
                isn't JSON.
            UnreadableFieldError: The estimate holds a value its model can't read.
            RequestTimeoutError: No answer came in time.
            ConnectionFailedError: The request couldn't reach Robinhood.
        """
        return await self._run(_estimated_price(self._state, symbol, quantity, side))
