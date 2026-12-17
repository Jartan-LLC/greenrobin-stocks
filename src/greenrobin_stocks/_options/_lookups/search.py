"""The option search, the match rule, and the lookups by contract built on them.

One search serves both the tradable-option list and the one-option lookup, so the two ask
Robinhood the same question. Neither trusts the search answer to apply the filters sent:
both keep only the records that have the expiration date, strike and type asked, the chain
id of the chain searched, and the state ``active``. The lookup sends nothing after the
search.
"""

from collections.abc import Callable

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._inputs.numeric_input import plain_decimal
from greenrobin_stocks._inputs.time_input import day_text
from greenrobin_stocks._market_data import normalize_symbol
from greenrobin_stocks._models.base import build
from greenrobin_stocks._options._lookups.chains import resolve_chains
from greenrobin_stocks._options._lookups.checks import (
    CheckedContract,
    OptionFilters,
    check_contract,
    check_filters,
    led_by,
)
from greenrobin_stocks._options._lookups.errors import AmbiguousOptionError, OptionNotFoundError
from greenrobin_stocks._options._lookups.models import ChainRef, FoundOption, OptionInstrument
from greenrobin_stocks._options._lookups.urls import OPTION_INSTRUMENTS
from greenrobin_stocks._request import IncompleteResponseError, paginate

_ACTIVE = "active"


def search_options(
    state: ClientState, chain: ChainRef, filters: OptionFilters
) -> Routine[list[OptionInstrument]]:
    """Read every page of one chain's active options, searched with the filters given.

    Args:
        state: The client's state.
        chain: The chain searched.
        filters: The filters; one left ``None`` is not sent.

    Returns:
        Every option the search answers, in page order, not re-checked against the filters.

    Raises:
        UnreadableFieldError: A result can't be read as an option.
        UnexpectedResponseError: As ``paginate``: a page isn't a page of results, or its
            ``next`` link is refused or would read a page again; no partial list is returned.
        RequestFailedError: A page failed; no partial list is returned.
    """
    params: dict[str, str] = {"chain_id": chain.id, "chain_symbol": chain.symbol, "state": _ACTIVE}
    if filters.expiration_date is not None:
        params["expiration_dates"] = day_text(filters.expiration_date)
    if filters.strike_price is not None:
        params["strike_price"] = plain_decimal(filters.strike_price)
    if filters.option_type is not None:
        params["type"] = filters.option_type
    items = yield from paginate(state, OPTION_INSTRUMENTS, params=params)
    return [build(OptionInstrument, item) for item in items]


def fits(option: OptionInstrument, filters: OptionFilters) -> bool:
    """Say whether ``option`` has the expiration date, strike and type each filter asks.

    Strikes compare as ``Decimal``s, so ``122.50`` equals ``122.5``. A filter left
    ``None`` accepts any value; a field the record lacks fails a filter that is set.

    Args:
        option: A search result.
        filters: The filters.

    Returns:
        Whether the option fits.
    """
    return (
        (filters.expiration_date is None or option.expiration_date == filters.expiration_date)
        and (filters.strike_price is None or option.strike_price == filters.strike_price)
        and (filters.option_type is None or option.type == filters.option_type)
    )


def is_active(option: OptionInstrument) -> bool:
    """Say whether the option's ``state`` is ``"active"``.

    Args:
        option: An option record.

    Returns:
        Whether the option is active.
    """
    return option.state == _ACTIVE


def was_asked(option: OptionInstrument, chain: ChainRef, filters: OptionFilters) -> bool:
    """Say whether ``option`` is what a search with ``filters`` asked on ``chain``.

    It must fit the filters, its chain id (in either case) equal the chain's, and its
    state be ``active``. A field the record lacks fails the check.

    Args:
        option: A search result.
        chain: The chain searched.
        filters: The filters searched with.

    Returns:
        Whether the option was asked.
    """
    return (
        fits(option, filters)
        and option.chain_id is not None
        and option.chain_id.lower() == chain.id.lower()
        and is_active(option)
    )


def matches(option: OptionInstrument, chain: ChainRef, contract: CheckedContract) -> bool:
    """Say whether ``option`` is the active contract asked on ``chain``.

    It must fit the contract, its chain id (in either case) equal the chain's, and its
    state be ``active``. A field the record lacks fails the match.

    Args:
        option: A search result.
        chain: The chain searched.
        contract: The contract asked.

    Returns:
        Whether the option matches.
    """
    return was_asked(option, chain, contract)


def tradable_options(
    state: ClientState,
    symbol: str,
    *,
    expiration_date: object = None,
    strike_price: object = None,
    option_type: object = None,
) -> Routine[list[OptionInstrument]]:
    """Read a symbol's active options, narrowed by the filters given.

    Args:
        state: The client's state.
        symbol: The symbol; trimmed and upper-cased before it is sent.
        expiration_date: A ``datetime.date`` or a ``str`` written ``YYYY-MM-DD``, or ``None``.
        strike_price: A ``Decimal``, ``str`` or integral strike, or ``None``.
        option_type: ``"call"`` or ``"put"``, or ``None``.

    Returns:
        Every option the search answers for each of the symbol's chains that fits the
        filters, is ``active`` and carries that chain's id, in chain and page order; ``[]``
        when none. Any other result is dropped.

    Raises:
        TypeError: An argument of a type its rule refuses; nothing is sent.
        ValueError: An argument its rule can't read; nothing is sent.
        UnknownSymbolError: Robinhood has no instrument for the symbol, or, for an index, no
            index record.
        NoTradableChainError: The symbol has no tradable chain, after one request.
        UnexpectedResponseError: As ``resolve_chains`` or ``search_options``.
        IncompleteResponseError: As ``resolve_chains``.
        UnreadableFieldError: A result can't be read as an option; also as ``resolve_chains``.
        RequestFailedError: A request failed; no partial list is returned.
    """
    with led_by("find_tradable_options"):
        sent = normalize_symbol(symbol)
        filters = check_filters(
            expiration_date=expiration_date, strike_price=strike_price, option_type=option_type
        )
    return (yield from search_symbol(state, sent, filters))


def search_symbol(
    state: ClientState, symbol: str, filters: OptionFilters
) -> Routine[list[OptionInstrument]]:
    """Read a symbol's active options, narrowed by filters already checked.

    Args:
        state: The client's state.
        symbol: The symbol, already trimmed and upper-cased.
        filters: The filters, as ``check_filters`` returns them.

    Returns:
        As ``tradable_options`` returns them.

    Raises:
        UnknownSymbolError: Robinhood has no instrument for the symbol, or, for an index, no
            index record.
        NoTradableChainError: The symbol has no tradable chain, after one request.
        UnexpectedResponseError: As ``resolve_chains`` or ``search_options``.
        IncompleteResponseError: As ``resolve_chains``.
        UnreadableFieldError: A result can't be read as an option; also as ``resolve_chains``.
        RequestFailedError: A request failed; no partial list is returned.
    """
    return (
        yield from _search_chains(
            state, symbol, filters, lambda option, ref: was_asked(option, ref, filters)
        )
    )


def _search_chains(
    state: ClientState,
    symbol: str,
    filters: OptionFilters,
    keep: Callable[[OptionInstrument, ChainRef], bool],
) -> Routine[list[OptionInstrument]]:
    """Read every page of each of the symbol's chains, keeping the results ``keep`` accepts.

    ``keep`` is called with each result and the chain it was searched on. Raises what
    ``search_symbol`` raises.
    """
    refs = yield from resolve_chains(state, symbol)
    kept: list[OptionInstrument] = []
    for ref in refs:
        options = yield from search_options(state, ref, filters)
        # Robinhood's answer isn't trusted to apply the filters sent: a result it should
        # have left out would otherwise come back to a caller acting on it.
        kept += [option for option in options if keep(option, ref)]
    return kept


def option_for_contract(  # noqa: PLR0913 -- the method's arguments, and its name
    state: ClientState,
    symbol: str,
    expiration_date: object,
    strike_price: object,
    option_type: object,
    *,
    method: str,
) -> Routine[FoundOption]:
    """Read the one active option of a symbol, expiration date, strike and type.

    Args:
        state: The client's state.
        symbol: The symbol; trimmed and upper-cased before it is sent.
        expiration_date: A ``datetime.date`` or a ``str`` written ``YYYY-MM-DD``.
        strike_price: A ``Decimal``, ``str`` or integral strike.
        option_type: ``"call"`` or ``"put"``.
        method: The public method called, which leads each argument refusal's message.

    Returns:
        The found option: the match as the search answered it, with its ``id`` and ``url``.

    Raises:
        TypeError: An argument of a type its rule refuses; nothing is sent.
        ValueError: An argument its rule can't read; nothing is sent.
        UnknownSymbolError: Robinhood has no instrument for the symbol, or, for an index, no
            index record.
        NoTradableChainError: The symbol has no tradable chain, after one request.
        OptionNotFoundError: No search result matches.
        AmbiguousOptionError: Several search results match.
        UnexpectedResponseError: As ``resolve_chains`` or ``search_options``.
        IncompleteResponseError: A match has no ``id`` or no ``url``; also as
            ``resolve_chains``.
        UnreadableFieldError: A search result can't be read as an option; also as
            ``resolve_chains``.
        RequestFailedError: A request failed.
    """
    with led_by(method):
        sent = normalize_symbol(symbol)
        contract = check_contract(expiration_date, strike_price, option_type)
    return (yield from find_contract(state, sent, contract))


def find_contract(
    state: ClientState, symbol: str, contract: CheckedContract
) -> Routine[FoundOption]:
    """Read the one active option of a symbol and a contract already checked.

    Args:
        state: The client's state.
        symbol: The symbol, already trimmed and upper-cased.
        contract: The contract, as ``check_contract`` returns it.

    Returns:
        As ``option_for_contract`` returns it.

    Raises:
        UnknownSymbolError: Robinhood has no instrument for the symbol, or, for an index, no
            index record.
        NoTradableChainError: The symbol has no tradable chain, after one request.
        OptionNotFoundError: No search result matches.
        AmbiguousOptionError: Several search results match.
        UnexpectedResponseError: As ``resolve_chains`` or ``search_options``.
        IncompleteResponseError: A match has no ``id`` or no ``url``; also as
            ``resolve_chains``.
        UnreadableFieldError: A search result can't be read as an option; also as
            ``resolve_chains``.
        RequestFailedError: A request failed.
    """
    matched = yield from _search_chains(
        state, symbol, contract, lambda option, ref: matches(option, ref, contract)
    )
    found: list[FoundOption] = []
    for option in matched:
        if option.id is None:
            raise IncompleteResponseError("id", subject=symbol)
        if option.url is None:
            raise IncompleteResponseError("url", subject=symbol)
        found.append(FoundOption(option, option.id, option.url))
    if not found:
        raise OptionNotFoundError(
            symbol=symbol,
            expiration_date=contract.expiration_date,
            strike_price=contract.strike_price,
            option_type=contract.option_type,
        )
    if len(found) > 1:
        raise AmbiguousOptionError(
            symbol,
            [(each.id, each.option.chain_symbol) for each in found],
            expiration_date=contract.expiration_date,
            strike_price=contract.strike_price,
            option_type=contract.option_type,
        )
    return found[0]
