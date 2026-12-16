"""The account number on stock orders, dividends, documents and option events, on both clients.

A read of the default account or of the accounts given checks each record against the listing,
and the record's ``account_number`` is the number that check matched, in the listing's
spelling: an ``account`` URL spelling the number in lower case still gives the listed
``LETTERED``. A read that reads no listing for its record (one order, a cancel's reply, a
placement's reply) gives the number its ``account`` URL spells, as spelled. A record whose URL
names no account, or a model built directly, reads ``None``. The attribute is computed, never
read from a payload key, so an ``account_number`` key Robinhood might send stays in ``.raw``.
"""

import inspect
from collections.abc import Callable
from typing import Any

import pytest

from greenrobin_stocks import Client, Dividend, Document, OptionEvent, StockOrder
from greenrobin_stocks._models.base import Model, declared_fields
from tests.accounts.records import support as records
from tests.accounts.selection.support import renumbered
from tests.conftest import API, HttpMock
from tests.documents.account_documents import support as documents
from tests.options.positions import fixtures as options
from tests.stock_orders.cancels import support as cancels
from tests.stock_orders.history import fixtures as history
from tests.stock_orders.placement import support as placement
from tests.support import LETTERED, LETTERED_LOWER, REMOVED, edited

pytestmark = pytest.mark.unit

MODELS = [StockOrder, Dividend, Document, OptionEvent]

Read = Callable[[Client], list[Any]]
# Each returned record's (account URL as sent, expected account_number), in the order returned.
Expected = list[tuple[str, str]]
# Registers a read's answers; given ``several``, the read asks for ``[LETTERED_LOWER, other]``,
# else for the default, listed as ``LETTERED``. ``extra`` is set on every record sent.
Scenario = Callable[[HttpMock, bool, dict[str, object]], tuple[Read, Expected]]


def account_url(number: str) -> str:
    """The account URL every area's records name an account by."""
    return f"{API}/accounts/{number}/"


def stock_orders(name: str) -> Scenario:
    """The scenario of the stock-order read ``name``: two recorded orders, made open."""

    def scenario(http: HttpMock, several: bool, extra: dict[str, object]) -> tuple[Read, Expected]:
        other = history.RECORDED_ACCOUNT
        lettered, of_other = (cancels.made_open(edited(o, **extra)) for o in cancels.orders(2))
        lettered["account"] = account_url(LETTERED_LOWER)
        of_other["account"] = account_url(other)
        if several:
            history.answer_listing(http, other, LETTERED)
            # In the order asked: cancel-all returns its orders in the order read.
            answer_orders(http, name, (LETTERED, other), lettered, of_other)
            return (
                lambda client: getattr(client, name)(account_number=[LETTERED_LOWER, other]),
                [(account_url(LETTERED_LOWER), LETTERED), (account_url(other), other)],
            )
        history.answer_listing(http, LETTERED, other)
        answer_orders(http, name, (LETTERED,), lettered)
        return (lambda client: getattr(client, name)(), [(account_url(LETTERED_LOWER), LETTERED)])

    return scenario


def answer_orders(
    http: HttpMock, name: str, sent: tuple[str, ...], *orders: dict[str, Any]
) -> None:
    """Answer the orders read ``name`` sends for ``sent`` with ``orders``, and each cancel."""
    query = {"account_numbers": ",".join(sent)}
    if name == "get_all_open_stock_orders":
        query["updated_at[gte]"] = cancels.BOUND
    http.get(cancels.ORDERS_URL, query=query, json=cancels.page(*orders))
    if name == "cancel_all_stock_orders":
        for order in orders:
            http.post(cancels.cancel_url(order["id"]), json=cancels.cancel_answer())


def dividends(http: HttpMock, several: bool, extra: dict[str, object]) -> tuple[Read, Expected]:
    """Two copied dividends, one read per account asked."""
    other = records.FIRST
    lettered, of_other = (edited(entry, **extra) for entry in records.dividends()[:2])
    lettered["account"] = account_url(LETTERED_LOWER)
    of_other["account"] = account_url(other)
    if several:
        records.answer_listing(http, records.lettered())
        records.answer_pages(http, records.DIVIDENDS, [lettered], account_numbers=LETTERED)
        records.answer_pages(http, records.DIVIDENDS, [of_other], account_numbers=other)
        return (
            lambda client: client.get_dividends(account_number=[LETTERED_LOWER, other]),
            [(account_url(LETTERED_LOWER), LETTERED), (account_url(other), other)],
        )
    first, *rest = records.accounts()
    records.answer_listing(http, [renumbered(first, LETTERED), *rest])
    records.answer_pages(http, records.DIVIDENDS, [lettered], account_numbers=LETTERED)
    return (lambda client: client.get_dividends(), [(account_url(LETTERED_LOWER), LETTERED)])


def account_documents(
    http: HttpMock, several: bool, extra: dict[str, object]
) -> tuple[Read, Expected]:
    """Two documents in one list, which holds every account's."""
    other = documents.ACCOUNT_A
    lettered = documents.document(documents.ID_1, account=LETTERED_LOWER, **extra)
    of_other = documents.document(documents.ID_2, account=other, **extra)
    if several:
        documents.register_pages(http, [of_other, lettered], listed=(other, LETTERED))
        return (
            lambda client: client.get_documents(account_number=[LETTERED_LOWER, other]),
            [(account_url(LETTERED_LOWER), LETTERED), (account_url(other), other)],
        )
    documents.register_pages(http, [of_other, lettered], listed=(LETTERED, other))
    return (lambda client: client.get_documents(), [(account_url(LETTERED_LOWER), LETTERED)])


def option_events(http: HttpMock, several: bool, extra: dict[str, object]) -> tuple[Read, Expected]:
    """Two events of AAPL in one read, which holds every account's."""
    other = options.ACCOUNT_A
    lettered = edited(options.event(LETTERED_LOWER, 1), **extra)
    of_other = edited(options.event(other, 2), **extra)
    listed = (other, LETTERED) if several else (LETTERED, other)
    options.answer_listing(http, options.listing(*listed))
    options.answer_lookup_of_aapl(http)
    options.answer_events(http, json=options.page(of_other, lettered))
    if several:
        return (
            lambda client: client.get_events("AAPL", account_number=[LETTERED_LOWER, other]),
            [(account_url(LETTERED_LOWER), LETTERED), (account_url(other), other)],
        )
    return (lambda client: client.get_events("AAPL"), [(account_url(LETTERED_LOWER), LETTERED)])


SCENARIOS = [
    pytest.param(stock_orders("get_all_stock_orders"), id="get_all_stock_orders"),
    pytest.param(stock_orders("find_stock_orders"), id="find_stock_orders"),
    pytest.param(stock_orders("get_all_open_stock_orders"), id="get_all_open_stock_orders"),
    pytest.param(stock_orders("cancel_all_stock_orders"), id="cancel_all_stock_orders"),
    pytest.param(dividends, id="get_dividends"),
    pytest.param(account_documents, id="get_documents"),
    pytest.param(option_events, id="get_events"),
]


def numbered(found: list[Any]) -> Expected:
    return [(record.raw["account"], record.account_number) for record in found]


# A read of several accounts, or of the default one: the listing's spelling


@pytest.mark.parametrize("several", [True, False], ids=["several", "default"])
@pytest.mark.parametrize("scenario", SCENARIOS)
def test_a_read_checked_against_the_listing_gives_each_record_the_listed_spelling(
    client: Client, http: HttpMock, scenario: Scenario, several: bool
):
    # GIVEN a record whose account URL spells LETTERED in lower case
    read, expected = scenario(http, several, {})

    found = read(client)

    # THEN its account_number is LETTERED, as the listing spells it
    assert numbered(found) == expected


# A read that checks no listing: the number the URL spells


def test_the_one_order_read_gives_the_number_its_account_url_spells(client: Client, http: HttpMock):
    payload = edited(history.one_order(), account=account_url(LETTERED_LOWER))
    http.get(history.ONE_ORDER_URL, query={}, json=payload)

    order = client.get_stock_order_info(payload["id"])

    assert order.account_number == LETTERED_LOWER
    assert history.requests(http) == [("GET", history.ONE_ORDER_URL, {})]


def test_a_cancel_reply_holding_the_order_gives_the_number_its_account_url_spells(
    client: Client, http: HttpMock
):
    reply = edited(cancels.resting_order(), account=account_url(LETTERED_LOWER))
    http.post(cancels.cancel_url(reply["id"]), json=reply)

    order = client.cancel_stock_order(reply["id"])

    assert order is not None
    assert order.account_number == LETTERED_LOWER
    assert cancels.requests(http) == [cancels.cancel(reply["id"])]


def test_a_placement_reply_gives_the_number_its_account_url_spells(client: Client, http: HttpMock):
    # GIVEN the listing, read to choose the account, and a reply naming it in lower case
    first, second, third = placement.entries()
    placement.answer_listing(http, [first, renumbered(second, LETTERED), third])
    placement.answer_instrument(http)
    placement.answer_quote(http)
    placement.answer_post(
        http, json=edited(placement.order_answer(), account=account_url(LETTERED_LOWER))
    )

    order = client.order_buy_limit(placement.SYMBOL, 10, "0.3800", account_number=LETTERED_LOWER)

    # THEN the reply's own spelling: the reply isn't matched against the listing
    assert order.account_number == LETTERED_LOWER
    assert placement.requests(http) == placement.PLACEMENT_REQUESTS


# No account: None


NO_ACCOUNT: list[Any] = [
    pytest.param(REMOVED, id="absent"),
    pytest.param(None, id="null"),
    pytest.param("", id="empty"),
    pytest.param(f"{account_url(history.RECORDED_ACCOUNT)}positions/", id="account-sub-path"),
    pytest.param(history.ORDERS_URL, id="orders-url"),
]


@pytest.mark.parametrize("account", NO_ACCOUNT)
def test_the_one_order_read_returns_an_order_naming_no_account_with_none(
    client: Client, http: HttpMock, account: object
):
    payload = edited(history.one_order(), account=account)
    http.get(history.ONE_ORDER_URL, query={}, json=payload)

    order = client.get_stock_order_info(payload["id"])

    assert order.raw == payload
    assert order.account_number is None


@pytest.mark.parametrize("model", MODELS, ids=lambda model: model.__name__)
def test_a_model_built_directly_reads_none(model: type[Model]):
    assert getattr(model(), "account_number") is None  # noqa: B009 -- typed as Model here


# A payload's account_number key: kept in raw, never read


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_a_payload_account_number_key_stays_in_raw_and_is_not_read(
    client: Client, http: HttpMock, scenario: Scenario
):
    read, expected = scenario(http, True, {"account_number": 5})

    found = read(client)

    assert numbered(found) == expected
    assert [record.raw["account_number"] for record in found] == [5, 5]


def test_the_one_order_read_ignores_a_payload_account_number_key(client: Client, http: HttpMock):
    payload = edited(history.one_order(), account=account_url(LETTERED_LOWER), account_number=5)
    http.get(history.ONE_ORDER_URL, query={}, json=payload)

    order = client.get_stock_order_info(payload["id"])

    assert order.account_number == LETTERED_LOWER
    assert order.raw["account_number"] == 5


@pytest.mark.parametrize("model", MODELS, ids=lambda model: model.__name__)
def test_account_number_is_not_a_declared_field(model: type[Model]):
    assert "account_number" not in declared_fields(model)


# Docstrings


@pytest.mark.parametrize("model", MODELS, ids=lambda model: model.__name__)
def test_the_class_docstring_names_account_number_and_the_property_has_its_own(
    model: type[Model],
):
    prose, _, _ = (inspect.getdoc(model) or "").partition("Attributes:")
    attribute = inspect.getattr_static(model, "account_number")

    assert "``account_number``" in prose
    assert isinstance(attribute, property)
    assert attribute.fget is not None
    assert attribute.fget.__doc__
