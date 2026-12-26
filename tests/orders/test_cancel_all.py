"""The one cancel-all run, its stop note and its interrupt guard, driven by a fake area.

The fake area's cancels yield no effect, so a run is driven by one ``next``: it returns through
``StopIteration`` or raises what the run raises.
"""

import asyncio
import inspect
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any, TypeVar, cast

import pytest

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._models.base import UnreadableFieldError
from greenrobin_stocks._orders import cancel_all
from greenrobin_stocks._orders.cancel_all import (
    CancelAllNames,
    CancelAllProgress,
    OpenOrders,
    OrderOwner,
    noting_interrupt,
    run,
    sort_open_orders,
)
from greenrobin_stocks._request import (
    CancelAllError,
    JSONValue,
    RequestRefusedError,
    UnexpectedResponseError,
)
from tests.support import ANSWER_CLAUSE, BUG_PATTERN

pytestmark = pytest.mark.unit

_T = TypeVar("_T")

URL = "https://api.robinhood.com/orders/"
STATE = cast("ClientState", object())
ACCOUNT = "5QR24141"
OTHER = "9ZZ00000"

STOCK_NAMES = CancelAllNames(
    method="cancel_all_stock_orders",
    account_number=True,
    read="get_all_stock_orders",
    still_open="still have a cancel URL",
    caveat="history",
    orders_url=URL,
)
CRYPTO_NAMES = CancelAllNames(
    method="cancel_all_crypto_orders",
    account_number=False,
    read="get_all_open_crypto_orders",
    still_open="still stand",
    caveat=None,
    orders_url=URL,
)


class _KeysRefusedError(RequestRefusedError):
    """A stop kind that is also a ``RequestFailedError``, as the official API's 401 is."""


KEYS_SENTENCE = (
    "Cancel-all stopped when a cancel was answered 401, so the cancels left weren't sent."
)
API_NAMES = CancelAllNames(
    method="cancel_all_crypto_api_orders",
    account_number=False,
    read="get_all_open_crypto_api_orders",
    still_open="still stand",
    caveat="settling",
    orders_url=URL,
    stops=((_KeysRefusedError, KEYS_SENTENCE),),
)


@dataclass(frozen=True)
class _Order:
    id: str | None
    account: str | None


def _build(item: JSONValue) -> _Order:
    """Build like a model: refuse a non-object or one marked unreadable."""
    if not isinstance(item, dict) or item.get("unreadable"):
        raise UnreadableFieldError(model="_Order", path=None, expected="a readable order")
    order_id, account = item.get("id"), item.get("account")
    return _Order(
        order_id if isinstance(order_id, str) else None,
        account if isinstance(account, str) else None,
    )


def _order_id(order: _Order) -> str | None:
    return order.id if order.id and order.id.isalnum() else None


def _item(order_id: str | None, account: str | None = ACCOUNT) -> dict[str, Any]:
    return {"id": order_id, "account": account}


def _sorted(items: Iterable[JSONValue], *, accounts: bool = True) -> OpenOrders[_Order]:
    return sort_open_orders(
        (((ACCOUNT,), item) for item in items),
        build=_build,
        order_id=_order_id,
        account=(lambda order: order.account) if accounts else None,
        listed=(ACCOUNT, OTHER) if accounts else (),
    )


def _failure(order_id: str) -> RequestRefusedError:
    return RequestRefusedError(method="POST", url=f"{URL}{order_id}/cancel/", status=400)


class _Area:
    """A fake area's cancel: records each id sent and raises what ``outcomes`` gives it."""

    def __init__(self, outcomes: Mapping[str, BaseException] | None = None) -> None:
        self.outcomes = dict(outcomes or {})
        self.sent: list[str] = []

    def send(self, state: ClientState, order_id: str) -> Routine[object]:
        assert state is STATE
        self.sent.append(order_id)
        yield from ()
        if order_id in self.outcomes:
            raise self.outcomes[order_id]
        return {"id": order_id}


def _drive(routine: Routine[_T]) -> _T:
    try:
        next(routine)
    except StopIteration as stop:
        return cast("_T", stop.value)
    pytest.fail("the fake area's cancels yield no effect")


def _run(
    open_orders: OpenOrders[_Order],
    area: _Area,
    names: CancelAllNames = STOCK_NAMES,
    progress: CancelAllProgress | None = None,
) -> list[_Order]:
    return _drive(run(STATE, open_orders, area.send, names, progress or CancelAllProgress()))


# The run: the order sent, failures counted, stops


def test_each_named_order_is_sent_once_in_read_order_and_returned_as_read() -> None:
    area = _Area()
    open_orders = _sorted([_item("a1"), _item("b2"), _item("a1"), _item("c3")])

    returned = _run(open_orders, area)

    assert area.sent == ["a1", "b2", "c3"]
    assert returned == [_Order("a1", ACCOUNT), _Order("b2", ACCOUNT), _Order("c3", ACCOUNT)]


def test_no_open_order_sends_nothing_and_returns_empty() -> None:
    area = _Area()

    assert _run(_sorted([]), area) == []
    assert area.sent == []


def test_a_request_failure_counts_as_failed_and_the_rest_are_tried() -> None:
    first, second = _failure("b2"), _failure("c3")
    area = _Area({"b2": first, "c3": second})

    with pytest.raises(CancelAllError) as raised:
        _run(_sorted([_item("a1"), _item("b2"), _item("c3"), _item("d4")]), area)

    assert area.sent == ["a1", "b2", "c3", "d4"]
    assert raised.value.cancelled_ids == ("a1", "d4")
    assert raised.value.failed_ids == ("b2", "c3")
    assert raised.value.uncancelled == 0
    assert raised.value.__cause__ is first


def test_another_exception_stops_the_run_at_once_with_the_note() -> None:
    error = ValueError("synthetic")
    area = _Area({"b2": _failure("b2"), "c3": error})

    with pytest.raises(ValueError, match="synthetic") as raised:
        _run(_sorted([_item("a1"), _item("b2"), _item("c3"), _item("d4"), _item("e5")]), area)

    assert raised.value is error
    assert area.sent == ["a1", "b2", "c3"]
    assert raised.value.__notes__ == [
        "Cancel-all stopped during a cancel, which may have been accepted."
        " Cancelled: 1. Failed: 1. Not attempted: 2."
        " Run cancel_all_stock_orders again with the same account_number to cancel the rest,"
        " or read get_all_stock_orders with the same account_number for the orders that still"
        " have a cancel URL."
        " That read raises UnreadableFieldError if any order in the account's history can't be"
        " read, and running cancel_all_stock_orders again still works then."
    ]


def test_a_declared_stop_kind_stops_with_its_sentence_though_it_is_a_request_failure() -> None:
    refused = _KeysRefusedError(method="POST", url=f"{URL}b2/cancel/", status=401)
    area = _Area({"b2": refused})

    with pytest.raises(_KeysRefusedError) as raised:
        _run(_sorted([_item("a1"), _item("b2"), _item("c3")], accounts=False), area, API_NAMES)

    assert area.sent == ["a1", "b2"]
    assert raised.value.__notes__ == [
        f"{KEYS_SENTENCE} Cancelled: 1. Failed: 0. Not attempted: 1."
        " Run cancel_all_crypto_api_orders again to cancel the rest, or read"
        " get_all_open_crypto_api_orders for the orders that still stand."
        " An order whose cancel was just taken may still read open for a few seconds,"
        " so read again after a moment."
    ]


def test_a_request_failure_not_of_a_stop_kind_still_counts_as_failed_where_stops_are_declared() -> (
    None
):
    area = _Area({"a1": _failure("a1")})

    with pytest.raises(CancelAllError) as raised:
        _run(_sorted([_item("a1"), _item("b2")], accounts=False), area, API_NAMES)

    assert (raised.value.cancelled_ids, raised.value.failed_ids) == (("b2",), ("a1",))


# The run: the account check


@pytest.mark.parametrize(
    "account",
    [OTHER, None, "not an account"],
    ids=["another-listed-account", "no-account", "not-a-listed-number"],
)
def test_an_open_order_of_an_account_not_asked_for_refuses_the_run_before_any_cancel(
    account: str | None,
) -> None:
    stray = _item("b2", account)
    area = _Area()

    with pytest.raises(UnexpectedResponseError) as raised:
        _run(_sorted([_item("a1"), stray]), area)

    assert area.sent == []
    assert raised.value.body == stray
    assert raised.value.url == URL
    assert str(raised.value).endswith(
        "an open order names no account, or an account not asked for; no order was cancelled"
        f"; {ANSWER_CLAUSE}"
    )
    assert ACCOUNT not in str(raised.value)


def test_an_unnamed_readable_order_of_another_account_refuses_the_run_too() -> None:
    area = _Area()

    with pytest.raises(UnexpectedResponseError):
        _run(_sorted([_item("a1"), _item(None, OTHER)]), area)

    assert area.sent == []


def test_an_order_naming_an_asked_account_in_another_letter_case_passes() -> None:
    area = _Area()

    _run(_sorted([_item("a1", ACCOUNT.lower())]), area)

    assert area.sent == ["a1"]


def test_an_area_without_accounts_checks_none() -> None:
    area = _Area()

    _run(_sorted([_item("a1", None)], accounts=False), area, CRYPTO_NAMES)

    assert area.sent == ["a1"]


# The run: open orders it can't name


def test_unnamed_records_end_the_run_with_their_records_in_the_failure() -> None:
    no_id = _item(None)
    unreadable: JSONValue = {"id": "x9", "unreadable": True}
    area = _Area()

    with pytest.raises(CancelAllError) as raised:
        _run(_sorted([_item("a1"), no_id, unreadable, dict(no_id)]), area)

    assert area.sent == ["a1"]
    assert raised.value.cancelled_ids == ("a1",)
    assert raised.value.uncancelled == 2
    cause = raised.value.__cause__
    assert isinstance(cause, UnexpectedResponseError)
    assert (cause.method, cause.url, cause.body) == ("GET", URL, [no_id, unreadable])
    assert str(cause).endswith(
        f": open orders with an id or record that can't be read weren't cancelled; {ANSWER_CLAUSE}"
    )


def test_without_accounts_an_unnamed_order_listed_twice_counts_once_and_is_the_body_once() -> None:
    no_id = _item(None)
    area = _Area()

    with pytest.raises(CancelAllError) as raised:
        _run(_sorted([no_id, dict(no_id)], accounts=False), area, CRYPTO_NAMES)

    assert raised.value.uncancelled == 1
    cause = raised.value.__cause__
    assert isinstance(cause, UnexpectedResponseError)
    assert cause.body == [no_id]


def test_a_failed_cancel_is_the_cause_even_with_unnamed_orders() -> None:
    failure = _failure("a1")
    area = _Area({"a1": failure})

    with pytest.raises(CancelAllError) as raised:
        _run(_sorted([_item("a1"), _item(None)]), area)

    assert raised.value.__cause__ is failure
    assert raised.value.uncancelled == 1


# The sort


def test_the_sort_keeps_two_equal_unnamed_records_once() -> None:
    no_id = _item(None)

    open_orders = _sorted([no_id, {"account": ACCOUNT, "id": None}, _item("a1")])

    assert open_orders.unnamed == 1
    assert open_orders.unnamed_records == (no_id,)
    assert list(open_orders.by_id) == ["a1"]


def test_the_sort_keeps_two_equal_unnamed_records_once_without_accounts() -> None:
    no_id = _item(None)

    open_orders = _sorted([no_id, dict(no_id), _item("a1")], accounts=False)

    assert (open_orders.unnamed, open_orders.unnamed_records) == (1, (no_id,))


def test_the_sort_tells_records_apart_by_their_json() -> None:
    first: JSONValue = {"id": None, "n": 1}
    second: JSONValue = {"id": None, "n": 1.0}

    open_orders = _sorted([first, second], accounts=False)

    assert open_orders.unnamed_records == (first, second)


def test_the_sort_records_the_owner_of_every_readable_order_and_keeps_a_named_id_once() -> None:
    first, again, no_id = _item("a1"), _item("a1", OTHER), _item(None)

    open_orders = _sorted([first, again, no_id, {"unreadable": True}])

    assert open_orders.by_id == {"a1": _Order("a1", ACCOUNT)}
    assert open_orders.owners == (
        OrderOwner(ACCOUNT, (ACCOUNT,), first),
        OrderOwner(OTHER, (ACCOUNT,), again),
        OrderOwner(ACCOUNT, (ACCOUNT,), no_id),
    )
    assert open_orders.listed == (ACCOUNT, OTHER)


def test_the_sort_records_no_owner_without_accounts() -> None:
    assert _sorted([_item("a1")], accounts=False).owners == ()


# The note


def _note(names: CancelAllNames, **counts: Any) -> str:
    return cancel_all._stopped_note(
        names,
        cancelled=counts.get("cancelled", 1),
        failed=counts.get("failed", 1),
        untried=counts.get("untried", 2),
        uncancelled=counts.get("uncancelled", 0),
        stop=counts.get("stop"),
    )


def test_the_note_without_account_number_or_caveat() -> None:
    assert _note(CRYPTO_NAMES) == (
        "Cancel-all stopped during a cancel, which may have been accepted."
        " Cancelled: 1. Failed: 1. Not attempted: 2."
        " Run cancel_all_crypto_orders again to cancel the rest, or read"
        " get_all_open_crypto_orders for the orders that still stand."
    )


@pytest.mark.parametrize(
    ("uncancelled", "ending"),
    [
        (0, "again still works then."),
        (
            1,
            "again still works then. 1 open order with an id or record that can't be read"
            " wasn't cancelled: cancel it in the Robinhood app.",
        ),
        (2, "again still works then. 2 open orders with an id or record"),
    ],
    ids=["none", "one", "two"],
)
def test_the_note_ends_with_the_orders_it_couldnt_name(uncancelled: int, ending: str) -> None:
    note = _note(STOCK_NAMES, uncancelled=uncancelled)

    assert ending in note
    assert note.endswith(".")
    assert note.count("Robinhood app") == min(uncancelled, 1)


def test_the_note_opens_with_a_stop_sentence_when_given() -> None:
    note = _note(API_NAMES, stop=KEYS_SENTENCE)

    assert note.startswith(f"{KEYS_SENTENCE} Cancelled: 1.")
    assert "may have been accepted" not in note


def test_the_history_caveat_is_written_once_in_the_module_and_given_by_a_history_note() -> None:
    source = inspect.getsource(cancel_all)

    assert source.count("history can't be read") == 1
    assert "if any order in the account's history can't be read" in _note(STOCK_NAMES)
    assert "history" not in _note(API_NAMES)
    assert "history" not in _note(CRYPTO_NAMES)


def test_the_note_names_no_order_id_or_account_number() -> None:
    area = _Area({"b2": ValueError("synthetic")})

    with pytest.raises(ValueError, match="synthetic") as raised:
        _run(_sorted([_item("a1"), _item("b2"), _item(None)]), area)

    (note,) = raised.value.__notes__
    assert not any(value in note for value in ("a1", "b2", ACCOUNT, OTHER))
    assert "Cancelled: 1. Failed: 0. Not attempted: 0." in note


@pytest.mark.parametrize(
    ("failed", "stopped", "counts"),
    [
        ((), "a1", "Cancelled: 0. Failed: 0. Not attempted: 2."),
        (("a1",), "b2", "Cancelled: 0. Failed: 1. Not attempted: 1."),
        (("b2",), "c3", "Cancelled: 1. Failed: 1. Not attempted: 0."),
    ],
    ids=["first", "middle", "last"],
)
def test_the_note_counts_the_cancel_it_stopped_during_in_none(
    failed: tuple[str, ...], stopped: str, counts: str
) -> None:
    outcomes: dict[str, BaseException] = {order_id: _failure(order_id) for order_id in failed}
    area = _Area({**outcomes, stopped: ValueError("synthetic")})

    with pytest.raises(ValueError, match="synthetic") as raised:
        _run(_sorted([_item("a1"), _item("b2"), _item("c3")]), area)

    assert counts in raised.value.__notes__[0]


def test_the_progress_has_no_note_before_its_run_starts() -> None:
    with pytest.raises(RuntimeError, match=f"^the cancel-all run hasn't started; {BUG_PATTERN}$"):
        CancelAllProgress().note()


# The guard


def _started(total: int = 3, uncancelled: int = 0) -> CancelAllProgress:
    progress = CancelAllProgress()
    progress.start(STOCK_NAMES, total=total, uncancelled=uncancelled)
    return progress


def test_an_interrupt_while_a_cancel_is_out_gets_the_note_and_is_the_same_object() -> None:
    progress = _started(total=4, uncancelled=1)
    progress.attempt()
    progress.cancelled_one("a1")
    progress.attempt()
    interrupt = KeyboardInterrupt()

    with pytest.raises(KeyboardInterrupt) as raised, noting_interrupt(progress):
        raise interrupt

    assert raised.value is interrupt
    (note,) = raised.value.__notes__
    assert note.startswith(
        "Cancel-all stopped during a cancel, which may have been accepted."
        " Cancelled: 1. Failed: 0. Not attempted: 2."
    )
    assert note.endswith("cancel it in the Robinhood app.")


def test_an_interrupt_after_a_failed_cancel_counts_it_failed() -> None:
    progress = _started()
    progress.attempt()
    progress.failed_one("a1", _failure("a1"))

    with pytest.raises(KeyboardInterrupt) as raised, noting_interrupt(progress):
        raise KeyboardInterrupt

    assert "Cancelled: 0. Failed: 1. Not attempted: 2." in raised.value.__notes__[0]


@pytest.mark.parametrize("when", ["unstarted", "started", "finished"])
def test_an_interrupt_outside_the_loop_gets_no_note(when: str) -> None:
    progress = CancelAllProgress()
    if when != "unstarted":
        progress = _started()
    if when == "finished":
        for order_id in ("a1", "b2", "c3"):
            progress.attempt()
            progress.cancelled_one(order_id)
        progress.finish()

    with pytest.raises(KeyboardInterrupt) as raised, noting_interrupt(progress):
        raise KeyboardInterrupt

    assert not hasattr(raised.value, "__notes__")


def test_another_exception_passes_the_guard_without_a_note() -> None:
    progress = _started()
    progress.attempt()

    with pytest.raises(ValueError, match="synthetic") as raised, noting_interrupt(progress):
        raise ValueError("synthetic")

    assert not hasattr(raised.value, "__notes__")


def test_an_interrupt_from_a_cancel_inside_the_run_is_noted_by_the_guard() -> None:
    interrupt = KeyboardInterrupt()
    area = _Area({"b2": interrupt})
    progress = CancelAllProgress()

    with pytest.raises(KeyboardInterrupt) as raised, noting_interrupt(progress):
        _run(_sorted([_item("a1"), _item("b2"), _item("c3")]), area, progress=progress)

    assert raised.value is interrupt
    assert len(raised.value.__notes__) == 1
    assert "Cancelled: 1. Failed: 0. Not attempted: 1." in raised.value.__notes__[0]
    assert area.sent == ["a1", "b2"]


def test_a_cancelled_task_awaited_inside_the_guard_reaches_its_awaiter_with_the_note() -> None:
    progress = _started()

    async def cancel_all_call(sent: asyncio.Event) -> None:
        with noting_interrupt(progress):
            progress.attempt()
            sent.set()
            await asyncio.Event().wait()

    async def main() -> BaseException:
        sent = asyncio.Event()
        task = asyncio.create_task(cancel_all_call(sent))
        await sent.wait()
        task.cancel()
        try:
            await task
        except asyncio.CancelledError as cancelled:
            return cancelled
        pytest.fail("the task wasn't cancelled")

    cancelled = asyncio.run(main())

    assert isinstance(cancelled, asyncio.CancelledError)
    assert "Cancelled: 0. Failed: 0. Not attempted: 2." in cancelled.__notes__[0]
