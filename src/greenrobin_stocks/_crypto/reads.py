"""The crypto read routines, their URLs and the argument checks that run before them.

Each read is a routine over a client's ``ClientState``, so the crypto methods, and the
crypto order and history routines, compose them with ``yield from``: a call's requests go
out in the order of its ``yield from`` lines, on either driver. The checks are plain
functions. ``checked_crypto_id`` runs at the top of ``read_pair_by_id`` and in
``get_crypto_quote_by_id``, before ``read_quote_by_id``, because order placement passes that
routine the id Robinhood sent; the other checks run at the top of their routines, before the
first request. A pair id Robinhood sent is checked when the pair is built
(``CryptoCurrencyPair.id`` is an ``id_field``), so only a hyphenated UUID reaches the quote or
historicals URL. The package docstring states what no routine does.
"""

from dataclasses import dataclass
from typing import Final, Literal, TypeAlias, cast, get_args

from greenrobin_stocks._accounts import MultipleProductAccountsError
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._crypto.errors import UnknownCryptoPairError
from greenrobin_stocks._crypto.models import (
    CryptoAccount,
    CryptoCurrencyPair,
    CryptoHistoricalBar,
    CryptoHistoricalSeries,
    CryptoPosition,
    CryptoQuote,
)
from greenrobin_stocks._crypto.order_errors import (
    NO_USD_PAIR,
    QUOTE_CURRENCY,
    SEVERAL_USD_PAIRS,
    UnusableCryptoDataError,
)
from greenrobin_stocks._market_data import HistoricalsRule, check_historicals_arguments
from greenrobin_stocks._models.base import build, set_at_construction
from greenrobin_stocks._models.model import read_field
from greenrobin_stocks._orders.ids import is_order_id
from greenrobin_stocks._request import (
    IncompleteResponseError,
    JSONValue,
    UnexpectedResponseError,
    paginate,
    request,
)

ACCOUNTS_URL = "https://nummus.robinhood.com/accounts/"
CURRENCY_PAIRS_URL = "https://nummus.robinhood.com/currency_pairs/"
HOLDINGS_URL = "https://nummus.robinhood.com/holdings/"
# The only quote currency an order is placed in: orders are sized in US dollars.
ORDER_QUOTE_CODE: Final = "USD"

# The historical arguments Robinhood serves, in the order the docstrings list them.
CryptoInterval: TypeAlias = Literal[
    "minute", "15second", "5minute", "10minute", "hour", "day", "week"
]
CryptoSpan: TypeAlias = Literal["hour", "day", "week", "month", "3month", "year", "5year"]
CryptoBounds: TypeAlias = Literal["24_7", "extended", "regular", "trading"]

INTERVALS: tuple[str, ...] = get_args(CryptoInterval)
SPANS: tuple[str, ...] = get_args(CryptoSpan)
BOUNDS: tuple[str, ...] = get_args(CryptoBounds)
HISTORICALS_RULE = HistoricalsRule(
    intervals=INTERVALS,
    spans=SPANS,
    bounds=BOUNDS,
    refusal="{name} must be one of {listed}, not {value!r}",
    quoted=True,
    day_only="bounds={bounds!r} needs span='day', not span={span!r}",
    day_only_bounds=("extended", "trading"),
)


def quote_url(crypto_id: str) -> str:
    """Return the URL of the quote of the pair ``crypto_id``."""
    return f"https://api.robinhood.com/marketdata/forex/quotes/{crypto_id}/"


def historicals_url(crypto_id: str) -> str:
    """Return the URL of the historicals of the pair ``crypto_id``."""
    return f"https://api.robinhood.com/marketdata/forex/historicals/{crypto_id}/"


def checked_crypto_id(crypto_id: object) -> str:
    """Return a caller's ``crypto_id`` unchanged when it can name one pair in a URL path.

    The id is held to the order-id rule's pattern (``_orders.ids.is_order_id``), which keeps it
    one path segment, so a change to that rule changes this check too. The ``ValueError``'s
    message shows the value.

    Raises:
        TypeError: ``crypto_id`` isn't a ``str``.
        ValueError: ``crypto_id`` is empty or holds a character other than an ASCII letter,
            a digit or ``-``.
    """
    if not isinstance(crypto_id, str):
        msg = f"crypto_id must be a str, not {type(crypto_id).__name__}"
        raise TypeError(msg)
    if not is_order_id(crypto_id):
        # The base class's own method, so a subclass can't change the message or raise.
        msg = (
            "crypto_id must be one or more ASCII letters, digits or '-', "
            f"not {str.__repr__(crypto_id)}"
        )
        raise ValueError(msg)
    return crypto_id


def checked_symbol(symbol: object) -> str:
    """Return ``symbol`` trimmed and upper-cased, as a pair's codes are written.

    Raises:
        TypeError: ``symbol`` isn't a ``str``.
        ValueError: ``symbol`` is empty once trimmed.
    """
    if not isinstance(symbol, str):
        msg = f"symbol must be a str, not {type(symbol).__name__}"
        raise TypeError(msg)
    normalized = symbol.strip().upper()
    if not normalized:
        msg = "symbol must not be empty or blank"
        raise ValueError(msg)
    return normalized


@dataclass(frozen=True, slots=True)
class PairName:
    """The pair or pairs a checked symbol names.

    Attributes:
        text: The symbol, trimmed and upper-cased, which the errors name.
        asset_code: The asset code the pairs have.
        quote_code: The quote code the pair has, for the pair form; ``None`` for an asset code,
            which names every pair of its asset.
    """

    text: str
    asset_code: str
    quote_code: str | None


def parsed_symbol(symbol: object) -> PairName:
    """Return the pair or pairs ``symbol`` names: by asset code, or as ``"<ASSET>-<QUOTE>"``.

    A text holding exactly one ``-``, with something on each side, is the pair form; any other
    text is an asset code, so one such as ``"-DOGE"`` or ``"A-B-C"`` matches no listed pair.

    >>> parsed_symbol(" doge-usd ")
    PairName(text='DOGE-USD', asset_code='DOGE', quote_code='USD')
    >>> parsed_symbol("A-B-C")
    PairName(text='A-B-C', asset_code='A-B-C', quote_code=None)

    Raises:
        TypeError: ``symbol`` isn't a ``str``.
        ValueError: ``symbol`` is empty once trimmed.
    """
    text = checked_symbol(symbol)
    asset_code, dash, quote_code = text.partition("-")
    if dash and asset_code and quote_code and "-" not in quote_code:
        return PairName(text, asset_code, quote_code)
    return PairName(text, text, None)


def read_account_entries(state: ClientState) -> Routine[list[JSONValue]]:
    """Read every page of the crypto account listing, refusing more than one account.

    Nothing is built, so a listed account a field can't read doesn't fail the read.

    Returns:
        The listing's entries: the login's one account, or none.

    Raises:
        MultipleProductAccountsError: The listing holds more than one account.
    """
    accounts = yield from paginate(state, ACCOUNTS_URL)
    if len(accounts) > 1:
        raise MultipleProductAccountsError(product="crypto", listed=len(accounts))
    return accounts


def read_account(state: ClientState) -> Routine[CryptoAccount | None]:
    """Read the login's one crypto account, built, or ``None`` when it has none."""
    accounts = yield from read_account_entries(state)
    return build(CryptoAccount, accounts[0]) if accounts else None


def read_pairs(state: ClientState) -> Routine[list[CryptoCurrencyPair]]:
    """Read every currency pair, in Robinhood's order."""
    pairs = yield from paginate(state, CURRENCY_PAIRS_URL)
    return [build(CryptoCurrencyPair, item) for item in pairs]


def read_pair_by_symbol(state: ClientState, symbol: object) -> Routine[CryptoCurrencyPair]:
    """Read the first pair ``symbol`` names, as :func:`parsed_symbol` reads it.

    Only the first match is built, so another pair's other fields don't stop the lookup.

    Raises:
        UnknownCryptoPairError: No pair matches; it names the symbol, trimmed and upper-cased.
        UnreadableFieldError: A listed item's asset code, or for the pair form the quote code
            of an item with that asset code, can't be read, or the pair found holds a value a
            field can't read.
    """
    matches = yield from _matching_items(state, parsed_symbol(symbol))
    return build(CryptoCurrencyPair, matches[0])


def read_order_pair(state: ClientState, code: str, *, symbol: str) -> Routine[CryptoCurrencyPair]:
    """Read the one pair quoted in USD among those ``code`` names, the pair an order uses.

    Args:
        state: The client's state.
        code: The order's symbol as ``check_order`` returned it, trimmed and upper-cased.
        symbol: The order's symbol as the caller gave it, which ``UnusableCryptoDataError``
            names.

    Raises:
        UnknownCryptoPairError: No pair matches, as :func:`read_pair_by_symbol` raises it.
        UnusableCryptoDataError: The pairs ``code`` names hold none quoted in USD, or more
            than one; its ``crypto_id`` is ``None``.
        UnreadableFieldError: A listed item's asset code, or the quote code of an item with
            that asset code, can't be read, or the pair found holds a value a field can't read.
    """
    matches = yield from _matching_items(state, parsed_symbol(code))
    in_usd = [item for item in matches if _listed_quote_code(item) == ORDER_QUOTE_CODE]
    if len(in_usd) != 1:
        raise UnusableCryptoDataError(
            symbol=symbol,
            crypto_id=None,
            field=QUOTE_CURRENCY,
            reason=SEVERAL_USD_PAIRS if in_usd else NO_USD_PAIR,
        )
    return build(CryptoCurrencyPair, in_usd[0])


def _matching_items(state: ClientState, name: PairName) -> Routine[list[JSONValue]]:
    """Read every page of pairs and keep the items ``name`` matches, in Robinhood's order.

    Raises:
        UnknownCryptoPairError: No item matches.
    """
    items = yield from paginate(state, CURRENCY_PAIRS_URL)
    matches = [item for item in items if _listed_code(item) == name.asset_code]
    if name.quote_code is None:
        if not matches:
            raise UnknownCryptoPairError(symbol=name.text)
        return matches
    matches = [item for item in matches if _listed_quote_code(item) == name.quote_code]
    if not matches:
        raise UnknownCryptoPairError(symbol=name.text, _noun="symbol")
    return matches


def read_pair_id(state: ClientState, symbol: object) -> Routine[str]:
    """Read the id of the pair ``read_pair_by_symbol`` finds.

    Raises:
        IncompleteResponseError: The pair found has no id; its subject is the symbol, trimmed
            and upper-cased.
    """
    code = checked_symbol(symbol)
    pair = yield from read_pair_by_symbol(state, code)
    if pair.id is None:
        raise IncompleteResponseError("id", subject=code)
    return pair.id


def read_pair_by_id(state: ClientState, crypto_id: object) -> Routine[CryptoCurrencyPair]:
    """Read the first pair whose id is ``crypto_id``, from the pairs list.

    Every listed pair's id is read with :func:`_listed_id`, then only the first match is
    built, as in :func:`read_pair_by_symbol`.

    Raises:
        TypeError: ``crypto_id`` isn't a ``str``; nothing is sent.
        ValueError: ``crypto_id`` is empty or holds a character other than an ASCII letter,
            a digit or ``-``; nothing is sent.
        UnknownCryptoPairError: No pair has that id.
        UnreadableFieldError: A listed item's id can't be read, or the pair found holds a
            value a field can't read.
    """
    checked = checked_crypto_id(crypto_id)
    items = yield from paginate(state, CURRENCY_PAIRS_URL)
    matches = [item for item in items if _listed_id(item) == checked]
    if not matches:
        raise UnknownCryptoPairError(crypto_id=checked)
    return build(CryptoCurrencyPair, matches[0])


# The three readers below read only the match key, through the model base's one-field reader,
# so a malformed key raises the UnreadableFieldError a full build would, wherever the item is
# listed: a pair skipped for a malformed key could make the pair asked for read as unknown.
# The quote code is read only on the items whose asset code matched, since no other item can
# be the pair asked for. An absent, null or "" key reads None, which matches no symbol or id.
# The item's other fields aren't read.


def _listed_code(item: JSONValue) -> str | None:
    """Read a listed item's asset code as ``CryptoCurrencyPair`` reads it, or ``None``.

    Raises:
        UnreadableFieldError: The item isn't an object, its ``asset_currency`` isn't an
            object, or the code isn't a string.
    """
    return cast("str | None", read_field(CryptoCurrencyPair, item, "asset_currency", "code"))


def _listed_quote_code(item: JSONValue) -> str | None:
    """Read a listed item's quote code as ``CryptoCurrencyPair`` reads it, or ``None``.

    Raises:
        UnreadableFieldError: The item isn't an object, its ``quote_currency`` isn't an
            object, or the code isn't a string.
    """
    return cast("str | None", read_field(CryptoCurrencyPair, item, "quote_currency", "code"))


def _listed_id(item: JSONValue) -> str | None:
    """Read a listed item's id as ``CryptoCurrencyPair`` reads it, or ``None``.

    Raises:
        UnreadableFieldError: The item isn't an object, or the id isn't a hyphenated UUID.
    """
    return cast("str | None", read_field(CryptoCurrencyPair, item, "id"))


def read_quote_by_id(state: ClientState, crypto_id: str) -> Routine[CryptoQuote]:
    """Read the quote of the pair ``crypto_id``."""
    answer = yield from request(state, "GET", quote_url(crypto_id))
    return build(CryptoQuote, answer)


def read_quote(state: ClientState, symbol: object) -> Routine[CryptoQuote]:
    """Read the quote of the pair ``read_pair_by_symbol`` finds.

    Raises:
        UnknownCryptoPairError: No pair matches the symbol; no quote request is sent.
    """
    crypto_id = yield from read_pair_id(state, symbol)
    return (yield from read_quote_by_id(state, crypto_id))


def read_historicals(
    state: ClientState, symbol: object, *, interval: object, span: object, bounds: object
) -> Routine[list[CryptoHistoricalBar]]:
    """Read the historical bars of the pair ``read_pair_by_symbol`` finds.

    Raises:
        UnexpectedResponseError: The answer has no ``data_points`` list.
    """
    check_historicals_arguments(interval, span, bounds, HISTORICALS_RULE)
    crypto_id = yield from read_pair_id(state, symbol)
    url = historicals_url(crypto_id)
    # The check has refused anything but one of its strs.
    params = {"interval": str(interval), "span": str(span), "bounds": str(bounds)}
    answer = yield from request(state, "GET", url, params=params)
    series = build(CryptoHistoricalSeries, answer)
    if series.data_points is None:
        raise UnexpectedResponseError(
            method="GET", url=url, body=answer, detail="the answer has no data_points list"
        )
    return _set_series_symbol(series)


def _set_series_symbol(series: CryptoHistoricalSeries) -> list[CryptoHistoricalBar]:
    """Set the series' symbol on each of its bars, in place, and return them as a new list."""
    bars = list(series.data_points or ())
    for bar in bars:
        # A bar's .raw stays the data point as received, so the symbol is set through the
        # model base's construction setter; the option price history sets its bars' symbol
        # the same way.
        set_at_construction(bar, symbol=series.symbol)
    return bars


def read_positions(state: ClientState) -> Routine[list[CryptoPosition]]:
    """Read the crypto account listing, then every crypto position, in Robinhood's order."""
    yield from read_account_entries(state)
    holdings = yield from paginate(state, HOLDINGS_URL)
    return [build(CryptoPosition, item) for item in holdings]


def read_open_positions(state: ClientState) -> Routine[list[CryptoPosition]]:
    """Read the positions with a non-zero quantity, asking Robinhood with ``nonzero=true``.

    A position whose quantity is zero or absent is also left out here, in case Robinhood
    ignores the parameter.
    """
    yield from read_account_entries(state)
    holdings = yield from paginate(state, HOLDINGS_URL, params={"nonzero": "true"})
    positions = [build(CryptoPosition, item) for item in holdings]
    return [p for p in positions if p.quantity is not None and p.quantity != 0]
