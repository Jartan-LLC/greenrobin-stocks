"""How a symbol reaches its option chains: the resolver and the pick.

The resolver and the pick are the only routines that know how a symbol reaches its chains;
every lookup by symbol resolves its chains through them.
"""

from collections.abc import Sequence
from dataclasses import replace

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._market_data import (
    IncompleteResponseError,
    instrument_for_symbol,
    normalize_symbol,
)
from greenrobin_stocks._models.base import build
from greenrobin_stocks._options._lookups.errors import AmbiguousOptionError, NoTradableChainError
from greenrobin_stocks._options._lookups.indexes import (
    index_chains,
    is_index_symbol,
    listed_chains,
)
from greenrobin_stocks._options._lookups.models import ChainRef, OptionChain
from greenrobin_stocks._options._lookups.urls import OPTION_CHAINS
from greenrobin_stocks._request import UnexpectedResponseError, request


def resolve_chains(state: ClientState, symbol: str) -> Routine[list[ChainRef]]:
    """Read every chain a normalized symbol's searches read; ``resolve_chain`` picks one.

    A stock takes one instrument request. SPX, NDX, VIX, RUT and XSP take their
    ``indexes/`` record, then one chain read per listed chain, and no instrument request;
    every listed chain is built.

    Args:
        state: The client's state.
        symbol: The symbol, already trimmed and upper-cased.

    Returns:
        For a stock, one reference: the instrument's ``tradable_chain_id`` and the symbol,
        no record. For an index, one reference per listed chain, in listed order, each
        with the chain's symbol and record.

    Raises:
        UnknownSymbolError: Robinhood has no instrument, or no index record, for the symbol.
        NoTradableChainError: The instrument or index record has no tradable chain; no
            chain request is sent.
        UnexpectedResponseError: As ``instrument_for_symbol`` or ``index_chains`` raises it.
        IncompleteResponseError: As ``index_chains`` raises it.
        UnreadableFieldError: The instrument can't be read; also as ``index_chains``
            raises it.
    """
    if is_index_symbol(symbol):
        return (yield from index_chains(state, symbol))
    instrument = yield from instrument_for_symbol(state, symbol)
    if instrument.tradable_chain_id is None:
        raise NoTradableChainError(symbol)
    return [ChainRef(instrument.tradable_chain_id, symbol)]


def pick_chain(symbol: str, refs: Sequence[ChainRef]) -> ChainRef:
    """Pick the one chain ``get_chains`` reads among a symbol's chain references.

    Args:
        symbol: The symbol, as sent.
        refs: The references of the symbol's chains.

    Returns:
        The only reference; else the one reference whose chain symbol is ``symbol``.

    Raises:
        NoTradableChainError: There is no reference.
        AmbiguousOptionError: There are several and not exactly one carries ``symbol``,
            naming each chain.
    """
    if not refs:
        raise NoTradableChainError(symbol)
    if len(refs) == 1:
        return refs[0]
    own = [ref for ref in refs if ref.symbol == symbol]
    if len(own) == 1:
        return own[0]
    raise AmbiguousOptionError(symbol, [(ref.id, ref.symbol) for ref in refs])


def resolve_chain(state: ClientState, symbol: str) -> Routine[ChainRef]:
    """Read the one chain a normalized symbol's chain lookups read: the pick among its chains.

    A stock takes one instrument request, as ``resolve_chains`` reads it. An index takes its
    record and every listed chain, as ``listed_chains`` reads them; the pick compares each
    chain's ``symbol`` as received, and only the picked chain is built, so another listed
    chain a field can't read doesn't stop the lookup.

    Args:
        state: The client's state.
        symbol: The symbol, already trimmed and upper-cased.

    Returns:
        The picked reference: for a stock, no record; for an index, with the chain.

    Raises:
        UnknownSymbolError: Robinhood has no instrument, or no index record, for the symbol.
        NoTradableChainError: The instrument or index record has no tradable chain; no
            chain request is sent.
        AmbiguousOptionError: An index lists several chains and not exactly one carries the
            symbol, naming each chain.
        UnexpectedResponseError: As ``instrument_for_symbol`` or ``listed_chains`` raises it.
        IncompleteResponseError: As ``listed_chains`` raises it.
        UnreadableFieldError: The instrument or the picked chain can't be read; also as
            ``listed_chains`` raises it.
    """
    if not is_index_symbol(symbol):
        refs = yield from resolve_chains(state, symbol)
        return pick_chain(symbol, refs)
    listed = yield from listed_chains(state, symbol)
    picked = pick_chain(symbol, [ref for ref, _ in listed])
    record = next(record for ref, record in listed if ref is picked)
    return replace(picked, record=build(OptionChain, record))


def chain_for_symbol(state: ClientState, symbol: str) -> Routine[OptionChain]:
    """Read a symbol's option chain: the instrument, then the chain, two requests for a stock.

    Args:
        state: The client's state.
        symbol: The symbol; trimmed and upper-cased before it is sent.

    Returns:
        The chain.

    Raises:
        TypeError: ``symbol`` isn't a ``str``; nothing is sent.
        ValueError: ``symbol`` is empty after trimming; nothing is sent.
        UnknownSymbolError: Robinhood has no instrument for the symbol.
        NoTradableChainError: The symbol has no tradable chain, after one request.
        UnexpectedResponseError: The chain answer is the record of another chain; also as
            ``resolve_chain`` raises it.
        IncompleteResponseError: The chain has no ``id``; also as ``resolve_chain``
            raises it.
        UnreadableFieldError: The chain answer isn't an object, or a field can't be read;
            also as ``resolve_chain`` raises it.
        AmbiguousOptionError: As ``resolve_chain`` raises it.
    """
    sent = normalize_symbol(symbol)
    ref = yield from resolve_chain(state, sent)
    if ref.record is not None:
        return ref.record
    url = OPTION_CHAINS + ref.id + "/"
    answer = yield from request(state, "GET", url)
    chain = build(OptionChain, answer)
    if chain.id is None:
        raise IncompleteResponseError("id", subject=sent)
    if chain.id.lower() != ref.id.lower():
        raise UnexpectedResponseError(
            method="GET", url=url, body=answer, detail="the record of another chain"
        )
    return chain


def chain_id_for_symbol(state: ClientState, symbol: str) -> Routine[str]:
    """Read a symbol's option chain id, with one instrument request for a stock.

    Args:
        state: The client's state.
        symbol: The symbol; trimmed and upper-cased before it is sent.

    Returns:
        The chain id.

    Raises:
        TypeError: ``symbol`` isn't a ``str``; nothing is sent.
        ValueError: ``symbol`` is empty after trimming; nothing is sent.
        UnknownSymbolError: Robinhood has no instrument for the symbol.
        NoTradableChainError: The symbol has no tradable chain.
        AmbiguousOptionError: As ``resolve_chain`` raises it.
        UnexpectedResponseError: As ``resolve_chain`` raises it.
        IncompleteResponseError: As ``resolve_chain`` raises it.
        UnreadableFieldError: As ``resolve_chain`` raises it.
    """
    sent = normalize_symbol(symbol)
    ref = yield from resolve_chain(state, sent)
    return ref.id


def group_id_for_symbol(state: ClientState, symbol: str) -> Routine[str]:
    """Read the id of the first underlying instrument of a symbol's chain.

    Args:
        state: The client's state.
        symbol: The symbol; trimmed and upper-cased before it is sent.

    Returns:
        The first underlying instrument's ``id``.

    Raises:
        IncompleteResponseError: The chain has no underlying instruments, or the first has
            no ``id``; also as ``chain_for_symbol`` raises it.
        UnexpectedResponseError: As ``chain_for_symbol`` raises it.
    """
    sent = normalize_symbol(symbol)
    chain = yield from chain_for_symbol(state, sent)
    underlying = chain.underlying_instruments
    if not underlying or underlying[0].id is None:
        raise IncompleteResponseError("underlying_instruments", subject=sent)
    return underlying[0].id
