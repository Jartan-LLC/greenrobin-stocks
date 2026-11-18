"""How a symbol reaches its option chains: the chain reference, the resolver and the pick.

The resolver and the pick are the only routines that know how a symbol reaches its chains;
every lookup goes through them.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._market_data import (
    IncompleteResponseError,
    instrument_for_symbol,
    normalize_symbol,
)
from greenrobin_stocks._models.base import build
from greenrobin_stocks._options._lookups.errors import AmbiguousOptionError, NoTradableChainError
from greenrobin_stocks._options._lookups.indexes import index_chains, is_index_symbol
from greenrobin_stocks._options._lookups.models import OptionChain
from greenrobin_stocks._options._lookups.urls import OPTION_CHAINS
from greenrobin_stocks._request import request


@dataclass(frozen=True)
class ChainRef:
    """One chain a lookup searches.

    Attributes:
        id: The chain's id.
        symbol: The chain's symbol: for a stock, the stock's symbol.
        record: The chain record, when the resolver has already read it.
    """

    id: str
    symbol: str
    record: OptionChain | None = None


def resolve_chains(state: ClientState, symbol: str) -> Routine[list[ChainRef]]:
    """Read the chains a normalized symbol's lookups search.

    A stock takes one instrument request. SPX, NDX, VIX, RUT and XSP take their
    ``indexes/`` record, then one chain read per listed chain, and no instrument request.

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
        IncompleteResponseError: As ``instrument_for_symbol`` or ``index_chains`` raises it.
    """
    if is_index_symbol(symbol):
        listed = yield from index_chains(state, symbol)
        return [ChainRef(chain_id, chain_symbol, chain) for chain_id, chain_symbol, chain in listed]
    instrument = yield from instrument_for_symbol(state, symbol)
    if instrument.tradable_chain_id is None:
        raise NoTradableChainError(symbol)
    return [ChainRef(instrument.tradable_chain_id, symbol)]


def pick_chain(symbol: str, refs: Sequence[ChainRef]) -> ChainRef:
    """Pick the one chain ``get_chains`` reads among the resolver's references.

    Args:
        symbol: The symbol, as sent.
        refs: The resolver's references.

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
        IncompleteResponseError: The chain answer isn't a record with an ``id``.
    """
    sent = normalize_symbol(symbol)
    refs = yield from resolve_chains(state, sent)
    ref = pick_chain(sent, refs)
    if ref.record is not None:
        return ref.record
    answer = yield from request(state, "GET", OPTION_CHAINS + ref.id + "/")
    if not isinstance(answer, Mapping):
        raise IncompleteResponseError("id", subject=sent)
    chain = build(OptionChain, answer)
    if chain.id is None:
        raise IncompleteResponseError("id", subject=sent)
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
        IncompleteResponseError: As ``instrument_for_symbol`` raises it.
    """
    sent = normalize_symbol(symbol)
    refs = yield from resolve_chains(state, sent)
    return pick_chain(sent, refs).id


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
    """
    sent = normalize_symbol(symbol)
    chain = yield from chain_for_symbol(state, sent)
    underlying = chain.underlying_instruments
    if not underlying or underlying[0].id is None:
        raise IncompleteResponseError("underlying_instruments", subject=sent)
    return underlying[0].id
