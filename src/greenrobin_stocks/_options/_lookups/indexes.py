"""How an index symbol reaches its option chains: its ``indexes/`` record, then each chain.

SPX, NDX, VIX, RUT and XSP are not stock instruments: each has an index record listing the
ids of its tradable chains, and each listed chain is read by id. Exactly those symbols
take this path; any other symbol, ``SPXW`` included, never causes an ``indexes/`` request.

This module imports its sibling modules directly, not the ``_lookups`` package: the
package imports the resolver's module, which imports this one.
"""

from collections.abc import Mapping
from dataclasses import replace
from typing import Final, cast

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._market_data import (
    IncompleteResponseError,
    UnknownSymbolError,
    check_instrument_id,
    normalize_symbol,
)
from greenrobin_stocks._models.base import Model, build, converted_field, text_field
from greenrobin_stocks._options._lookups.errors import NoTradableChainError
from greenrobin_stocks._options._lookups.models import ChainRef, OptionChain
from greenrobin_stocks._options._lookups.urls import INDEXES, OPTION_CHAINS
from greenrobin_stocks._request import UnexpectedResponseError, paginate

INDEX_SYMBOLS: Final = ("SPX", "NDX", "VIX", "RUT", "XSP")


def is_index_symbol(symbol: str) -> bool:
    """Say whether ``symbol``, already trimmed and upper-cased, is an index symbol.

    Args:
        symbol: The symbol as it is sent.

    Returns:
        Whether it is SPX, NDX, VIX, RUT or XSP. Nothing is sent.
    """
    return symbol in INDEX_SYMBOLS


def read_chain_ids(value: object) -> list[str]:
    """Read ``tradable_chain_ids``: a list of chain ids, each kept as Robinhood wrote it.

    Args:
        value: The field's value, present.

    Returns:
        The ids, in listed order.

    Raises:
        TypeError: ``value`` isn't a list, or an item isn't a ``str``.
        ValueError: An item isn't an id.
    """
    if not isinstance(value, list):
        msg = "expected a list of chain ids"
        raise TypeError(msg)
    items = cast("list[object]", value)
    for item in items:
        check_instrument_id(item, argument="tradable_chain_ids")
    return cast("list[str]", items)


class IndexRecord(Model):
    """The ``indexes/`` record of one index: the ids of its tradable option chains.

    Attributes:
        symbol: The index's symbol.
        tradable_chain_ids: The ids of the chains its options trade on, in listed order.
    """

    symbol: str | None = text_field()
    tradable_chain_ids: list[str] | None = converted_field(read_chain_ids)


def index_chain_ids(state: ClientState, symbol: str) -> Routine[list[str]]:
    """Read an index's tradable chain ids from its record, with one ``indexes/`` request.

    Args:
        state: The client's state.
        symbol: SPX, NDX, VIX, RUT or XSP; trimmed and upper-cased before it is sent.

    Returns:
        The listed ids as Robinhood wrote them, in listed order, an id listed again (in
        any case) kept once.

    Raises:
        TypeError: ``symbol`` isn't a ``str``; nothing is sent.
        ValueError: ``symbol`` is blank or isn't an index symbol; nothing is sent.
        UnknownSymbolError: Robinhood has no record for the index.
        UnexpectedResponseError: The answer isn't a page of results; or it holds more than
            one record, an item that isn't an object, or the record of another index, its
            ``body`` then the records read and its ``status`` ``None``.
        NoTradableChainError: The record lists no chain.
        UnreadableFieldError: ``tradable_chain_ids`` isn't a list of ids.
        RequestFailedError: The request failed.
    """
    asked = normalize_symbol(symbol)
    if not is_index_symbol(asked):
        msg = f"symbol must be one of {', '.join(INDEX_SYMBOLS)}, got {symbol!r}"
        raise ValueError(msg)
    results = yield from paginate(state, INDEXES, params={"symbol": asked})
    if not results:
        raise UnknownSymbolError(asked)
    if len(results) > 1:
        raise _unexpected(INDEXES, results, "more than one index record")
    item = results[0]
    if not isinstance(item, Mapping):
        raise _unexpected(INDEXES, results, "a result isn't an object")
    record = build(IndexRecord, item)
    # The record is another index's: its chains would give another index's options.
    if record.symbol is not None and record.symbol.strip().upper() != asked:
        raise _unexpected(INDEXES, results, "the record of another index")
    if not record.tradable_chain_ids:
        raise NoTradableChainError(asked)
    distinct: dict[str, str] = {}
    for chain_id in record.tradable_chain_ids:
        distinct.setdefault(chain_id.lower(), chain_id)
    return list(distinct.values())


def listed_chains(
    state: ClientState, symbol: str
) -> Routine[list[tuple[ChainRef, Mapping[str, object]]]]:
    """Read an index's listed chains unbuilt: its record, then one ``options/chains/`` read per id.

    Of each chain only ``symbol`` is read, as ``OptionChain`` reads it, so the caller builds
    only the chains it keeps.

    Args:
        state: The client's state.
        symbol: SPX, NDX, VIX, RUT or XSP; trimmed and upper-cased before it is sent.

    Returns:
        For each listed chain, in listed order, a reference holding the id as listed and the
        chain's symbol, no record, and the chain's record as received.

    Raises:
        UnexpectedResponseError: A listed chain's answer isn't a page of results, or
            doesn't hold exactly one chain of that id, its ``body`` then the page's records;
            no later chain is read. Also as ``index_chain_ids`` raises it.
        IncompleteResponseError: A listed chain has no ``symbol``; no later chain is read.
        UnreadableFieldError: A listed chain's ``symbol`` isn't a string; no later chain is
            read. Also as ``index_chain_ids`` raises it.
        TypeError: As ``index_chain_ids`` raises it.
        ValueError: As ``index_chain_ids`` raises it.
        UnknownSymbolError: As ``index_chain_ids`` raises it.
        NoTradableChainError: As ``index_chain_ids`` raises it.
        RequestFailedError: A request failed.
    """
    asked = normalize_symbol(symbol)
    chain_ids = yield from index_chain_ids(state, asked)
    listed: list[tuple[ChainRef, Mapping[str, object]]] = []
    for chain_id in chain_ids:
        items = yield from paginate(state, OPTION_CHAINS, params={"ids": chain_id})
        found = [item for item in items if _is_chain(item, chain_id)]
        if len(found) != 1:
            raise _unexpected(OPTION_CHAINS, items, "no single chain of the listed id")
        record = cast("Mapping[str, object]", found[0])
        chain_symbol = _chain_symbol(record, subject=f"{asked} chain {chain_id}")
        listed.append((ChainRef(chain_id, chain_symbol), record))
    return listed


def index_chains(state: ClientState, symbol: str) -> Routine[list[ChainRef]]:
    """Read an index's listed chains, as ``listed_chains`` reads them, and build each one.

    Args:
        state: The client's state.
        symbol: SPX, NDX, VIX, RUT or XSP; trimmed and upper-cased before it is sent.

    Returns:
        A reference to each listed chain, in listed order: the id as listed, the chain's
        symbol and the chain.

    Raises:
        UnreadableFieldError: A chain can't be read, once every chain is read; also as
            ``listed_chains`` raises it.
        UnexpectedResponseError: As ``listed_chains`` raises it.
        IncompleteResponseError: As ``listed_chains`` raises it.
        TypeError: As ``listed_chains`` raises it.
        ValueError: As ``listed_chains`` raises it.
        UnknownSymbolError: As ``listed_chains`` raises it.
        NoTradableChainError: As ``listed_chains`` raises it.
        RequestFailedError: A request failed.
    """
    listed = yield from listed_chains(state, symbol)
    return [replace(ref, record=build(OptionChain, record)) for ref, record in listed]


def _chain_symbol(record: Mapping[str, object], subject: str) -> str:
    """Read a listed chain's ``symbol``, refusing one that isn't a string as ``OptionChain`` does.

    Raises:
        IncompleteResponseError: ``symbol`` is absent, ``null`` or ``""``.
        UnreadableFieldError: ``symbol`` isn't a string. The whole chain is built to raise
            the model's error, so it names the first field the model can't read, which may
            be one read before ``symbol``.
    """
    symbol = record.get("symbol")
    if symbol is not None and not isinstance(symbol, str):
        # Building the chain borrows the model's own error and message.
        symbol = build(OptionChain, record).symbol
    if not symbol:
        raise IncompleteResponseError("symbol", subject=subject)
    return symbol


def _is_chain(item: object, chain_id: str) -> bool:
    """Say whether ``item`` is a record whose ``id`` is ``chain_id``, in either case."""
    if not isinstance(item, Mapping):
        return False
    found = cast("Mapping[str, object]", item).get("id")
    return isinstance(found, str) and found.lower() == chain_id.lower()


def _unexpected(url: str, records: object, detail: str) -> UnexpectedResponseError:
    """The refusal of a page of records that isn't the one record asked for."""
    return UnexpectedResponseError(method="GET", url=url, body=records, detail=detail)
