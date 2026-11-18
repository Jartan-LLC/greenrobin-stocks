"""Synthetic index payloads for the index order tests, and the copies they are built from.

No committed fixture holds an index record, an index chain, an index option or an index
order, so these builders make them in the committed shapes with made-up values only: an
``indexes/`` page wrapping one record with ``symbol`` and ``tradable_chain_ids``; chain
pages of ``get_chains/002.json``'s shape; option search pages of
``find_tradable_options/003.json``'s shape and by-id records of
``get_option_instrument_data_by_id/001.json``'s, with made-up ids, URLs, strikes,
``chain_id``, ``chain_symbol`` and ticks; the account listing of
``load_account_profile/001.json`` with its scrubbed number replaced by a synthetic number per
account in every string it appears in; and the order answer of
``get_option_order_info/001.json``. The copies under ``fixtures/`` are byte for byte those of
``specs/public-release/fixtures/`` but for those account numbers. Each loader parses its file
afresh, so a case that edits its copy never changes another case's. URLs are written here as
literals, not read from the code under test.
"""

import json
import re
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, TypeAlias, cast

from greenrobin_stocks._accounts._selection.operations import LISTING_PARAMS
from tests.conftest import UUID, HttpMock

FIXTURES = Path(__file__).parent / "fixtures"

API = "https://api.robinhood.com"
INDEXES = f"{API}/indexes/"
OPTION_CHAINS = f"{API}/options/chains/"
OPTION_INSTRUMENTS = f"{API}/options/instruments/"
INSTRUMENTS = f"{API}/instruments/"
ORDERS_URL = "https://api.robinhood.com/options/orders/"
ACCOUNTS_URL = f"{API}/accounts/"

INDEX_SYMBOLS = ("SPX", "NDX", "VIX", "RUT", "XSP")

# The listed accounts' numbers, in listed order; the first is the marked default.
DEFAULT, SECOND, THIRD = NUMBERS = ("900000001", "900000002", "900000003")
ACCOUNT_URLS = tuple(f"{ACCOUNTS_URL}{number}/" for number in NUMBERS)

EXPIRATION = "2026-01-02"

_NAMESPACE = uuid.UUID("0b6d1c3e-5a4f-4e2d-9c8b-7a6f5e4d3c2b")


def synthetic_id(name: str) -> str:
    """A made-up id, the same for the same ``name``."""
    return str(uuid.uuid5(_NAMESPACE, name))


def exactly(text: str) -> str:
    """A ``pytest.raises`` pattern matching exactly ``text``."""
    return f"^{re.escape(text)}$"


def _read(relative: str) -> Any:
    return json.loads((FIXTURES / relative).read_text(encoding="utf-8"))


# Chains: one per index, and SPX's daily chain beside its own.
CHAINS = {symbol: synthetic_id(f"{symbol} chain") for symbol in INDEX_SYMBOLS}
SPX_CHAIN = CHAINS["SPX"]
SPXW_CHAIN = synthetic_id("SPXW chain")
XSP_CHAIN = CHAINS["XSP"]
AAPL_CHAIN = synthetic_id("AAPL chain")

# Ticks: the committed option's, tick option A's two bands and tick option B's cent band.
COMMITTED_TICKS = {"above_tick": "0.05", "below_tick": "0.05", "cutoff_price": "1.55"}
TICKS_A = {"above_tick": "0.10", "below_tick": "0.05", "cutoff_price": "3.00"}
TICKS_B = {"above_tick": "0.05", "below_tick": "0.01", "cutoff_price": "3.00"}


@dataclass(frozen=True)
class Option:
    """One synthetic option: its contract, its chain and its ticks."""

    name: str
    chain_id: str
    chain_symbol: str
    strike: str
    option_type: str = "call"
    ticks: dict[str, str] = field(default_factory=lambda: dict(COMMITTED_TICKS))

    @property
    def id(self) -> str:
        """Its made-up id."""
        return synthetic_id(self.name)

    @property
    def url(self) -> str:
        """Its instrument URL."""
        return f"{OPTION_INSTRUMENTS}{self.id}/"


XSP_CALL = Option("XSP call 600", XSP_CHAIN, "XSP", "600")
SPXW_CALL = Option("SPXW call 6000", SPXW_CHAIN, "SPXW", "6000")
SPXW_CALL_2 = Option("SPXW call 6050", SPXW_CHAIN, "SPXW", "6050")
AAPL_CALL = Option("AAPL call 200", AAPL_CHAIN, "AAPL", "200")
TICK_A = Option("XSP call 610, tick A", XSP_CHAIN, "XSP", "610", ticks=TICKS_A)
TICK_B = Option("XSP call 620, tick B", XSP_CHAIN, "XSP", "620", ticks=TICKS_B)


def index_option(symbol: str) -> Option:
    """A call on ``symbol``'s own chain, for the cases run over every index."""
    return Option(f"{symbol} call 1000", CHAINS[symbol], symbol, "1000")


def _option_fields(option: Option) -> dict[str, Any]:
    return {
        "id": option.id,
        "url": option.url,
        "chain_id": option.chain_id,
        "chain_symbol": option.chain_symbol,
        "expiration_date": EXPIRATION,
        "strike_price": option.strike,
        "type": option.option_type,
        "min_ticks": dict(option.ticks),
    }


def search_record(option: Option) -> dict[str, Any]:
    """``option`` as a search result, in the committed search result's shape."""
    record = _read("find_tradable_options/003.json")["results"][0]
    record.update(_option_fields(option))
    return record


def by_id_record(option: Option, **changes: Any) -> dict[str, Any]:
    """``option`` read by id, in the committed by-id record's shape, then ``changes``."""
    record = _read("get_option_instrument_data_by_id/001.json")
    record.update(_option_fields(option))
    record.update(changes)
    return record


def page(*records: Any) -> dict[str, Any]:
    """A one-page answer holding ``records``."""
    return {"next": None, "previous": None, "results": list(records)}


def search_page(*options: Option) -> dict[str, Any]:
    """A search page holding ``options``."""
    return page(*(search_record(option) for option in options))


def index_page(symbol: str, chain_ids: list[str], **overrides: Any) -> dict[str, Any]:
    """The ``indexes/?symbol=`` page holding one record listing ``chain_ids``, then ``overrides``."""
    record: dict[str, Any] = {
        "id": synthetic_id(f"{symbol} index"),
        "symbol": symbol,
        "tradable_chain_ids": list(chain_ids),
    }
    record.update(overrides)
    return page(record)


def chain_page(chain_id: str, symbol: str) -> dict[str, Any]:
    """The ``options/chains/?ids=`` page holding one chain of the committed chain's shape."""
    record = _read("get_chains/002.json")
    record.update(id=chain_id, symbol=symbol)
    return page(record)


def order_answer() -> dict[str, Any]:
    """The committed order record, the answer to a placement."""
    return _read("get_option_order_info/001.json")


def entries() -> list[dict[str, Any]]:
    """The copied listing's three entries, the first marked as the default."""
    return _read("accounts.json")["results"]


def account_record(number: str) -> dict[str, Any]:
    """The copied listing's entry for ``number``."""
    return next(entry for entry in entries() if entry["account_number"] == number)


# Replies


def search_query(option: Option, chain_id: str, chain_symbol: str) -> dict[str, str]:
    """The query one chain's search sends for ``option``'s contract."""
    return {
        "chain_id": chain_id,
        "chain_symbol": chain_symbol,
        "state": "active",
        "expiration_dates": EXPIRATION,
        "strike_price": option.strike,
        "type": option.option_type,
    }


def answer_index(http: HttpMock, symbol: str, chain_ids: list[str], **reply: Any) -> None:
    """Answer ``indexes/?symbol=<symbol>``, by default with a record listing ``chain_ids``."""
    http.get(
        INDEXES, query={"symbol": symbol}, **(reply or {"json": index_page(symbol, chain_ids)})
    )


def answer_chains(http: HttpMock, index: str, chains: list[tuple[str, str]]) -> None:
    """Answer ``index``'s record listing ``chains`` (id, symbol), and each chain's read."""
    answer_index(http, index, [chain_id for chain_id, _ in chains])
    for chain_id, symbol in chains:
        http.get(OPTION_CHAINS, query={"ids": chain_id}, json=chain_page(chain_id, symbol))


def answer_search(
    http: HttpMock, asked: Option, chain_id: str, chain_symbol: str, *found: Option
) -> None:
    """Answer one chain's search for ``asked``'s contract with a page of ``found``."""
    query = search_query(asked, chain_id, chain_symbol)
    http.get(OPTION_INSTRUMENTS, query=query, json=search_page(*found))


def answer_one_chain(http: HttpMock, option: Option) -> None:
    """Answer ``option``'s lookup by contract on its index's one chain: record, chain, search."""
    answer_chains(http, option.chain_symbol, [(option.chain_id, option.chain_symbol)])
    answer_search(http, option, option.chain_id, option.chain_symbol, option)


TWO_CHAINS = [(SPX_CHAIN, "SPX"), (SPXW_CHAIN, "SPXW")]


def answer_two_chains(http: HttpMock, asked: Option, in_spx: bool, in_spxw: bool) -> None:
    """Answer two-chain SPX's lookup of ``asked``: each chain's search matching as told."""
    answer_chains(http, "SPX", TWO_CHAINS)
    spx_match = Option(asked.name + " on SPX", SPX_CHAIN, "SPX", asked.strike, asked.option_type)
    spxw_match = Option(
        asked.name + " on SPXW", SPXW_CHAIN, "SPXW", asked.strike, asked.option_type
    )
    answer_search(http, asked, SPX_CHAIN, "SPX", *((spx_match,) if in_spx else ()))
    answer_search(http, asked, SPXW_CHAIN, "SPXW", *((spxw_match,) if in_spxw else ()))


def answer_by_id(http: HttpMock, option: Option, **reply: Any) -> None:
    """Answer ``option``'s by-id read, by default with its record."""
    http.get(option.url, query={}, **(reply or {"json": by_id_record(option)}))


def answer_listing(http: HttpMock) -> None:
    """Answer the account listing, the marked default listed last."""
    first, *rest = entries()
    http.get(ACCOUNTS_URL, query=LISTING_PARAMS, json=page(*rest, first))


def answer_account(http: HttpMock, number: str) -> None:
    """Answer the read of one account with its listed entry."""
    http.get(f"{ACCOUNTS_URL}{number}/", query={}, json=account_record(number))


def answer_post(http: HttpMock, number: str | None = None, **reply: Any) -> None:
    """Answer the order POST, by default with the committed order record."""
    query = {} if number is None else {"account_numbers": number}
    http.post(ORDERS_URL, query=query, **(reply or {"json": order_answer()}))


def answer_placement(http: HttpMock, number: str | None = None) -> None:
    """Answer the account stage and the POST: the listing, or the given account's read."""
    if number is None:
        answer_listing(http)
    else:
        answer_account(http, number)
    answer_post(http, number)


# Request records

# One request as (method, URL without its query, query parameters, decoded JSON body or None).
Sent: TypeAlias = tuple[str, str, dict[str, str], Any]


def _without_ref_id(body: Any) -> Any:
    if isinstance(body, dict):
        fields = cast("dict[str, Any]", body)
        if "ref_id" in fields:
            assert UUID.match(str(fields.pop("ref_id")))
        return fields
    return body


def requests(http: HttpMock) -> list[Sent]:
    """Every request the mock received, in order, each ``ref_id`` checked and left out."""
    found: list[Sent] = []
    for call in http.calls:
        body: Any = json.loads(call.request.content) if call.request.content else None
        found.append(
            (
                call.request.method,
                str(call.request.url.copy_with(query=None)),
                dict(call.request.url.params),
                _without_ref_id(body),
            )
        )
    return found


def index_read(symbol: str) -> Sent:
    """The index record read of ``symbol``."""
    return ("GET", INDEXES, {"symbol": symbol}, None)


def chain_read(chain_id: str) -> Sent:
    """The read of one listed chain."""
    return ("GET", OPTION_CHAINS, {"ids": chain_id}, None)


def search(asked: Option, chain_id: str, chain_symbol: str) -> Sent:
    """One chain's search for ``asked``'s contract."""
    return ("GET", OPTION_INSTRUMENTS, search_query(asked, chain_id, chain_symbol), None)


def by_id_read(option: Option) -> Sent:
    """``option``'s by-id read."""
    return ("GET", option.url, {}, None)


LISTING: Sent = ("GET", ACCOUNTS_URL, dict(LISTING_PARAMS), None)


def account_read(number: str) -> Sent:
    """The read of one account."""
    return ("GET", f"{ACCOUNTS_URL}{number}/", {}, None)


def order_post(body: Any, number: str | None = None) -> Sent:
    """The order POST with ``body``, its ``ref_id`` left out."""
    return ("POST", ORDERS_URL, {} if number is None else {"account_numbers": number}, body)


def one_chain_lookup(option: Option) -> list[Sent]:
    """The requests of ``option``'s lookup by contract on its index's one chain."""
    return [
        index_read(option.chain_symbol),
        chain_read(option.chain_id),
        search(option, option.chain_id, option.chain_symbol),
    ]


def two_chain_lookup(asked: Option) -> list[Sent]:
    """The requests of two-chain SPX's lookup of ``asked``: record, both chains, both searches."""
    return [
        index_read("SPX"),
        chain_read(SPX_CHAIN),
        chain_read(SPXW_CHAIN),
        search(asked, SPX_CHAIN, "SPX"),
        search(asked, SPXW_CHAIN, "SPXW"),
    ]


def account_reads(http: HttpMock) -> list[Sent]:
    """Every request to the accounts URL or under it."""
    return [sent for sent in requests(http) if sent[1].startswith(ACCOUNTS_URL)]


def order_posts(http: HttpMock) -> list[Sent]:
    """Every POST to the option orders URL."""
    return [sent for sent in requests(http) if sent[0] == "POST" and sent[1] == ORDERS_URL]


def index_reads(http: HttpMock) -> list[Sent]:
    """Every request to the ``indexes/`` URL."""
    return [sent for sent in requests(http) if sent[1] == INDEXES]


# Expected bodies, ``ref_id`` left out


def single_leg_body(  # noqa: PLR0913 -- one argument per body field a case varies
    option: Option,
    *,
    side: str = "buy",
    position_effect: str = "open",
    direction: str = "debit",
    account: str = ACCOUNT_URLS[0],
    time_in_force: str = "gtc",
    order_type: str = "limit",
    trigger: str = "immediate",
    prices: dict[str, str] | None = None,
    quantity: str = "1",
) -> dict[str, Any]:
    """A single-leg order body on ``option``; ``prices`` the price fields, ``price`` 0.35."""
    body: dict[str, Any] = {
        "account": account,
        "direction": direction,
        "time_in_force": time_in_force,
        "legs": [
            {
                "position_effect": position_effect,
                "side": side,
                "ratio_quantity": 1,
                "option": option.url,
            }
        ],
        "type": order_type,
        "trigger": trigger,
    }
    body.update({"price": "0.35"} if prices is None else prices)
    body.update(
        {"quantity": quantity, "override_day_trade_checks": False, "override_dtbp_checks": False}
    )
    return body


def spread_body(
    legs: list[tuple[str, Option]],
    *,
    direction: str = "debit",
    price: str = "0.35",
    quantity: str = "2",
) -> dict[str, Any]:
    """A spread body opening each (side, option) leg at ``price``, ``ref_id`` left out."""
    return {
        "account": ACCOUNT_URLS[0],
        "direction": direction,
        "time_in_force": "gtc",
        "legs": [
            {"position_effect": "open", "side": side, "ratio_quantity": 1, "option": option.url}
            for side, option in legs
        ],
        "type": "limit",
        "trigger": "immediate",
        "price": price,
        "quantity": quantity,
        "override_day_trade_checks": False,
        "override_dtbp_checks": False,
    }


# Legs


def contract_leg(option: Option, action: str = "buy", **keys: object) -> dict[str, object]:
    """A leg naming ``option`` by contract, open."""
    return {
        "expiration_date": EXPIRATION,
        "strike": option.strike,
        "option_type": option.option_type,
        "effect": "open",
        "action": action,
        "ratio_quantity": 1,
        **keys,
    }


def id_leg(option: Option, action: str = "buy", **keys: object) -> dict[str, object]:
    """A leg naming ``option`` by id, open."""
    return {"option_id": option.id, "effect": "open", "action": action, "ratio_quantity": 1, **keys}


# The twelve single-leg methods: each contract method's sub-$1 arguments after the symbol,
# the body fields they send beyond ``single_leg_body``'s defaults, and its ``_by_id`` twin.

MARKET_FIELDS: dict[str, Any] = {"order_type": "market", "time_in_force": "gfd", "prices": {}}
SELL_FIELDS: dict[str, Any] = {"side": "sell", "position_effect": "close", "direction": "credit"}

SingleLeg: TypeAlias = tuple[str, tuple[object, ...], dict[str, Any]]

CONTRACT_CALLS: list[SingleLeg] = [
    ("order_buy_option_limit", (1, "open", "debit", "0.35"), {}),
    ("order_sell_option_limit", (1, "close", "credit", "0.35"), SELL_FIELDS),
    (
        "order_buy_option_stop_limit",
        (1, "open", "debit", "0.40", "0.35"),
        {"trigger": "stop", "prices": {"price": "0.40", "stop_price": "0.35"}},
    ),
    (
        "order_sell_option_stop_limit",
        (1, "close", "credit", "0.30", "0.35"),
        {**SELL_FIELDS, "trigger": "stop", "prices": {"price": "0.30", "stop_price": "0.35"}},
    ),
    ("order_buy_option_market", (1, "open", "debit"), MARKET_FIELDS),
    ("order_sell_option_market", (1, "close", "credit"), {**SELL_FIELDS, **MARKET_FIELDS}),
]
CONTRACT_METHODS = [name for name, _, _ in CONTRACT_CALLS]
ID_METHODS = [f"{name}_by_id" for name in CONTRACT_METHODS]
SINGLE_LEG_METHODS = CONTRACT_METHODS + ID_METHODS
PRICED_METHODS = [name for name in SINGLE_LEG_METHODS if "_market" not in name]
SPREAD_METHODS = ["order_option_spread", "order_option_credit_spread", "order_option_debit_spread"]


def contract_keywords(option: Option) -> dict[str, object]:
    """The contract keywords naming ``option``."""
    return {
        "expiration_date": EXPIRATION,
        "strike": option.strike,
        "option_type": option.option_type,
    }


def single_leg(
    client: Any, name: str, option: Option, symbol: str | None = None, **keywords: object
) -> Any:
    """Call contract method ``name`` (or its ``_by_id`` twin) on ``option`` with its table args.

    A contract method takes ``symbol`` (by default the option's chain symbol) and the option's
    contract; a twin takes the option's id.
    """
    contract_name = name.removesuffix("_by_id")
    args = next(args for method, args, _ in CONTRACT_CALLS if method == contract_name)
    if name.endswith("_by_id"):
        return getattr(client, name)(option.id, *args, **keywords)
    asked = option.chain_symbol if symbol is None else symbol
    return getattr(client, name)(asked, *args, **contract_keywords(option), **keywords)


def single_leg_expected(name: str, option: Option, **fields: Any) -> dict[str, Any]:
    """The body ``single_leg`` sends for ``name`` on ``option``, ``fields`` replacing defaults."""
    contract_name = name.removesuffix("_by_id")
    table = next(table for method, _, table in CONTRACT_CALLS if method == contract_name)
    return single_leg_body(option, **{**table, **fields})


# Two-chain SPX spreads: leg 0's contract matches on SPX's own chain only, leg 1's on SPXW's.

LEG_0 = Option("SPX spread 6000", SPX_CHAIN, "SPX", "6000")
LEG_1 = Option("SPX spread 6050", SPX_CHAIN, "SPX", "6050")
FOUND_0 = Option("SPX spread 6000 on SPX", SPX_CHAIN, "SPX", "6000")
FOUND_1 = Option("SPX spread 6050 on SPXW", SPXW_CHAIN, "SPXW", "6050")


def spx_contract_legs() -> list[dict[str, object]]:
    """Buy leg 0's contract, sell leg 1's, both by contract on SPX."""
    return [contract_leg(LEG_0), contract_leg(LEG_1, "sell")]


def answer_spx_contract_legs(http: HttpMock) -> None:
    """Answer both contract legs' lookups on two-chain SPX, each matching once."""
    answer_two_chains(http, LEG_0, in_spx=True, in_spxw=False)
    answer_two_chains(http, LEG_1, in_spx=False, in_spxw=True)


SPX_SPREAD_LOOKUPS: list[Sent] = [*two_chain_lookup(LEG_0), *two_chain_lookup(LEG_1)]
SPX_SPREAD_BODY_LEGS = [("buy", FOUND_0), ("sell", FOUND_1)]
