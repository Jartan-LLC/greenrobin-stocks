"""Option order history on both clients: every page as ``OptionOrder`` models, or raising.

Every case runs on ``Client`` and ``AsyncClient`` through the harness, on the copied
fixtures and synthetic variants of them, and asserts the exact requests sent.
"""

import datetime
from decimal import Decimal
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    Client,
    DefaultAccountError,
    OptionOrder,
    OptionOrderExecution,
    OptionOrderLeg,
    RequestRefusedError,
    RequestTimeoutError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from tests.conftest import HttpMock
from tests.option_orders.history.fixtures import (
    ACCOUNT_1,
    ACCOUNT_2,
    EMPTY_PAGE,
    LETTERED_ACCOUNT,
    LISTING_REQUEST,
    NON_UUID_REF_ID,
    OPTION_ORDERS_URL,
    UNREADABLE_PATHS,
    account_query,
    all_orders,
    first_order,
    listing_entry,
    malformed,
    of_account,
    page,
    page_requests,
    register_listing,
    register_two_pages,
    requests,
    two_pages,
    unreadable_strike_order,
    written_ratio_order,
)

pytestmark = pytest.mark.unit

EASTERN = datetime.timezone(datetime.timedelta(hours=-5))

ID_FIELDS = ("id", "chain_id")
TEXT_FIELDS = (
    "ref_id",
    "account_number",
    "chain_symbol",
    "state",
    "direction",
    "type",
    "time_in_force",
    "trigger",
    "closing_strategy",
    "processed_premium_direction",
    "net_amount_direction",
)
NUMBER_FIELDS = (
    "quantity",
    "processed_quantity",
    "pending_quantity",
    "canceled_quantity",
    "price",
    "premium",
    "processed_premium",
    "net_amount",
    "regulatory_fees",
)


def test_the_first_order_reads_as_a_model_with_its_fields_kinds(client: Client, http: HttpMock):
    payload = first_order()
    register_listing(http)
    http.get(OPTION_ORDERS_URL, query=account_query(), json=page(first_order()))

    orders = client.get_all_option_orders()

    assert type(orders) is list
    assert len(orders) == 1
    order = orders[0]
    assert isinstance(order, OptionOrder)
    for name in ID_FIELDS + TEXT_FIELDS:
        assert getattr(order, name) == payload[name], name
    for name in NUMBER_FIELDS:
        assert type(getattr(order, name)) is Decimal, name
        assert str(getattr(order, name)) == payload[name], name
    assert order.price == Decimal("0.81055555")
    assert order.pending_quantity == Decimal("0.00000")
    assert str(order.pending_quantity) == "0.00000"
    assert (order.stop_price, order.opening_strategy, order.cancel_url) == (None, None, None)
    for name in ("created_at", "updated_at"):
        value = getattr(order, name)
        assert isinstance(value, datetime.datetime), name
        assert value.tzinfo is not None, name


def test_each_leg_carries_its_contract_and_its_fills_as_nested_models(
    client: Client, http: HttpMock
):
    payload = first_order()
    register_listing(http)
    http.get(OPTION_ORDERS_URL, query=account_query(), json=page(first_order()))

    (order,) = client.get_all_option_orders()

    assert order.legs is not None
    leg = order.legs[0]
    sent = payload["legs"][0]
    assert isinstance(leg, OptionOrderLeg)
    assert leg.id == sent["id"]
    assert leg.option == sent["option"]
    assert (leg.side, leg.position_effect) == (sent["side"], sent["position_effect"])
    assert type(leg.expiration_date) is datetime.date
    assert leg.expiration_date == datetime.date.fromisoformat(sent["expiration_date"])
    assert leg.strike_price == Decimal("178.8085")
    assert leg.option_type == "put"
    assert leg.ratio_quantity == 1
    assert type(leg.ratio_quantity) is int
    assert leg.executions is not None
    (execution,) = leg.executions
    assert isinstance(execution, OptionOrderExecution)
    assert execution.id == sent["executions"][0]["id"]
    assert type(execution.price) is Decimal
    assert type(execution.quantity) is Decimal
    assert str(execution.quantity) == sent["executions"][0]["quantity"]
    assert isinstance(execution.timestamp, datetime.datetime)
    assert execution.timestamp.tzinfo is not None
    assert execution.trade_date is None


def test_a_ratio_quantity_written_as_a_decimal_reads_as_a_whole_number(
    client: Client, http: HttpMock
):
    register_listing(http)
    http.get(OPTION_ORDERS_URL, query=account_query(), json=page(written_ratio_order()))

    (order,) = client.get_all_option_orders()

    assert order.legs is not None
    assert order.legs[0].ratio_quantity == 1
    assert type(order.legs[0].ratio_quantity) is int


def test_every_record_keeps_its_payload_and_undeclared_keys_stay_in_raw(
    client: Client, http: HttpMock
):
    payload = first_order()
    register_listing(http)
    http.get(OPTION_ORDERS_URL, query=account_query(), json=page(first_order()))

    (order,) = client.get_all_option_orders()

    assert order.raw == payload
    assert order.legs is not None
    assert order.legs[0].raw == payload["legs"][0]
    assert order.legs[0].executions is not None
    assert order.legs[0].executions[0].raw == payload["legs"][0]["executions"][0]
    assert order.form_source == payload["form_source"]
    assert order.raw["agent_id"] == payload["agent_id"]
    with pytest.raises(AttributeError):
        getattr(order, "agent_id")  # noqa: B009 -- the attribute must not exist


def test_both_pages_are_read_in_order_with_only_the_two_page_requests(
    client: Client, http: HttpMock
):
    register_listing(http)
    register_two_pages(http, account_query())

    orders = client.get_all_option_orders()

    assert [order.raw for order in orders] == all_orders()
    assert requests(http) == [LISTING_REQUEST, *page_requests(account_query())]


@pytest.mark.parametrize(
    ("reply", "error"),
    [
        pytest.param(
            {"status": 500, "json": {"detail": "synthetic"}}, RequestRefusedError, id="500"
        ),
        pytest.param({"body": httpx2.ReadTimeout("synthetic")}, RequestTimeoutError, id="timeout"),
    ],
)
def test_a_failed_second_page_raises_with_no_partial_list(
    client: Client, http: HttpMock, reply: dict[str, object], error: type[Exception]
):
    first, _ = two_pages()
    register_listing(http)
    http.get(OPTION_ORDERS_URL, query=account_query(), json=first)
    http.get(OPTION_ORDERS_URL, query={"cursor": "synthetic-2"}, **reply)

    with pytest.raises(error) as raised:
        client.get_all_option_orders()

    if isinstance(raised.value, RequestRefusedError):
        assert raised.value.status == 500
        assert raised.value.body == {"detail": "synthetic"}
    assert requests(http) == [LISTING_REQUEST, *page_requests(account_query())]


def test_an_empty_list_reads_as_no_orders(client: Client, http: HttpMock):
    register_listing(http)
    http.get(OPTION_ORDERS_URL, query=account_query(), json=EMPTY_PAGE)

    assert client.get_all_option_orders() == []


def test_an_unreadable_strike_raises_naming_the_model_and_the_fields_path(
    client: Client, http: HttpMock
):
    register_listing(http)
    http.get(
        OPTION_ORDERS_URL,
        query=account_query(),
        json=page(first_order(), unreadable_strike_order()),
    )

    with pytest.raises(UnreadableFieldError) as raised:
        client.get_all_option_orders()

    assert str(raised.value).startswith("OptionOrder.legs[0].strike_price:")
    assert "not-a-number" not in str(raised.value)


@pytest.mark.parametrize("kind", ["decimal", "timestamp"])
def test_an_unreadable_closed_order_still_stops_the_whole_history_read(
    client: Client, http: HttpMock, kind: str
):
    # The history returns every order or none: a partial list would hide an order.
    register_listing(http)
    http.get(
        OPTION_ORDERS_URL,
        query=account_query(),
        json=page(first_order(), malformed(all_orders()[1], kind)),
    )

    with pytest.raises(UnreadableFieldError) as raised:
        client.get_all_option_orders()

    assert str(raised.value).startswith(UNREADABLE_PATHS[kind])


def test_a_ref_id_that_isnt_a_uuid_reads_as_the_text_sent(client: Client, http: HttpMock):
    register_listing(http)
    http.get(
        OPTION_ORDERS_URL, query=account_query(), json=page(malformed(first_order(), "ref_id"))
    )

    (order,) = client.get_all_option_orders()

    assert order.ref_id == NON_UUID_REF_ID


def orders_page(number: str, *indexes: int) -> dict[str, Any]:
    """A page of the captured orders ``indexes`` (every one by default), each of ``number``."""
    orders = all_orders()
    chosen = [orders[n] for n in indexes] if indexes else orders
    return page(*(of_account(order, number) for order in chosen))


@pytest.mark.parametrize(
    ("arguments", "query"),
    [
        pytest.param({}, account_query(), id="default-account"),
        pytest.param({"account_number": ACCOUNT_1}, account_query(ACCOUNT_1), id="account"),
        pytest.param(
            {"start_date": "2026-01-02"},
            account_query(**{"updated_at[gte]": "2026-01-02"}),
            id="start-date",
        ),
        pytest.param(
            {"account_number": ACCOUNT_1, "start_date": "2026-01-02"},
            account_query(ACCOUNT_1, **{"updated_at[gte]": "2026-01-02"}),
            id="both",
        ),
        pytest.param(
            {"start_date": " 2026-01-02T09:30:00-05:00 "},
            account_query(**{"updated_at[gte]": "2026-01-02T09:30:00-05:00"}),
            id="start-str-stripped-unparsed",
        ),
        pytest.param(
            {"start_date": datetime.datetime(2026, 1, 2, 9, 30, tzinfo=EASTERN)},
            account_query(**{"updated_at[gte]": "2026-01-02T14:30:00Z"}),
            id="start-aware-datetime-in-utc",
        ),
        pytest.param(
            {"start_date": datetime.date(2026, 1, 2)},
            account_query(**{"updated_at[gte]": "2026-01-02T00:00:00Z"}),
            id="start-date-midnight-utc",
        ),
    ],
)
def test_the_filters_are_sent_as_exactly_these_query_parameters_after_the_listing(
    client: Client, http: HttpMock, arguments: dict[str, Any], query: dict[str, str]
):
    register_listing(http)
    http.get(OPTION_ORDERS_URL, query=query, json=orders_page(query["account_numbers"]))

    orders = client.get_all_option_orders(**arguments)

    assert len(orders) == len(all_orders())
    assert requests(http) == [LISTING_REQUEST, ("GET", OPTION_ORDERS_URL, query)]


# The accounts asked: the default, one, or several, each read on its own


@pytest.mark.parametrize(
    "account_number",
    [pytest.param(ACCOUNT_1, id="str"), pytest.param([ACCOUNT_1], id="one-element-list")],
)
def test_a_number_and_a_one_element_list_send_the_same_requests(
    client: Client, http: HttpMock, account_number: object
):
    register_listing(http)
    http.get(OPTION_ORDERS_URL, query=account_query(ACCOUNT_1), json=orders_page(ACCOUNT_1, 0))

    (order,) = client.get_all_option_orders(account_number=account_number)  # pyright: ignore[reportArgumentType]

    assert order.account_number == ACCOUNT_1
    assert requests(http) == [LISTING_REQUEST, ("GET", OPTION_ORDERS_URL, account_query(ACCOUNT_1))]


@pytest.mark.parametrize("sequence", [list, tuple], ids=["list", "tuple"])
def test_several_accounts_are_read_one_after_another_in_the_order_given(
    client: Client, http: HttpMock, sequence: type
):
    # The second account's answer interleaves no other account's orders: each read is one
    # account's, so B's orders come back before A's, each in Robinhood's order.
    b_first, b_second = orders_page(ACCOUNT_2, 0, 2)["results"]
    link = f"{OPTION_ORDERS_URL}?cursor=synthetic-b"
    register_listing(http)
    http.get(OPTION_ORDERS_URL, query=account_query(ACCOUNT_2), json=page(b_first, link=link))
    http.get(OPTION_ORDERS_URL, query={"cursor": "synthetic-b"}, json=page(b_second))
    http.get(OPTION_ORDERS_URL, query=account_query(ACCOUNT_1), json=orders_page(ACCOUNT_1, 1, 3))

    orders = client.get_all_option_orders(account_number=sequence([ACCOUNT_2, ACCOUNT_1]))

    expected = [b_first, b_second, *orders_page(ACCOUNT_1, 1, 3)["results"]]
    assert [order.raw for order in orders] == expected
    assert requests(http) == [
        LISTING_REQUEST,
        ("GET", OPTION_ORDERS_URL, account_query(ACCOUNT_2)),
        ("GET", OPTION_ORDERS_URL, {"cursor": "synthetic-b"}),
        ("GET", OPTION_ORDERS_URL, account_query(ACCOUNT_1)),
    ]


def test_a_number_given_twice_is_read_once(client: Client, http: HttpMock):
    register_listing(http)
    http.get(OPTION_ORDERS_URL, query=account_query(ACCOUNT_1), json=orders_page(ACCOUNT_1, 0))

    orders = client.get_all_option_orders(account_number=[ACCOUNT_1, ACCOUNT_1])

    assert len(orders) == 1
    assert requests(http) == [LISTING_REQUEST, ("GET", OPTION_ORDERS_URL, account_query(ACCOUNT_1))]


def test_a_number_in_another_letter_case_is_sent_and_matched_in_the_listings_spelling(
    client: Client, http: HttpMock
):
    lowered = LETTERED_ACCOUNT.lower()
    register_listing(http)
    http.get(
        OPTION_ORDERS_URL,
        query=account_query(LETTERED_ACCOUNT),
        json=page(
            of_account(all_orders()[0], lowered), of_account(all_orders()[1], LETTERED_ACCOUNT)
        ),
    )

    orders = client.get_all_option_orders(account_number=lowered)

    assert [order.account_number for order in orders] == [lowered, LETTERED_ACCOUNT]
    assert requests(http) == [
        LISTING_REQUEST,
        ("GET", OPTION_ORDERS_URL, account_query(LETTERED_ACCOUNT)),
    ]


def test_a_failed_page_of_the_second_account_raises_with_no_partial_list(
    client: Client, http: HttpMock
):
    register_listing(http)
    http.get(OPTION_ORDERS_URL, query=account_query(ACCOUNT_2), json=orders_page(ACCOUNT_2, 0))
    http.get(OPTION_ORDERS_URL, query=account_query(ACCOUNT_1), status=500, json={"detail": "x"})

    with pytest.raises(RequestRefusedError) as raised:
        client.get_all_option_orders(account_number=[ACCOUNT_2, ACCOUNT_1])

    assert raised.value.status == 500
    assert requests(http) == [
        LISTING_REQUEST,
        ("GET", OPTION_ORDERS_URL, account_query(ACCOUNT_2)),
        ("GET", OPTION_ORDERS_URL, account_query(ACCOUNT_1)),
    ]


@pytest.mark.parametrize(
    ("account_number", "name"),
    [
        pytest.param("900000009", "account_number", id="str"),
        pytest.param([ACCOUNT_1, "900000009"], r"account_number\[1\]", id="list-entry"),
    ],
)
def test_an_unlisted_number_raises_naming_it_after_the_listing_only(
    client: Client, http: HttpMock, account_number: object, name: str
):
    register_listing(http)

    with pytest.raises(
        ValueError, match=rf"^{name} isn't one of the accounts Robinhood lists for this login$"
    ):
        client.get_all_option_orders(account_number=account_number)  # pyright: ignore[reportArgumentType]

    assert requests(http) == [LISTING_REQUEST]


def test_a_listing_with_no_default_raises_after_the_listing_only(client: Client, http: HttpMock):
    register_listing(
        http,
        listing_entry(ACCOUNT_1, is_default=False),
        listing_entry(ACCOUNT_2, is_default=False),
    )

    with pytest.raises(DefaultAccountError):
        client.get_all_option_orders()

    assert requests(http) == [LISTING_REQUEST]


def test_a_refused_start_date_beside_a_listed_account_sends_nothing(client: Client, http: HttpMock):
    with pytest.raises(ValueError, match=r"^start_date must not be empty or blank$"):
        client.get_all_option_orders(account_number=[ACCOUNT_1], start_date=" ")

    assert http.calls == []


# Each order is checked against the accounts asked


@pytest.mark.parametrize(
    "account",
    [
        pytest.param(ACCOUNT_2, id="another-listed-account"),
        pytest.param("900000009", id="an-unlisted-account"),
        pytest.param(None, id="no-account"),
    ],
)
def test_an_order_of_an_account_not_asked_for_raises_naming_no_account(
    client: Client, http: HttpMock, account: str | None
):
    other = of_account(all_orders()[1], account)
    register_listing(http)
    http.get(
        OPTION_ORDERS_URL,
        query=account_query(ACCOUNT_1),
        json=page(*orders_page(ACCOUNT_1, 0)["results"], other),
    )

    with pytest.raises(UnexpectedResponseError) as raised:
        client.get_all_option_orders(account_number=ACCOUNT_1)

    error = raised.value
    assert (error.method, error.url, error.status, error.body) == (
        "GET",
        OPTION_ORDERS_URL,
        None,
        other,
    )
    assert str(error) == (
        f"Unexpected answer: GET {OPTION_ORDERS_URL}: an order is of an account not asked for,"
        " or names none"
    )


def test_two_reads_answered_with_the_same_orders_raise_and_never_return_them_twice(
    client: Client, http: HttpMock
):
    # GIVEN Robinhood ignoring the filter: both accounts' reads answer ACCOUNT_1's orders
    answered = orders_page(ACCOUNT_1, 0, 1)
    register_listing(http)
    http.get(OPTION_ORDERS_URL, query=account_query(ACCOUNT_1), json=answered)
    http.get(OPTION_ORDERS_URL, query=account_query(ACCOUNT_2), json=answered)

    with pytest.raises(UnexpectedResponseError) as raised:
        client.get_all_option_orders(account_number=[ACCOUNT_1, ACCOUNT_2])

    assert raised.value.body == answered["results"][0]
    assert str(raised.value) == (
        f"Unexpected answer: GET {OPTION_ORDERS_URL}: an order is of an account not asked for,"
        " or names none"
    )
    assert requests(http) == [
        LISTING_REQUEST,
        ("GET", OPTION_ORDERS_URL, account_query(ACCOUNT_1)),
        ("GET", OPTION_ORDERS_URL, account_query(ACCOUNT_2)),
    ]


def test_with_no_account_number_an_order_of_another_account_raises(client: Client, http: HttpMock):
    register_listing(http)
    http.get(
        OPTION_ORDERS_URL,
        query=account_query(),
        json=page(first_order(), of_account(all_orders()[1], ACCOUNT_1)),
    )

    with pytest.raises(UnexpectedResponseError):
        client.get_all_option_orders()

    assert requests(http) == [LISTING_REQUEST, ("GET", OPTION_ORDERS_URL, account_query())]


def test_completed_orders_give_the_exports_fields_with_no_further_request(
    client: Client, http: HttpMock
):
    committed = all_orders()
    filled = next(o for o in committed if o["state"] == "filled")
    cancelled = next(o for o in committed if o["state"] == "cancelled")
    register_listing(http)
    http.get(OPTION_ORDERS_URL, query=account_query(), json=page(filled, cancelled))

    kept = [order for order in client.get_all_option_orders() if order.state == "filled"]

    assert [order.id for order in kept] == [filled["id"]]
    (order,) = kept
    assert order.chain_symbol == filled["chain_symbol"]
    assert order.direction == filled["direction"]
    assert order.type == filled["type"]
    assert order.opening_strategy == filled["opening_strategy"]
    assert order.closing_strategy == filled["closing_strategy"]
    assert isinstance(order.created_at, datetime.datetime)
    for name in ("quantity", "price", "processed_quantity"):
        assert getattr(order, name) == Decimal(filled[name]), name
    assert order.legs is not None
    for leg, sent in zip(order.legs, filled["legs"], strict=True):
        assert leg.expiration_date == datetime.date.fromisoformat(sent["expiration_date"])
        assert leg.strike_price == Decimal(sent["strike_price"])
        assert leg.option_type == sent["option_type"]
        assert leg.side == sent["side"]
    assert requests(http) == [LISTING_REQUEST, ("GET", OPTION_ORDERS_URL, account_query())]
