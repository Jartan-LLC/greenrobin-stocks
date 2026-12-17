"""The scripted ``rh`` that exceptions' and streams' docstring examples call.

An exported exception or stream shows what a caller reads from it in a ``>>>`` example that
catches it from a call on ``rh``, the name the docs give a client. For a doctest whose
name ends in a class name with an entry in ``SCRIPTS``, the root ``conftest.py`` gives the
doctest ``rh``: a logged-in ``Client`` on the suite mock, with a ``FakeClock`` and a
``ScriptedStream``, after the entry has registered the replies the example's calls read.
Every value is synthetic, in the shapes the area's own tests answer with.

A doctest whose class has no entry gets no ``rh``, so an example that calls it without a
script fails; this module's own docstring has none:

    >>> "rh" in globals()
    False

Who rewrites a class's example adds or edits only that class's entry.
"""

import contextlib
from collections.abc import Callable, Generator

import httpx2

from greenrobin_stocks import Client
from tests.accounts.records.support import answer_listing, marked
from tests.conftest import HttpMock
from tests.documents.watchlists.support import (
    AAPL_ID,
    LIST_1,
    LIST_2,
    instrument_item,
    option_watchlist,
    register_items,
    register_lists,
    register_quotes,
    watchlist,
)
from tests.futures.fixtures.futures_payloads import (
    ACCOUNTS_URL,
    CONTRACT_BY_SYMBOL_URL,
    SECOND_ACCOUNT_ID,
    account,
    page,
)
from tests.harness import FakeClock, ScriptedStream, build_client
from tests.market_data.company.fixtures import answer_instrument, instrument_page
from tests.market_data.markets.fixtures import MARKETS, markets_page
from tests.streaming import messages
from tests.support import edited

Script = Callable[[HttpMock, FakeClock, ScriptedStream], None]


def _listing_marking_none(http: HttpMock, _clock: FakeClock, _stream: ScriptedStream) -> None:
    answer_listing(http, marked(False, False, False))


def _two_futures_accounts(http: HttpMock, _clock: FakeClock, _stream: ScriptedStream) -> None:
    http.get(ACCOUNTS_URL, json=page(account(), account(id=SECOND_ACCOUNT_ID)))


def _no_futures_account(http: HttpMock, _clock: FakeClock, _stream: ScriptedStream) -> None:
    http.get(ACCOUNTS_URL, json=page())


def _no_list_named_tech(http: HttpMock, _clock: FakeClock, _stream: ScriptedStream) -> None:
    register_lists(http, [watchlist(LIST_1, "Growth")])


def _two_lists_named_tech(http: HttpMock, _clock: FakeClock, _stream: ScriptedStream) -> None:
    register_lists(http, [watchlist(LIST_1, "Tech"), watchlist(LIST_2, "Tech")])


def _an_options_list_and_a_stocks_list(
    http: HttpMock, _clock: FakeClock, _stream: ScriptedStream
) -> None:
    register_lists(http, [option_watchlist(LIST_1, "Opts"), watchlist(LIST_2, "Tech")])


def _an_unknown_symbol_for_a_list(
    http: HttpMock, _clock: FakeClock, _stream: ScriptedStream
) -> None:
    register_lists(http, [watchlist(LIST_1, "Tech")])
    register_quotes(http, ["ZZZZ"], [None])


def _a_list_not_holding_tsla(http: HttpMock, _clock: FakeClock, _stream: ScriptedStream) -> None:
    register_lists(http, [watchlist(LIST_1, "Tech")])
    register_items(http, LIST_1, [instrument_item("AAPL", AAPL_ID)])


def _no_contract_by_symbol(http: HttpMock, _clock: FakeClock, _stream: ScriptedStream) -> None:
    http.get(CONTRACT_BY_SYMBOL_URL, json={"result": None})


def _no_instrument(http: HttpMock, _clock: FakeClock, _stream: ScriptedStream) -> None:
    answer_instrument(http, "ZZZZ")


def _a_nameless_instrument(http: HttpMock, _clock: FakeClock, _stream: ScriptedStream) -> None:
    answer = instrument_page("AAPL")
    answer["results"] = [edited(answer["results"][0], simple_name=None, name=None)]
    answer_instrument(http, "AAPL", json=answer)


def _the_markets_list(http: HttpMock, _clock: FakeClock, _stream: ScriptedStream) -> None:
    http.get(MARKETS, query={}, json=markets_page())


def _two_unknown_quote_symbols(http: HttpMock, _clock: FakeClock, _stream: ScriptedStream) -> None:
    symbols = ("ZZZZ", "YYYY")
    http.get(
        messages.QUOTES_URL,
        query={"symbols": ",".join(symbols)},
        json=messages.quotes_answer(symbols, unknown=symbols),
    )


def _an_opened_stream(http: HttpMock, stream: ScriptedStream) -> None:
    """Answer the lookup and the token read for ``AAPL``, and script the handshake."""
    http.get(messages.QUOTES_URL, query={"symbols": "AAPL"}, json=messages.quotes_answer(("AAPL",)))
    http.get(messages.TOKEN_URL, json=messages.token_answer())
    stream.text(*messages.HANDSHAKE)


def _a_stream_robinhood_closes(http: HttpMock, _clock: FakeClock, stream: ScriptedStream) -> None:
    _an_opened_stream(http, stream)
    stream.close(1011, "synthetic")


def _a_silent_stream(http: HttpMock, _clock: FakeClock, stream: ScriptedStream) -> None:
    # The fake clock ends each wait at once, so the silence bound passes without a real wait.
    _an_opened_stream(http, stream)


SCRIPTS: dict[str, Script] = {
    "DefaultAccountError": _listing_marking_none,
    "MultipleProductAccountsError": _two_futures_accounts,
    "NoContractAccountError": _no_futures_account,
    "UnknownWatchlistError": _no_list_named_tech,
    "AmbiguousWatchlistError": _two_lists_named_tech,
    "WatchlistKindError": _an_options_list_and_a_stocks_list,
    "UnknownSymbolsError": _an_unknown_symbol_for_a_list,
    "SymbolsNotInWatchlistError": _a_list_not_holding_tsla,
    "UnknownContractError": _no_contract_by_symbol,
    "UnknownSymbolError": _no_instrument,
    "IncompleteResponseError": _a_nameless_instrument,
    "UnknownMarketError": _the_markets_list,
    "UnknownQuoteSymbolsError": _two_unknown_quote_symbols,
    "QuoteStreamEndedError": _a_stream_robinhood_closes,
    "QuoteStreamTimeoutError": _a_silent_stream,
}
"""Each documented class's script, by the class's name."""


@contextlib.contextmanager
def scripted_rh(name: str, http: HttpMock) -> Generator[Client | None, None, None]:
    """Give a logged-in ``Client`` answering on ``http`` with ``name``'s script, if it has one.

    Args:
        name: A class's name, the ``SCRIPTS`` key.
        http: The suite mock the client sends to.

    Yields:
        The client, whose httpx2 client is closed afterwards; ``None`` when ``name`` has no
        script.
    """
    script = SCRIPTS.get(name)
    if script is None:
        yield None
        return
    clock, stream = FakeClock(), ScriptedStream()
    script(http, clock, stream)
    rh = build_client(Client, handler=http.handle, clock=clock, stream=stream)
    try:
        yield rh
    finally:
        # The client leaves an httpx2 client it was given open.
        owned = rh._state.http
        assert isinstance(owned, httpx2.Client)
        owned.close()
