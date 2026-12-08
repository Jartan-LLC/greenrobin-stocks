"""The crypto read routines, their URLs and the argument checks that run before them.

Each read is a routine over a client's ``ClientState``, so the crypto methods, and the
crypto order and history routines, compose them with ``yield from``: a call's requests go
out in the order of its ``yield from`` lines, on either driver. The checks are plain
functions. ``checked_crypto_id`` runs in ``get_crypto_quote_from_id``, before
``read_quote_by_id``, because order placement passes that routine the id Robinhood sent;
the other checks run at the top of their routines, before the first request. A pair id
Robinhood sent is checked when the pair is built (``CurrencyPair.id`` is an ``id_field``), so
only a hyphenated UUID reaches the quote or historicals URL. No routine catches a request's
exception, logs, retries or remembers an answer.
"""

import re

from greenrobin_stocks._accounts import MultipleProductAccountsError
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._crypto.errors import UnknownCryptoPairError
from greenrobin_stocks._crypto.models import (
    CryptoAccount,
    CryptoHistoricalBar,
    CryptoHistoricalSeries,
    CryptoPosition,
    CryptoQuote,
    CurrencyPair,
)
from greenrobin_stocks._models.base import build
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

# The historical arguments Robinhood serves, in the order the docstrings list them.
INTERVALS = ("minute", "15second", "5minute", "10minute", "hour", "day", "week")
SPANS = ("hour", "day", "week", "month", "3month", "year", "5year")
BOUNDS = ("24_7", "extended", "regular", "trading")
DAY_ONLY_BOUNDS = ("extended", "trading")

# The characters of Robinhood's ids, which are UUIDs. Anything else could end the id's path
# segment (``/``, ``?``, ``#``), be resolved by httpx2 (``.`` and ``..``), be read as a
# separator by a server (``\``, or ``%2f`` decoded) or make httpx2 raise (control characters).
_ID = re.compile(r"[A-Za-z0-9-]+")


def quote_url(crypto_id: str) -> str:
    """Return the URL of the quote of the pair ``crypto_id``."""
    return f"https://api.robinhood.com/marketdata/forex/quotes/{crypto_id}/"


def historicals_url(crypto_id: str) -> str:
    """Return the URL of the historicals of the pair ``crypto_id``."""
    return f"https://api.robinhood.com/marketdata/forex/historicals/{crypto_id}/"


def is_path_segment(value: str) -> bool:
    """Tell whether ``value`` is made only of ASCII letters, digits and ``-``, and isn't empty.

    Such a value names one resource in a URL path, as given.
    """
    return _ID.fullmatch(value) is not None


def checked_path_id(value: object, name: str, noun: str) -> str:
    """Return a caller's id ``value`` unchanged when it can name one ``noun`` in a URL path.

    ``name`` is the argument's name, which the messages give.

    Raises:
        TypeError: ``value`` isn't a ``str``.
        ValueError: ``value`` is empty or holds a character other than an ASCII letter, a
            digit or ``-``.
    """
    if not isinstance(value, str):
        msg = f"{name} must be a str, not {type(value).__name__}"
        raise TypeError(msg)
    if not is_path_segment(value):
        msg = f"{name} must be a Robinhood {noun} id, not {value!r}"
        raise ValueError(msg)
    return value


def checked_crypto_id(crypto_id: object) -> str:
    """Return a caller's ``crypto_id`` unchanged when it can name one pair in a URL path.

    Raises:
        TypeError: ``crypto_id`` isn't a ``str``.
        ValueError: ``crypto_id`` is empty or holds a character other than an ASCII letter,
            a digit or ``-``.
    """
    return checked_path_id(crypto_id, "crypto_id", "pair")


def checked_symbol(symbol: object) -> str:
    """Return ``symbol`` trimmed and upper-cased, as a pair's asset code is written.

    Raises:
        TypeError: ``symbol`` isn't a ``str``.
        ValueError: ``symbol`` is empty once trimmed.
    """
    if not isinstance(symbol, str):
        msg = f"symbol must be a str, not {type(symbol).__name__}"
        raise TypeError(msg)
    normalized = symbol.strip().upper()
    if not normalized:
        msg = f"symbol must name a crypto asset, got {symbol!r}"
        raise ValueError(msg)
    return normalized


def check_historical_arguments(interval: object, span: object, bounds: object) -> None:
    """Refuse an ``interval``, ``span`` or ``bounds`` Robinhood doesn't serve, in that order.

    Raises:
        ValueError: A value outside its list, a non-``str`` included, or ``extended`` or
            ``trading`` bounds with a span other than ``day``.
    """
    for name, value, accepted in (
        ("interval", interval, INTERVALS),
        ("span", span, SPANS),
        ("bounds", bounds, BOUNDS),
    ):
        if value not in accepted:
            msg = f"{name} must be one of {', '.join(accepted)}; got {value!r}"
            raise ValueError(msg)
    if bounds in DAY_ONLY_BOUNDS and span != "day":
        msg = f"bounds {bounds!r} needs span 'day'; got span {span!r}"
        raise ValueError(msg)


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


def read_pairs(state: ClientState) -> Routine[list[CurrencyPair]]:
    """Read every currency pair, in Robinhood's order."""
    pairs = yield from paginate(state, CURRENCY_PAIRS_URL)
    return [build(CurrencyPair, item) for item in pairs]


def read_pair_by_symbol(state: ClientState, symbol: object) -> Routine[CurrencyPair]:
    """Read the first pair whose asset code is ``symbol``, trimmed and upper-cased.

    Every listed pair's asset code is read with :func:`_listed_code`, then only the first
    match is built, so another pair's other fields don't stop the lookup.

    Raises:
        UnknownCryptoPairError: No pair has that asset code.
        UnreadableFieldError: A listed item's asset code can't be read, or the pair found
            holds a value a field can't read.
    """
    normalized = checked_symbol(symbol)
    items = yield from paginate(state, CURRENCY_PAIRS_URL)
    matches = [item for item in items if _listed_code(item) == normalized]
    if not matches:
        # checked_symbol has refused anything but a str.
        raise UnknownCryptoPairError(symbol=str(symbol))
    return build(CurrencyPair, matches[0])


def read_pair_id(state: ClientState, symbol: object) -> Routine[str]:
    """Read the id of the pair ``read_pair_by_symbol`` finds.

    Raises:
        IncompleteResponseError: The pair found has no id.
    """
    pair = yield from read_pair_by_symbol(state, symbol)
    if pair.id is None:
        # read_pair_by_symbol has refused anything but a str.
        raise IncompleteResponseError("id", subject=str(symbol))
    return pair.id


def read_pair_by_id(state: ClientState, crypto_id: object) -> Routine[CurrencyPair]:
    """Read the first pair whose id is ``crypto_id``, from the pairs list.

    Every listed pair's id is read with :func:`_listed_id`, then only the first match is
    built, as in :func:`read_pair_by_symbol`.

    Raises:
        TypeError: ``crypto_id`` isn't a ``str``; nothing is sent.
        UnknownCryptoPairError: No pair has that id.
        UnreadableFieldError: A listed item's id can't be read, or the pair found holds a
            value a field can't read.
    """
    if not isinstance(crypto_id, str):
        msg = f"crypto_id must be a str, not {type(crypto_id).__name__}"
        raise TypeError(msg)
    items = yield from paginate(state, CURRENCY_PAIRS_URL)
    matches = [item for item in items if _listed_id(item) == crypto_id]
    if not matches:
        raise UnknownCryptoPairError(crypto_id=crypto_id)
    return build(CurrencyPair, matches[0])


# The two readers below build only the match key, so a malformed key raises the
# UnreadableFieldError a full build would, wherever the item is listed: a pair skipped for a
# malformed key could make the pair asked for read as unknown. An absent, null or "" key
# reads None, which matches no symbol or id. The item's other fields aren't read.


def _listed_code(item: JSONValue) -> str | None:
    """Read a listed item's asset code as ``CurrencyPair`` reads it, or ``None``.

    Raises:
        UnreadableFieldError: The item isn't an object, its ``asset_currency`` isn't an
            object, or the code isn't a string.
    """
    payload = item
    if isinstance(item, dict):
        asset = item.get("asset_currency")
        payload = {
            "asset_currency": {"code": asset.get("code")} if isinstance(asset, dict) else asset
        }
    currency = build(CurrencyPair, payload).asset_currency
    return None if currency is None else currency.code


def _listed_id(item: JSONValue) -> str | None:
    """Read a listed item's id as ``CurrencyPair`` reads it, or ``None``.

    Raises:
        UnreadableFieldError: The item isn't an object, or the id isn't a hyphenated UUID.
    """
    payload = {"id": item.get("id")} if isinstance(item, dict) else item
    return build(CurrencyPair, payload).id


def read_quote_by_id(state: ClientState, crypto_id: str) -> Routine[CryptoQuote]:
    """Read the quote of the pair ``crypto_id``."""
    answer = yield from request(state, "GET", quote_url(crypto_id))
    return build(CryptoQuote, answer)


def read_quote(state: ClientState, symbol: object) -> Routine[CryptoQuote]:
    """Read the quote of the pair ``read_pair_by_symbol`` finds.

    Raises:
        UnknownCryptoPairError: No pair has that asset code; no quote request is sent.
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
    check_historical_arguments(interval, span, bounds)
    crypto_id = yield from read_pair_id(state, symbol)
    url = historicals_url(crypto_id)
    # The check has refused anything but one of its strs.
    params = {"interval": str(interval), "span": str(span), "bounds": str(bounds)}
    answer = yield from request(state, "GET", url, params=params)
    series = build(CryptoHistoricalSeries, answer)
    if series.data_points is None:
        raise UnexpectedResponseError(
            method="GET", url=url, body=answer, detail="no data_points list"
        )
    return _set_series_symbol(series)


def _set_series_symbol(series: CryptoHistoricalSeries) -> list[CryptoHistoricalBar]:
    """Set the series' symbol on each of its bars, in place, and return them as a new list."""
    bars = list(series.data_points or ())
    for bar in bars:
        # A bar's .raw stays the data point as received, so the symbol is set past the
        # model's freeze; the option price history sets its bars' symbol the same way.
        # Ceiling: one declared field per bar model; once the model base can supply a field
        # from outside the payload, these move to it.
        object.__setattr__(bar, "symbol", series.symbol)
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
