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
    """Read the chains a normalized symbol's lookups search, with one instrument request.

    Args:
        state: The client's state.
        symbol: The symbol, already trimmed and upper-cased.

    Returns:
        One reference: the instrument's ``tradable_chain_id`` and the symbol, no record.

    Raises:
        UnknownSymbolError: Robinhood has no instrument for the symbol.
        NoTradableChainError: The instrument has no tradable chain; no chain request is sent.
        IncompleteResponseError: As ``instrument_for_symbol`` raises it.
    """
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
        The only reference.

    Raises:
        NoTradableChainError: There is no reference.
        AmbiguousOptionError: There is more than one, naming each chain.
    """
    if not refs:
        raise NoTradableChainError(symbol)
    if len(refs) > 1:
        raise AmbiguousOptionError(symbol, [(ref.id, ref.symbol) for ref in refs])
    return refs[0]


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
