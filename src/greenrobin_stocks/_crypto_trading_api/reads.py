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
an answer leaves out marked ``UnknownSymbol`` in its place.

Robinhood refuses the whole request for a symbol it doesn't list, and best bid/ask also for one it
doesn't quote, rather than leave it out: a 400 validation error on ``symbol``
(``refuses_the_symbol``). The two public symbol reads then search that request (``_search``):
each unknown symbol gets an ``UnknownSymbol`` entry and the others are read, every search request
a signed GET of some of the refused request's symbols. Any other failure of any request, the
search's included, raises for the whole call. ``trading_pairs_for_normalized_symbols``, the order
path's pair read, doesn't search: it raises the 400.

A list read raises ``UnexpectedResponseError`` for a page or answer with no ``results`` list, a
``next`` link off the official host or back to a page already read, or results it can't match to
what it asked for. Every other answer or result is built into its model. A model raises
``UnreadableFieldError`` for an answer that isn't an object or holds a value it can't read, and
reads a missing field as ``None``. ``_estimated_price`` also raises ``IncompleteResponseError``
for an estimate with no ``symbol``, ``side`` or ``quantity``. ``read_account_number`` reads the
account answer itself, without a model, and checks its number, as its docstring says.

``read_account_number``, ``trading_pairs_for_normalized_symbols`` and ``refuses_the_symbol``,
which other modules import, are in no ``__all__``.
"""

from collections.abc import Callable, Iterable, Iterator, Sequence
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
from greenrobin_stocks._request import (
    IncompleteResponseError,
    JSONValue,
    RequestRefusedError,
    UnexpectedResponseError,
)

_M = TypeVar("_M", bound=Model)
# One request of a symbol read: its entries, matched to the symbols it sent, in their order.
_Request: TypeAlias = Callable[[ClientState, Sequence[str]], Routine[list[_M | UnknownSymbol]]]

ACCOUNT_PATH = "/api/v1/crypto/trading/accounts/"
TRADING_PAIRS_PATH = "/api/v1/crypto/trading/trading_pairs/"
HOLDINGS_PATH = "/api/v2/crypto/trading/holdings/"
# Robinhood refuses more than 100 symbols in one best bid/ask request (400, "Too many symbols
# requested"), so both symbol reads send at most this many a request.
SYMBOLS_PER_REQUEST = 100
BEST_BID_ASK_PATH = "/api/v1/crypto/marketdata/best_bid_ask/"
ESTIMATED_PRICE_PATH = "/api/v1/crypto/marketdata/estimated_price/"

_BAD_REQUEST = 400
# How best bid/ask's refusal names the symbol it refuses, as Robinhood answers live.
_INVALID_SYMBOL = "Invalid symbol: "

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
        raise _unexpected(path, answer, "the answer has no results list")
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


def _errors_on_symbol(error: RequestRefusedError) -> list[dict[str, object]]:
    """The items of a 400 validation error's ``errors`` on ``symbol``; ``[]`` for any other."""
    body = error.body
    if error.status != _BAD_REQUEST or not isinstance(body, dict):
        return []
    report = cast("dict[str, object]", body)
    errors = report.get("errors")
    if report.get("type") != "validation_error" or not isinstance(errors, list):
        return []
    items = [
        cast("dict[str, object]", item)
        for item in cast("list[object]", errors)
        if isinstance(item, dict)
    ]
    return [item for item in items if item.get("attr") == "symbol"]


def refuses_the_symbol(error: RequestRefusedError) -> bool:
    """Say whether a refusal is Robinhood's 400 validation error on the ``symbol`` sent.

    Only the error's ``type`` and ``attr`` are read: Robinhood refuses a whole request this way
    when a symbol it sent is unknown, and the pair read's detail doesn't say which.
    """
    return bool(_errors_on_symbol(error))


def _named_symbol(error: RequestRefusedError, sent: Sequence[str]) -> str | None:
    """The symbol best bid/ask's refusal names, when it is one ``sent``; else ``None``.

    The detail is only compared with the symbols sent, so no other value of it is used.
    """
    refused = {_INVALID_SYMBOL + symbol: symbol for symbol in sent}
    for item in _errors_on_symbol(error):
        detail = item.get("detail")
        if isinstance(detail, str) and detail in refused:
            return refused[detail]
    return None


def _attempt(
    read: _Request[_M], state: ClientState, symbols: Sequence[str]
) -> Routine[list[_M | UnknownSymbol] | RequestRefusedError]:
    """Send one request; return its refusal on ``symbol`` instead of raising it."""
    try:
        return (yield from read(state, symbols))
    except RequestRefusedError as error:
        if not refuses_the_symbol(error):
            raise
        return error


def _find_one(
    read: _Request[_M],
    state: ClientState,
    failing: Sequence[str],
    entries: dict[str, _M | UnknownSymbol],
) -> Routine[int]:
    """Return the index of an unknown symbol in ``failing``, a request refused on ``symbol``.

    Sends the first half of the symbols still in doubt, rounded up: refused, the unknown one is
    in it; answered, its entries go in ``entries`` and the unknown one is in the other half,
    which isn't sent. The last symbol in doubt is the unknown one.
    """
    start, end = 0, len(failing)
    while end - start > 1:
        middle = start + (end - start + 1) // 2
        half = failing[start:middle]
        answer = yield from _attempt(read, state, half)
        if isinstance(answer, RequestRefusedError):
            end = middle
        else:
            entries.update(zip(half, answer, strict=True))
            start = middle
    return start


def _search(
    read: _Request[_M],
    state: ClientState,
    refused: Sequence[str],
    error: RequestRefusedError,
    *,
    names_the_symbol: bool,
) -> Routine[dict[str, _M | UnknownSymbol]]:
    """Read a request Robinhood refused on ``symbol``, giving each unknown symbol its entry.

    An unknown symbol is the one the refusal names, when ``names_the_symbol`` and it names one
    the request sent, or else the one ``_find_one`` finds. The symbols left (the others named, or
    those after the one found) are sent again as one request, and a refusal of it on ``symbol``
    is searched in turn. Any other refusal raises.

    Returns:
        Each symbol of ``refused`` mapped to its entry.
    """
    entries: dict[str, _M | UnknownSymbol] = {}
    pending, refusal = refused, error
    while True:
        named = _named_symbol(refusal, pending) if names_the_symbol else None
        if named is None:
            index = yield from _find_one(read, state, pending, entries)
            unknown, rest = pending[index], pending[index + 1 :]
        else:
            unknown, rest = named, [symbol for symbol in pending if symbol != named]
        entries[unknown] = UnknownSymbol(unknown)
        if not rest:
            return entries
        answer = yield from _attempt(read, state, rest)
        if not isinstance(answer, RequestRefusedError):
            entries.update(zip(rest, answer, strict=True))
            return entries
        pending, refusal = rest, answer


def _read_symbols(
    read: _Request[_M], state: ClientState, symbols: Sequence[str], *, names_the_symbol: bool
) -> Routine[list[_M | UnknownSymbol]]:
    """Read ``symbols`` in requests of at most ``SYMBOLS_PER_REQUEST``, searching a refused one."""
    entries: list[_M | UnknownSymbol] = []
    for chunk in _chunks(symbols):
        answer = yield from _attempt(read, state, chunk)
        if isinstance(answer, RequestRefusedError):
            found = yield from _search(
                read, state, chunk, answer, names_the_symbol=names_the_symbol
            )
            answer = [found[symbol] for symbol in chunk]
        entries += answer
    return entries


def _pairs_request(
    state: ClientState, symbols: Sequence[str]
) -> Routine[list[CryptoApiTradingPair | UnknownSymbol]]:
    """Read the pairs of ``symbols`` in one request, with its pages, matched in their order."""
    path = f"{TRADING_PAIRS_PATH}?{_symbols_query(symbols)}"
    items = yield from signed_pages(state, path)
    return _by_symbol(symbols, items, CryptoApiTradingPair, path=TRADING_PAIRS_PATH, body=items)


def _bid_ask_request(
    state: ClientState, symbols: Sequence[str]
) -> Routine[list[CryptoApiBidAsk | UnknownSymbol]]:
    """Read the best bid and ask of ``symbols`` in one request, matched in their order."""
    path = f"{BEST_BID_ASK_PATH}?{_symbols_query(symbols)}"
    answer = yield from signed_request(state, "GET", path)
    results = _results(answer, BEST_BID_ASK_PATH)
    return _by_symbol(symbols, results, CryptoApiBidAsk, path=BEST_BID_ASK_PATH, body=answer)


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
        pairs += yield from _pairs_request(state, chunk)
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
    return (yield from _read_symbols(_pairs_request, state, symbols, names_the_symbol=False))


def _holdings(state: ClientState) -> Routine[list[CryptoApiHolding]]:
    number = yield from read_account_number(state)
    items = yield from signed_pages(state, HOLDINGS_PATH, params={"account_number": number})
    return [build(CryptoApiHolding, item) for item in items]


def _best_bid_ask(
    state: ClientState, input_symbols: object
) -> Routine[list[CryptoApiBidAsk | UnknownSymbol]]:
    symbols = normalize_symbols(input_symbols)
    return (yield from _read_symbols(_bid_ask_request, state, symbols, names_the_symbol=True))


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
        raise _unexpected(
            ESTIMATED_PRICE_PATH, answer, "the answer doesn't hold exactly one estimate"
        )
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

        Robinhood refuses a whole request for a symbol it doesn't list, with a 400 validation
        error on ``symbol`` that doesn't say which. The read then asks again for half of the
        symbols in doubt until one is left, which it doesn't list, and asks once more for the
        symbols after it. One such symbol costs at most log2 of the request's size, rounded
        up, plus one more requests. Each search request is a signed GET retried as any other.

        Args:
            input_symbols: One pair symbol, or an iterable of them.

        Returns:
            One entry per distinct symbol, in the order first asked: its pair, or
            ``UnknownSymbol`` for a symbol Robinhood doesn't list or its answer leaves out.
            ``[]``, with nothing sent, for an empty iterable.

        Raises:
            TypeError: ``input_symbols`` or one of its items isn't a ``str``.
            ValueError: A symbol is empty after trimming or holds a comma.
            CryptoApiKeysMissingError: The client holds no keys.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401).
            RequestRefusedError: Robinhood refused a page with another status, or with a 400
                that isn't a validation error on ``symbol``; no entries are returned.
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

        Robinhood refuses a whole request for a symbol it doesn't list, with a 400 validation
        error on ``symbol`` naming it. The read then asks again for the other symbols, once
        per symbol refused; a refusal that names no symbol sent is searched as the trading
        pairs read searches one. Each such request is a signed GET retried as any other.

        Args:
            input_symbols: One pair symbol, such as ``"BTC-USD"``, or an iterable of them.

        Returns:
            One entry per distinct symbol, in the order first asked: its prices, or
            ``UnknownSymbol`` for a symbol Robinhood refuses or its answer leaves out.
            Robinhood refuses a listed pair it won't quote the same way, so that pair gets
            ``UnknownSymbol`` too. ``[]``, with nothing sent, for an empty iterable.

        Raises:
            TypeError: ``input_symbols`` or one of its items isn't a ``str``.
            ValueError: A symbol is empty after trimming or holds a comma.
            CryptoApiKeysMissingError: The client holds no keys.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401).
            RequestRefusedError: Robinhood refused a request with another status, or with a
                400 that isn't a validation error on ``symbol``; no entries are returned.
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

        Robinhood refuses a whole request for a symbol it doesn't list, with a 400 validation
        error on ``symbol`` that doesn't say which. The read then asks again for half of the
        symbols in doubt until one is left, which it doesn't list, and asks once more for the
        symbols after it. One such symbol costs at most log2 of the request's size, rounded
        up, plus one more requests. Each search request is a signed GET retried as any other.

        Args:
            input_symbols: One pair symbol, or an iterable of them.

        Returns:
            One entry per distinct symbol, in the order first asked: its pair, or
            ``UnknownSymbol`` for a symbol Robinhood doesn't list or its answer leaves out.
            ``[]``, with nothing sent, for an empty iterable.

        Raises:
            TypeError: ``input_symbols`` or one of its items isn't a ``str``.
            ValueError: A symbol is empty after trimming or holds a comma.
            CryptoApiKeysMissingError: The client holds no keys.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401).
            RequestRefusedError: Robinhood refused a page with another status, or with a 400
                that isn't a validation error on ``symbol``; no entries are returned.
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

        Robinhood refuses a whole request for a symbol it doesn't list, with a 400 validation
        error on ``symbol`` naming it. The read then asks again for the other symbols, once
        per symbol refused; a refusal that names no symbol sent is searched as the trading
        pairs read searches one. Each such request is a signed GET retried as any other.

        Args:
            input_symbols: One pair symbol, such as ``"BTC-USD"``, or an iterable of them.

        Returns:
            One entry per distinct symbol, in the order first asked: its prices, or
            ``UnknownSymbol`` for a symbol Robinhood refuses or its answer leaves out.
            Robinhood refuses a listed pair it won't quote the same way, so that pair gets
            ``UnknownSymbol`` too. ``[]``, with nothing sent, for an empty iterable.

        Raises:
            TypeError: ``input_symbols`` or one of its items isn't a ``str``.
            ValueError: A symbol is empty after trimming or holds a comma.
            CryptoApiKeysMissingError: The client holds no keys.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401).
            RequestRefusedError: Robinhood refused a request with another status, or with a
                400 that isn't a validation error on ``symbol``; no entries are returned.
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
