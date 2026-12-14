"""Cancels on both clients: one body-less POST per order, sent once, raising on failure.

Every POST goes to the cancel URL built from the order's id. Cancel-all reads the whole
history and tries every open order it can name, in order; if a cancel failed, or an open
order has no id or can't be read, it raises ``CancelAllError`` after the last one.
"""

from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    CancelAllError,
    Client,
    OptionOrder,
    RequestFailedError,
    RequestRefusedError,
    RequestTimeoutError,
    UnexpectedResponseError,
)
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._option_orders._history import cancels
from greenrobin_stocks._request import install_session_hook
from tests.conftest import HttpMock
from tests.harness import SYNTHETIC_AUTHORIZATION
from tests.option_orders.history.fixtures import (
    LISTING_REQUEST,
    MALFORMED,
    NON_STRING_IDS,
    OPTION_ORDERS_URL,
    ORDER_CANCEL_URL,
    ORDER_ID,
    PAGE_2_URL,
    REFUSAL,
    REFUSED_IDS,
    UNREADABLE,
    account_query,
    all_orders,
    bodies,
    cancel_request,
    cancel_url_empty_order,
    cancelled_answer,
    malformed,
    open_order,
    open_order_without_id,
    page,
    register_listing,
    requests,
)
from tests.request.support import RENEWED_AUTHORIZATION, RecordingHook, renew

pytestmark = pytest.mark.unit

# The open-order read's bound at the harness clock's default instant; cancel-all sends none.
# Each reads the default account's orders, after the account listing.
BOUNDED_READ = (
    "GET",
    OPTION_ORDERS_URL,
    account_query(**{"updated_at[gte]": "2022-11-14T10:13:20Z"}),
)
WHOLE_READ: tuple[str, str, dict[str, str]] = ("GET", OPTION_ORDERS_URL, account_query())
# The request path names a URL with every id segment redacted.
REDACTED_CANCEL_URL = f"{OPTION_ORDERS_URL}{{id}}/cancel/"
FAILURES = [
    pytest.param({"status": 400, "json": REFUSAL}, RequestRefusedError, id="refused"),
    pytest.param({"status": 500, "json": {"detail": "x"}}, RequestRefusedError, id="500"),
    pytest.param({"body": httpx2.ReadTimeout("synthetic")}, RequestTimeoutError, id="timeout"),
]


def register_open_orders(http: HttpMock, *orders: dict[str, Any]) -> None:
    register_listing(http)
    http.get(OPTION_ORDERS_URL, query=account_query(), json=page(*orders))


def without_id(order: dict[str, Any]) -> dict[str, Any]:
    """``order`` with its ``id`` removed."""
    del order["id"]
    return order


def with_unreadable_quantity(order: dict[str, Any]) -> dict[str, Any]:
    """``order`` with a ``quantity`` no decimal field reads."""
    order["quantity"] = ["synthetic"]
    return order


# Each is a success reply that holds no order with an id, and isn't one that signals an
# accepted cancel: no body, or {}.
UNREADABLE_REPLIES = [
    pytest.param(with_unreadable_quantity(cancelled_answer()), id="unreadable-field"),
    pytest.param([], id="list"),
    pytest.param("synthetic", id="string"),
    pytest.param({"detail": "synthetic"}, id="object-without-id"),
    pytest.param(without_id(cancelled_answer()), id="order-without-id"),
]


# cancel_option_order


@pytest.mark.parametrize("reply", [{"json": {}}, {"body": b""}], ids=["empty-object", "no-body"])
def test_an_empty_answer_returns_none_after_one_body_less_post(
    client: Client, http: HttpMock, reply: dict[str, object]
):
    http.post(ORDER_CANCEL_URL, **reply)

    assert client.cancel_option_order(ORDER_ID) is None
    assert requests(http) == [cancel_request(ORDER_ID)]
    assert bodies(http) == [b""]


def test_an_order_answer_returns_the_order(client: Client, http: HttpMock):
    answer = cancelled_answer()
    http.post(ORDER_CANCEL_URL, json=answer)

    order = client.cancel_option_order(ORDER_ID)

    assert isinstance(order, OptionOrder)
    assert order.raw == answer
    assert order.state == "cancelled"
    assert requests(http) == [cancel_request(ORDER_ID)]


@pytest.mark.parametrize("reply", UNREADABLE_REPLIES)
def test_a_reply_that_holds_no_order_with_an_id_raises_unexpected_response_after_one_post(
    client: Client, http: HttpMock, reply: object
):
    http.post(ORDER_CANCEL_URL, json=reply)

    with pytest.raises(UnexpectedResponseError) as raised:
        client.cancel_option_order(ORDER_ID)

    error = raised.value
    assert (error.method, error.url, error.status, error.body) == (
        "POST",
        REDACTED_CANCEL_URL,
        200,
        reply,
    )
    assert str(error).startswith(
        f"Unexpected answer: POST {REDACTED_CANCEL_URL}, status 200: "
        "the reply can't be read as an order ("
    )
    assert str(error).endswith(
        "; the cancel may have been accepted, so read the order back before cancelling it again"
    )
    assert ORDER_ID not in str(error)
    assert requests(http) == [cancel_request(ORDER_ID)]


@pytest.mark.parametrize(("reply", "error"), FAILURES)
def test_a_failed_cancel_raises_after_exactly_one_post(
    client: Client, http: HttpMock, reply: dict[str, object], error: type[Exception]
):
    http.post(ORDER_CANCEL_URL, **reply)

    with pytest.raises(error) as raised:
        client.cancel_option_order(ORDER_ID)

    if isinstance(raised.value, RequestRefusedError):
        assert raised.value.status == reply["status"]
        assert raised.value.body == reply["json"]
    assert requests(http) == [cancel_request(ORDER_ID)]


def test_a_cancel_answered_401_is_resent_once_after_renewal(client: Client, http: HttpMock):
    hook = RecordingHook(http, unauthorized=renew)
    install_session_hook(client._state, hook)
    http.post(ORDER_CANCEL_URL, status=401, json={"detail": "synthetic"})
    http.post(ORDER_CANCEL_URL, json={})

    assert client.cancel_option_order(ORDER_ID) is None
    assert requests(http) == [cancel_request(ORDER_ID), cancel_request(ORDER_ID)]
    assert [record for record in hook.records if record[0] == "401"] == [
        ("401", SYNTHETIC_AUTHORIZATION)
    ]
    assert http.calls[1].request.headers["Authorization"] == RENEWED_AUTHORIZATION


@pytest.mark.parametrize("order_id", REFUSED_IDS)
def test_a_refused_order_id_raises_and_sends_nothing(client: Client, http: HttpMock, order_id: str):
    with pytest.raises(ValueError, match=r"^order_id "):
        client.cancel_option_order(order_id)

    assert http.calls == []


@pytest.mark.parametrize("order_id", NON_STRING_IDS, ids=["None", "int"])
def test_an_order_id_that_isnt_a_string_sends_nothing(
    client: Client, http: HttpMock, order_id: object
):
    with pytest.raises(TypeError, match=r"^order_id must be a string$"):
        client.cancel_option_order(order_id)  # pyright: ignore[reportArgumentType]

    assert http.calls == []


# cancel_all_option_orders: one read of the whole history, then a POST per open order


def test_cancel_all_reads_once_then_cancels_each_open_order_by_id_in_order(
    client: Client, http: HttpMock
):
    first, second = open_order(0), open_order(2)
    register_open_orders(http, first, second)
    for order in (first, second):
        http.post(f"{OPTION_ORDERS_URL}{order['id']}/cancel/", json={})

    orders = client.cancel_all_option_orders()

    assert [order.raw for order in orders] == [first, second]
    assert requests(http) == [
        LISTING_REQUEST,
        WHOLE_READ,
        cancel_request(first["id"]),
        cancel_request(second["id"]),
    ]
    assert bodies(http)[2:] == [b"", b""]


def test_cancel_all_cancels_an_open_order_older_than_the_window_the_open_read_skips(
    client: Client, http: HttpMock
):
    # Robinhood filters by updated_at[gte]: the bounded read leaves the old order out.
    old, recent = open_order(0), open_order(2)
    old["updated_at"] = "2021-03-04T15:00:00.000000Z"
    register_open_orders(http, old, recent)
    http.get(OPTION_ORDERS_URL, query=dict(BOUNDED_READ[2]), json=page(recent))
    for order in (old, recent):
        http.post(f"{OPTION_ORDERS_URL}{order['id']}/cancel/", json={})

    listed = client.get_all_open_option_orders()
    cancelled = client.cancel_all_option_orders()

    assert [order.id for order in listed] == [recent["id"]]
    assert [order.id for order in cancelled] == [old["id"], recent["id"]]
    assert requests(http) == [
        LISTING_REQUEST,
        BOUNDED_READ,
        LISTING_REQUEST,
        WHOLE_READ,
        cancel_request(old["id"]),
        cancel_request(recent["id"]),
    ]


def test_cancel_all_posts_to_the_ids_url_never_to_the_answers_cancel_url(
    client: Client, http: HttpMock
):
    order = open_order(0)
    order["cancel_url"] = f"{OPTION_ORDERS_URL}{ORDER_ID}/cancel/"
    register_open_orders(http, order)
    http.post(f"{OPTION_ORDERS_URL}{order['id']}/cancel/", json={})

    client.cancel_all_option_orders()

    assert requests(http) == [LISTING_REQUEST, WHOLE_READ, cancel_request(order["id"])]


def test_cancel_all_skips_the_orders_with_no_cancel_url(client: Client, http: HttpMock):
    closed, opened = all_orders()[1], open_order(2)
    register_open_orders(http, closed, cancel_url_empty_order(), opened)
    http.post(f"{OPTION_ORDERS_URL}{opened['id']}/cancel/", json={})

    orders = client.cancel_all_option_orders()

    assert [order.id for order in orders] == [opened["id"]]
    assert requests(http) == [LISTING_REQUEST, WHOLE_READ, cancel_request(opened["id"])]


def test_cancel_all_with_no_open_order_returns_nothing_and_posts_nothing(
    client: Client, http: HttpMock
):
    register_open_orders(http)

    assert client.cancel_all_option_orders() == []
    assert requests(http) == [LISTING_REQUEST, WHOLE_READ]


@pytest.mark.parametrize(("reply", "error"), FAILURES)
def test_cancel_all_tries_every_order_after_a_failed_cancel(
    client: Client, http: HttpMock, reply: dict[str, object], error: type[Exception]
):
    orders = [open_order(0), open_order(2), open_order(4)]
    ids = [order["id"] for order in orders]
    register_open_orders(http, *orders)
    http.post(f"{OPTION_ORDERS_URL}{ids[0]}/cancel/", json={})
    http.post(f"{OPTION_ORDERS_URL}{ids[1]}/cancel/", **reply)
    http.post(f"{OPTION_ORDERS_URL}{ids[2]}/cancel/", json={})

    with pytest.raises(CancelAllError) as raised:
        client.cancel_all_option_orders()

    assert (raised.value.cancelled_ids, raised.value.failed_ids) == (
        (ids[0], ids[2]),
        (ids[1],),
    )
    assert type(raised.value.__cause__) is error
    assert requests(http) == [
        LISTING_REQUEST,
        WHOLE_READ,
        *(cancel_request(order_id) for order_id in ids),
    ]


def test_a_cancel_all_cancel_answered_401_is_resent_once_after_renewal(
    client: Client, http: HttpMock
):
    first, second = open_order(0), open_order(2)
    register_open_orders(http, first, second)
    hook = RecordingHook(http, unauthorized=renew)
    install_session_hook(client._state, hook)
    http.post(f"{OPTION_ORDERS_URL}{first['id']}/cancel/", status=401, json={"detail": "x"})
    http.post(f"{OPTION_ORDERS_URL}{first['id']}/cancel/", json={})
    http.post(f"{OPTION_ORDERS_URL}{second['id']}/cancel/", json={})

    cancelled = client.cancel_all_option_orders()

    assert [order.raw for order in cancelled] == [first, second]
    assert requests(http) == [
        LISTING_REQUEST,
        WHOLE_READ,
        cancel_request(first["id"]),
        cancel_request(first["id"]),
        cancel_request(second["id"]),
    ]
    assert [record for record in hook.records if record[0] == "401"] == [
        ("401", SYNTHETIC_AUTHORIZATION)
    ]
    assert http.calls[3].request.headers["Authorization"] == RENEWED_AUTHORIZATION


def test_an_order_listed_twice_is_cancelled_and_returned_once(client: Client, http: HttpMock):
    first, second = open_order(0), open_order(2)
    register_open_orders(http, first, second, dict(first))
    http.post(f"{OPTION_ORDERS_URL}{first['id']}/cancel/", json={})
    http.post(f"{OPTION_ORDERS_URL}{second['id']}/cancel/", json={})

    cancelled = client.cancel_all_option_orders()

    assert [order.raw for order in cancelled] == [first, second]
    assert requests(http) == [
        LISTING_REQUEST,
        WHOLE_READ,
        cancel_request(first["id"]),
        cancel_request(second["id"]),
    ]


def test_an_order_listed_twice_is_named_once_when_its_cancel_fails(client: Client, http: HttpMock):
    first, second = open_order(0), open_order(2)
    register_open_orders(http, first, second, dict(first))
    http.post(f"{OPTION_ORDERS_URL}{first['id']}/cancel/", status=400, json=REFUSAL)
    http.post(f"{OPTION_ORDERS_URL}{second['id']}/cancel/", json={})

    with pytest.raises(CancelAllError) as raised:
        client.cancel_all_option_orders()

    assert (raised.value.cancelled_ids, raised.value.failed_ids) == (
        (second["id"],),
        (first["id"],),
    )
    assert requests(http) == [
        LISTING_REQUEST,
        WHOLE_READ,
        cancel_request(first["id"]),
        cancel_request(second["id"]),
    ]


def test_an_order_filled_between_the_read_and_its_cancel_is_named_failed(
    client: Client, http: HttpMock
):
    # Robinhood refuses the cancel of an order that filled after the history was read.
    orders = [open_order(0), open_order(2), open_order(4)]
    ids = [order["id"] for order in orders]
    register_open_orders(http, *orders)
    http.post(f"{OPTION_ORDERS_URL}{ids[0]}/cancel/", status=400, json=REFUSAL)
    http.post(f"{OPTION_ORDERS_URL}{ids[1]}/cancel/", json={})
    http.post(f"{OPTION_ORDERS_URL}{ids[2]}/cancel/", body=b"")

    with pytest.raises(CancelAllError) as raised:
        client.cancel_all_option_orders()

    error = raised.value
    assert (error.cancelled_ids, error.failed_ids) == ((ids[1], ids[2]), (ids[0],))
    assert (error.method, error.url, error.status, error.body) == (
        "POST",
        REDACTED_CANCEL_URL,
        400,
        REFUSAL,
    )
    assert isinstance(error, RequestFailedError)
    assert not isinstance(error, RequestRefusedError)
    for order_id in ids:
        assert order_id not in str(error)


def test_the_first_of_several_failed_cancels_is_the_cause(client: Client, http: HttpMock):
    orders = [open_order(0), open_order(2), open_order(4)]
    ids = [order["id"] for order in orders]
    register_open_orders(http, *orders)
    http.post(f"{OPTION_ORDERS_URL}{ids[0]}/cancel/", body=httpx2.ReadTimeout("synthetic"))
    http.post(f"{OPTION_ORDERS_URL}{ids[1]}/cancel/", status=400, json=REFUSAL)
    http.post(f"{OPTION_ORDERS_URL}{ids[2]}/cancel/", json={})

    with pytest.raises(CancelAllError) as raised:
        client.cancel_all_option_orders()

    error = raised.value
    assert (error.cancelled_ids, error.failed_ids) == ((ids[2],), (ids[0], ids[1]))
    assert type(error.__cause__) is RequestTimeoutError
    assert str(error).endswith("2 of 3 cancels failed, the first with RequestTimeoutError")
    assert requests(http) == [
        LISTING_REQUEST,
        WHOLE_READ,
        *(cancel_request(order_id) for order_id in ids),
    ]


class UnmappedError(Exception):
    """An exception the request path doesn't turn into a ``RequestFailedError``."""


STOPPED_NOTE = (
    "Cancel-all stopped during a cancel, which may have been accepted."
    " Cancelled: {}. Failed: {}. Not attempted: {}."
    " Run cancel_all_option_orders again with the same account_number to cancel the rest,"
    " or read get_all_option_orders with the same account_number for the orders that still"
    " have a cancel_url."
    " That read raises UnreadableFieldError if any order in the account's history can't be"
    " read, and running cancel_all_option_orders again still works then."
)


def test_an_error_that_isnt_a_request_failure_stops_the_run_at_once(client: Client, http: HttpMock):
    orders = [open_order(0), open_order(2), open_order(4)]
    ids = [order["id"] for order in orders]
    register_open_orders(http, *orders)
    http.post(f"{OPTION_ORDERS_URL}{ids[0]}/cancel/", json={})
    http.post(f"{OPTION_ORDERS_URL}{ids[1]}/cancel/", body=UnmappedError("synthetic"))
    http.post(f"{OPTION_ORDERS_URL}{ids[2]}/cancel/", json={})

    with pytest.raises(UnmappedError):
        client.cancel_all_option_orders()

    assert requests(http) == [
        LISTING_REQUEST,
        WHOLE_READ,
        cancel_request(ids[0]),
        cancel_request(ids[1]),
    ]


def test_an_error_that_stops_the_run_notes_how_many_orders_had_each_outcome(
    client: Client, http: HttpMock
):
    orders = [open_order(n) for n in (0, 2, 4, 5, 6)]
    cancelled, failed, stopped, _, _ = (order["id"] for order in orders)
    register_open_orders(http, *orders)
    http.post(f"{OPTION_ORDERS_URL}{cancelled}/cancel/", json={})
    http.post(f"{OPTION_ORDERS_URL}{failed}/cancel/", status=400, json=REFUSAL)
    http.post(f"{OPTION_ORDERS_URL}{stopped}/cancel/", body=UnmappedError("synthetic"))

    with pytest.raises(UnmappedError) as raised:
        client.cancel_all_option_orders()

    assert raised.value.__notes__ == [STOPPED_NOTE.format(1, 1, 2)]


def test_the_note_of_an_error_that_stops_the_run_gives_the_uncancelled_count(
    client: Client, http: HttpMock
):
    first, second = open_order(0), open_order(2)
    register_open_orders(http, first, open_order_without_id(3), second)
    http.post(f"{OPTION_ORDERS_URL}{first['id']}/cancel/", body=UnmappedError("synthetic"))

    with pytest.raises(UnmappedError) as raised:
        client.cancel_all_option_orders()

    assert raised.value.__notes__ == [f"{STOPPED_NOTE.format(0, 0, 1)} {ONE_UNCANCELLED}."]


def test_an_error_on_the_first_cancel_notes_none_cancelled(client: Client, http: HttpMock):
    first, second = open_order(0), open_order(2)
    register_open_orders(http, first, second)
    http.post(f"{OPTION_ORDERS_URL}{first['id']}/cancel/", body=UnmappedError("synthetic"))

    with pytest.raises(UnmappedError) as raised:
        client.cancel_all_option_orders()

    assert raised.value.__notes__ == [STOPPED_NOTE.format(0, 0, 1)]


def test_a_keyboard_interrupt_raised_inside_the_routine_stops_the_run_with_the_counting_note(
    client: Client, http: HttpMock, monkeypatch: pytest.MonkeyPatch
):
    # The interrupt is raised inside the routine, before the second cancel is sent, where the
    # run's handler sees it and lets it pass to the method's guard, which adds the note.
    orders = [open_order(0), open_order(2), open_order(4)]
    ids = [order["id"] for order in orders]
    register_open_orders(http, *orders)
    http.post(f"{OPTION_ORDERS_URL}{ids[0]}/cancel/", json={})
    real_send_cancel = cancels.send_cancel

    def interrupted(state: ClientState, order_id: str) -> Routine[OptionOrder | None]:
        if order_id == ids[1]:
            raise KeyboardInterrupt
        return (yield from real_send_cancel(state, order_id))

    monkeypatch.setattr(cancels, "send_cancel", interrupted)

    with pytest.raises(KeyboardInterrupt) as raised:
        client.cancel_all_option_orders()

    assert raised.value.__notes__ == [STOPPED_NOTE.format(1, 0, 1)]
    assert requests(http) == [LISTING_REQUEST, WHOLE_READ, cancel_request(ids[0])]


def test_a_cancel_answered_with_its_order_counts_as_cancelled(client: Client, http: HttpMock):
    orders = [open_order(0), open_order(2)]
    register_open_orders(http, *orders)
    for order in orders:
        http.post(f"{OPTION_ORDERS_URL}{order['id']}/cancel/", json={**order, "state": "cancelled"})

    cancelled = client.cancel_all_option_orders()

    assert [order.id for order in cancelled] == [order["id"] for order in orders]


@pytest.mark.parametrize("reply", UNREADABLE_REPLIES)
def test_a_cancel_whose_reply_holds_no_order_with_an_id_is_named_failed(
    client: Client, http: HttpMock, reply: object
):
    orders = [open_order(0), open_order(2), open_order(4)]
    ids = [order["id"] for order in orders]
    register_open_orders(http, *orders)
    http.post(f"{OPTION_ORDERS_URL}{ids[0]}/cancel/", json=cancelled_answer())
    http.post(f"{OPTION_ORDERS_URL}{ids[1]}/cancel/", json=reply)
    http.post(f"{OPTION_ORDERS_URL}{ids[2]}/cancel/", body=b"")

    with pytest.raises(CancelAllError) as raised:
        client.cancel_all_option_orders()

    error = raised.value
    assert (error.cancelled_ids, error.failed_ids) == ((ids[0], ids[2]), (ids[1],))
    cause = error.__cause__
    assert type(cause) is UnexpectedResponseError
    assert (cause.method, cause.url, cause.status, cause.body) == (
        "POST",
        REDACTED_CANCEL_URL,
        200,
        reply,
    )
    assert str(cause).endswith(
        "; the cancel may have been accepted, so read the order back before cancelling it again"
    )
    assert requests(http) == [
        LISTING_REQUEST,
        WHOLE_READ,
        *(cancel_request(order_id) for order_id in ids),
    ]


def test_cancel_all_raises_with_no_post_when_the_read_fails(client: Client, http: HttpMock):
    register_listing(http)
    http.get(OPTION_ORDERS_URL, query=dict(WHOLE_READ[2]), status=500, json={"detail": "x"})

    with pytest.raises(RequestRefusedError) as raised:
        client.cancel_all_option_orders()

    assert raised.value.status == 500
    assert requests(http) == [LISTING_REQUEST, WHOLE_READ]


# An open order cancel-all can't name is counted, and the others are still cancelled


ONE_UNCANCELLED = (
    "1 open order with an id or record that can't be read wasn't cancelled:"
    " cancel it in the Robinhood app"
)


def assert_counted_after_the_cancels(error: CancelAllError, cancelled: list[str]) -> None:
    """``error`` reports one open order left uncancelled and no failed cancel."""
    assert (error.cancelled_ids, error.failed_ids, error.uncancelled) == (tuple(cancelled), (), 1)
    assert (error.method, error.url, error.status, error.body) == (
        "GET",
        OPTION_ORDERS_URL,
        None,
        None,
    )
    assert str(error) == f"Cancel-all failed: GET {OPTION_ORDERS_URL}: {ONE_UNCANCELLED}"
    assert type(error.__cause__) is UnexpectedResponseError
    for order_id in cancelled:
        assert order_id not in str(error)


def test_an_open_order_with_no_id_is_counted_after_the_others_are_cancelled(
    client: Client, http: HttpMock
):
    first, third = open_order(0), open_order(4)
    register_open_orders(http, first, open_order_without_id(2), third)
    for order in (first, third):
        http.post(f"{OPTION_ORDERS_URL}{order['id']}/cancel/", json={})

    with pytest.raises(CancelAllError) as raised:
        client.cancel_all_option_orders()

    assert_counted_after_the_cancels(raised.value, [first["id"], third["id"]])
    assert requests(http) == [
        LISTING_REQUEST,
        WHOLE_READ,
        cancel_request(first["id"]),
        cancel_request(third["id"]),
    ]


# Only the open orders are built: a closed record the model can't read stops nothing


@pytest.mark.parametrize("kind", MALFORMED)
def test_a_malformed_closed_order_leaves_cancel_all_alone(
    client: Client, http: HttpMock, kind: str
):
    closed, opened = malformed(all_orders()[1], kind), open_order(2)
    register_open_orders(http, closed, opened)
    http.post(f"{OPTION_ORDERS_URL}{opened['id']}/cancel/", json={})

    orders = client.cancel_all_option_orders()

    assert [order.raw for order in orders] == [opened]
    assert requests(http) == [LISTING_REQUEST, WHOLE_READ, cancel_request(opened["id"])]


def unreadable_open_item(kind: str) -> Any:
    """An open order the model can't read the way ``kind`` names, or an item that isn't one.

    ``"not-an-object"`` is a list item that isn't a JSON object, and ``"cancel-url"`` an order
    whose ``cancel_url`` is a list: neither can be shown closed. ``"id"`` is an order whose id
    can't name an order.
    """
    if kind == "not-an-object":
        return "synthetic"
    if kind == "cancel-url":
        order = open_order(4)
        order["cancel_url"] = ["synthetic"]
        return order
    if kind == "id":
        order = open_order(4)
        order["id"] = "../synthetic"
        return order
    return malformed(open_order(4), kind)


UNREADABLE_OPEN = [*UNREADABLE, "not-an-object", "cancel-url", "id"]


@pytest.mark.parametrize("kind", UNREADABLE_OPEN)
def test_an_unreadable_open_order_on_a_later_page_is_counted_after_the_others_are_cancelled(
    client: Client, http: HttpMock, kind: str
):
    first, last = open_order(0), open_order(2)
    register_listing(http)
    http.get(OPTION_ORDERS_URL, query=account_query(), json=page(first, link=PAGE_2_URL))
    http.get(
        OPTION_ORDERS_URL,
        query={"cursor": "synthetic-2"},
        json=page(unreadable_open_item(kind), last),
    )
    for order in (first, last):
        http.post(f"{OPTION_ORDERS_URL}{order['id']}/cancel/", json={})

    with pytest.raises(CancelAllError) as raised:
        client.cancel_all_option_orders()

    assert_counted_after_the_cancels(raised.value, [first["id"], last["id"]])
    assert requests(http) == [
        LISTING_REQUEST,
        WHOLE_READ,
        ("GET", OPTION_ORDERS_URL, {"cursor": "synthetic-2"}),
        cancel_request(first["id"]),
        cancel_request(last["id"]),
    ]


def test_the_uncancelled_count_joins_the_failed_cancels(client: Client, http: HttpMock):
    first, second = open_order(0), open_order(2)
    register_open_orders(
        http, first, open_order_without_id(3), second, unreadable_open_item("decimal")
    )
    http.post(f"{OPTION_ORDERS_URL}{first['id']}/cancel/", status=400, json=REFUSAL)
    http.post(f"{OPTION_ORDERS_URL}{second['id']}/cancel/", json={})

    with pytest.raises(CancelAllError) as raised:
        client.cancel_all_option_orders()

    error = raised.value
    assert (error.cancelled_ids, error.failed_ids, error.uncancelled) == (
        (second["id"],),
        (first["id"],),
        2,
    )
    assert (error.method, error.url, error.status) == ("POST", REDACTED_CANCEL_URL, 400)
    assert type(error.__cause__) is RequestRefusedError
    assert str(error).endswith(
        "1 of 2 cancels failed, the first with RequestRefusedError; 2 open orders with an id"
        " or record that can't be read weren't cancelled: cancel them in the Robinhood app"
    )
    assert requests(http) == [
        LISTING_REQUEST,
        WHOLE_READ,
        cancel_request(first["id"]),
        cancel_request(second["id"]),
    ]
