"""The examples page's option, spread and crypto order programs show what a first order needs.

Four tasks, each a ``<task>-client`` and a ``<task>-async`` block with its replies: an option
limit order placed after its contract's lookup, the contract given by keyword; a spread with two
legs by contract and one by ``option_id``, priced on every tick its replies give; an app crypto
order; and an official Crypto Trading API order whose ``client_order_id`` the program draws, keeps
and looks for in ``get_all_crypto_api_orders`` after a failure. Each block is read from the page,
parsed to check how it calls the library, and run as ``test_examples.py`` runs it, against its
replies, to check what it sends. The site, built with warnings as errors, renders the four
sections and holds the target of each of their links.
"""

import ast
import importlib.util
import json
from collections import Counter
from collections.abc import Iterator, Mapping
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

import httpx2
import pytest

from tests.conftest import UUID, HttpMock, sent
from tests.crypto_trading_api.orders_support import ORDERS, PLACEMENT_PATH
from tests.docs_build import NO_DOCS, WITHOUT_DOCS
from tests.examples.replies.examples import REPLIES
from tests.examples.runner import PAGES, Block, collect, project_walks, run_block
from tests.sessions.support import TOKEN_URL

PAGE = f"{PAGES}/examples.md"
FORMS = ("client", "async")
NAMES = [
    f"{task}-{form}"
    for task in ("option-limit", "option-spread", "crypto-order", "crypto-api-order")
    for form in FORMS
]
OPTION_ORDERS = "https://api.robinhood.com/options/orders/"
OPTION_SEARCH = "https://api.robinhood.com/options/instruments/"
APP_CRYPTO_ORDERS = "https://nummus.robinhood.com/orders/"
CONTRACT_LEG = frozenset(
    {"expiration_date", "strike", "option_type", "effect", "action", "ratio_quantity"}
)
ID_LEG = frozenset({"option_id", "effect", "action", "ratio_quantity"})
TICK_SCHEDULES = ("min_ticks", "min_ticks_multileg")
SECTION_IDS = (
    "place-an-option-limit-order",
    "place-an-option-spread",
    "place-a-crypto-limit-buy",
    "place-an-official-crypto-trading-api-order-and-find-it-again",
)
# Each link the four sections add: the built page it points to, and the anchor there.
SECTION_LINKS = [
    ("reference", f"greenrobin_stocks.{name}")
    for name in (
        "Client.find_tradable_options",
        "Client.order_buy_option_limit",
        "Client.order_option_spread",
        "Client.order_buy_crypto_limit",
        "Client.order_crypto_api_limit",
        "CryptoOrder",
    )
] + [("error-handling", "cryptoapiordersenterror")]


def page_blocks() -> dict[str, Block]:
    """The examples page's named blocks, by name."""
    walks = {PAGE: project_walks()[PAGE]}
    return {block.name: block for block in collect(walks) if block.name is not None}


def named(name: str) -> Block:
    """The examples page's block ``name``; fails the test if the page has none."""
    blocks = page_blocks()
    assert name in blocks, f"{PAGE} has no block {name}"
    return blocks[name]


def calls_to(block: Block, method: str) -> list[ast.Call]:
    """Every call of an attribute named ``method`` in ``block``, in source order."""
    found = [
        node
        for node in ast.walk(ast.parse(block.text))
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == method
    ]
    return sorted(found, key=lambda node: (node.lineno, node.col_offset))


def where(node: ast.AST) -> tuple[int, int]:
    """The node's position in its block, comparable with another node's."""
    return (getattr(node, "lineno", 0), getattr(node, "col_offset", 0))


def requests(http: HttpMock) -> list[tuple[str, str, dict[str, str]]]:
    """Every request the block sent: method, URL without its query, query parameters."""
    return [
        (
            call.request.method,
            str(call.request.url.copy_with(query=None)),
            dict(call.request.url.params),
        )
        for call in http.calls
    ]


def post_urls(http: HttpMock) -> list[str]:
    """The URL, without its query, of every POST the block sent, in order."""
    return [url for method, url, _ in requests(http) if method == "POST"]


def answers(http: HttpMock) -> Iterator[Any]:
    """The decoded JSON of every answer the block received."""
    for call in http.calls:
        if isinstance(call.response, httpx2.Response):
            try:
                yield json.loads(call.response.content)
            except ValueError:
                continue


def schedules_in(value: Any) -> Iterator[tuple[str, Mapping[str, Any]]]:
    """Each tick schedule found anywhere in ``value``, with the key that holds it."""
    if isinstance(value, Mapping):
        for key, inner in cast("Mapping[str, Any]", value).items():
            if key in TICK_SCHEDULES and isinstance(inner, Mapping):
                yield key, cast("Mapping[str, Any]", inner)
            yield from schedules_in(inner)
    elif isinstance(value, list):
        for item in cast("list[Any]", value):
            yield from schedules_in(item)


@pytest.mark.parametrize("name", NAMES)
def test_the_page_has_the_block_and_its_replies(name: str) -> None:
    assert name in page_blocks(), f"{PAGE} has no block {name}"
    assert name in REPLIES, f"replies/examples.py registers no replies for {name}"


@pytest.mark.parametrize("form", FORMS)
def test_the_option_order_follows_its_lookup_and_takes_the_contract_by_keyword(form: str) -> None:
    block = named(f"option-limit-{form}")

    lookups = calls_to(block, "find_tradable_options")
    (order,) = calls_to(block, "order_buy_option_limit")

    assert lookups, "the program doesn't look the option up"
    assert where(lookups[0]) < where(order)
    assert len(order.args) == 4, "symbol, quantity, position_effect and price, by position"
    assert {keyword.arg for keyword in order.keywords} == {
        "expiration_date",
        "strike",
        "option_type",
    }


@pytest.mark.parametrize("form", FORMS)
def test_the_option_order_sends_one_order_post_after_the_lookup(form: str, http: HttpMock) -> None:
    run_block(named(f"option-limit-{form}"), http)

    sent_requests = requests(http)
    searches = [
        i
        for i, (method, url, _) in enumerate(sent_requests)
        if (method, url) == ("GET", OPTION_SEARCH)
    ]
    orders = [
        i
        for i, (method, url, _) in enumerate(sent_requests)
        if (method, url) == ("POST", OPTION_ORDERS)
    ]
    assert post_urls(http) == [TOKEN_URL, OPTION_ORDERS]
    assert searches, "no option search was sent"
    assert searches[0] < orders[0]


@pytest.mark.parametrize("form", FORMS)
def test_the_spread_has_two_legs_by_contract_and_one_by_option_id(form: str) -> None:
    (call,) = calls_to(named(f"option-spread-{form}"), "order_option_spread")

    (spread,) = [keyword.value for keyword in call.keywords if keyword.arg == "spread"]
    assert isinstance(spread, ast.List), "spread= is written out as a list of legs"
    legs: list[frozenset[str]] = []
    for leg in spread.elts:
        assert isinstance(leg, ast.Dict), "each leg is written out as a dict"
        keys = [key.value for key in leg.keys if isinstance(key, ast.Constant)]
        assert len(keys) == len(leg.keys), "each leg's keys are written out"
        legs.append(frozenset(cast("list[str]", keys)))
    assert Counter(legs) == Counter({CONTRACT_LEG: 2, ID_LEG: 1})


@pytest.mark.parametrize("form", FORMS)
def test_the_spread_price_is_on_every_tick_its_replies_give(form: str, http: HttpMock) -> None:
    run_block(named(f"option-spread-{form}"), http)

    schedules = [found for answer in answers(http) for found in schedules_in(answer)]
    (body,) = [
        body
        for method, url, body in map(sent, http.calls)
        if method == "POST" and url == OPTION_ORDERS
    ]
    price = Decimal(body["price"])
    assert {key for key, _ in schedules} == set(TICK_SCHEDULES), "the legs and the chain were read"
    ticks = {
        Decimal(schedule[side])
        for _, schedule in schedules
        for side in ("above_tick", "below_tick")
        if schedule.get(side) is not None
    }
    assert ticks
    assert [tick for tick in sorted(ticks) if price % tick != 0] == []


@pytest.mark.parametrize("form", FORMS)
def test_the_app_crypto_order_sends_one_order_post(form: str, http: HttpMock) -> None:
    block = named(f"crypto-order-{form}")

    run_block(block, http)

    assert len(calls_to(block, "order_buy_crypto_limit")) == 1
    assert post_urls(http) == [TOKEN_URL, APP_CRYPTO_ORDERS]


@pytest.mark.parametrize("form", FORMS)
def test_the_official_order_keeps_a_drawn_client_order_id_and_compares_it(form: str) -> None:
    block = named(f"crypto-api-order-{form}")
    tree = ast.parse(block.text)

    (order,) = calls_to(block, "order_crypto_api_limit")
    (kept,) = [keyword.value for keyword in order.keywords if keyword.arg == "client_order_id"]
    assert isinstance(kept, ast.Name), "client_order_id is a name the program keeps"
    drawn = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == kept.id for target in node.targets)
        and any(
            isinstance(inner, ast.Call)
            and isinstance(inner.func, ast.Attribute)
            and inner.func.attr == "uuid4"
            and isinstance(inner.func.value, ast.Name)
            and inner.func.value.id == "uuid"
            for inner in ast.walk(node.value)
        )
    ]
    assert drawn, f"{kept.id} isn't assigned from uuid.uuid4()"
    compared = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Compare)
        and any(
            isinstance(side, ast.Name) and side.id == kept.id
            for side in [node.left, *node.comparators]
        )
    ]
    assert compared, f"the program never compares an order's id with {kept.id}"


@pytest.mark.parametrize("form", FORMS)
def test_the_official_order_is_looked_for_after_its_post(form: str, http: HttpMock) -> None:
    run_block(named(f"crypto-api-order-{form}"), http)

    sent_requests = requests(http)
    (placed,) = [
        i
        for i, (method, url, _) in enumerate(sent_requests)
        if method == "POST" and url.endswith(PLACEMENT_PATH)
    ]
    _, _, body = sent(http.calls[placed])
    assert UUID.match(body["client_order_id"])
    reads = [
        query
        for method, url, query in sent_requests[placed + 1 :]
        if method == "GET" and url.endswith(ORDERS)
    ]
    assert reads, "the orders were not read after the order's POST"
    assert {"account_number", "symbol"} <= reads[0].keys()


@pytest.mark.skipif(WITHOUT_DOCS, reason=NO_DOCS)
@pytest.mark.skipif(
    importlib.util.find_spec("sphinx") is None, reason="Sphinx is in the docs dependency group"
)
def test_the_built_site_renders_the_sections_and_holds_their_links_targets(
    site_html: Path,
) -> None:
    page = site_html.joinpath("examples.html").read_text(encoding="utf-8")

    assert [section for section in SECTION_IDS if f'id="{section}"' not in page] == []
    for target, anchor in SECTION_LINKS:
        assert f'href="{target}.html#{anchor}"' in page
        target_page = site_html.joinpath(f"{target}.html").read_text(encoding="utf-8")
        assert f'id="{anchor}"' in target_page, f"{target}.html has no {anchor}"
