"""The final-gate tool's output kinds: step lines, the approval screen and the reason line.

The fixed lines are written out here, not read from the module, so a changed word fails. The
account number, token and message are planted values: the screen and the reason line must show
the account number only as ``{id}``, and nothing may show the token or an exception's own
message.
"""

from decimal import Decimal

import httpx2
import pytest

from greenrobin_stocks import (
    ConnectionFailedError,
    CryptoOrder,
    RequestRefusedError,
    RequestTimeoutError,
    RetryLaterError,
    StockOrder,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from greenrobin_stocks._crypto.placement import ORDERS_URL as CRYPTO_ORDERS_URL
from greenrobin_stocks._crypto.placement import PLACED_OUTCOME, order_of_reply
from greenrobin_stocks._models.base import build
from greenrobin_stocks._request import JSONValue
from greenrobin_stocks._request.entries import Answer
from tests.integration.final_gate.output import (
    DECLINED,
    FILLED,
    HELD,
    NO_REASON_TEXT,
    PARKED,
    REASON_PREFIX,
    RESTED,
    SCREEN_CLOSE,
    SCREEN_OPEN,
    GateAccount,
    OrderCall,
    Screen,
    call_screen,
    closing_lines,
    error_kind,
    mask_account,
    reason_line,
    reason_text,
    rejected,
    request_screen,
    skipped,
    step_line,
    stop_lines,
)

pytestmark = pytest.mark.unit

ACCOUNT = "7KX93021"
TOKEN = "tok-Hq4Zs"  # noqa: S105 -- synthetic
MESSAGE = "msg-Rb8Ny"
ORDERS_URL = "https://api.robinhood.com/orders/"
ACCOUNT_URL = f"https://api.robinhood.com/accounts/{ACCOUNT}/"

OPEN = "----- approval screen -----"
CLOSE = "----- end of approval screen -----"
PROMPT = "type approve to send it; anything else declines it"
CANCEL_NOTE = "it is cancelled at once after it rests"
NO_REQUEST_NOTE = "the library is expected to raise before sending: it builds no request"


def refused(body: object, *, status: int = 400) -> RequestRefusedError:
    return RequestRefusedError(method="POST", url=ORDERS_URL, status=status, body=body)


def order_request(url: str = ORDERS_URL) -> httpx2.Request:
    return httpx2.Request(
        "POST",
        url,
        json={"account": ACCOUNT_URL, "symbol": "AAPL", "price": "0.50", "quantity": "1"},
        headers={"Authorization": f"Bearer {TOKEN}"},
    )


def screen(*, most_cost: Decimal | None = None, cancel_at_once: bool = False) -> Screen:
    return Screen(
        step="limit buy",
        account=GateAccount(ACCOUNT, "margin", ()),
        most_cost=most_cost,
        cancel_at_once=cancel_at_once,
    )


def test_fixed_lines_are_the_plans_words() -> None:
    assert (SCREEN_OPEN, SCREEN_CLOSE) == (OPEN, CLOSE)
    assert REASON_PREFIX == "reason: "
    assert NO_REASON_TEXT == "no reason text"


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (
            {"price": ["Prices can't be more than 4 decimal places."]},
            "price: Prices can't be more than 4 decimal places.",
        ),
        ({"non_field_errors": ["Invalid limit order."]}, "non_field_errors: Invalid limit order."),
        (
            {
                "account_id": ["This field may not be null."],
                "quantity": ["Too small.", "Off step."],
            },
            "account_id: This field may not be null.; quantity: Too small.; Off step.",
        ),
        ({"zeta": "first", "alpha": "second"}, "zeta: first; alpha: second"),
        (
            {"code": 400, "detail": "Bad order.", "nested": {"x": "y"}, "items": [1, "kept"]},
            "detail: Bad order.; items: kept",
        ),
        (["first reason", "second reason"], "first reason; second reason"),
        (["kept", 3, None, {"x": "y"}], "kept"),
        ("Service unavailable", "Service unavailable"),
        ({"detail": "line one\nline two"}, "detail: line one line two"),
        ("line one\r\nline two", "line one line two"),
    ],
    ids=[
        "field-keyed-list",
        "non-field-errors",
        "several-keys-and-items",
        "key-order-kept",
        "non-text-values-skipped",
        "list",
        "list-non-text-skipped",
        "text",
        "line-break-in-mapping",
        "line-break-in-text",
    ],
)
def test_reason_text_reads_each_body_shape(body: object, expected: str) -> None:
    assert reason_text(body) == expected


@pytest.mark.parametrize(
    "body",
    ["", "   ", None, {}, [], {"code": 500}, {"detail": ""}, [1, 2], {"errors": [None, 4]}],
    ids=["empty", "blank", "none", "empty-map", "empty-list", "no-text-value", "empty-value",
         "list-no-text", "list-value-no-text"],
)  # fmt: skip
def test_reason_text_without_text_is_the_fixed_text(body: object) -> None:
    assert reason_text(body) == "no reason text"


def test_reason_line_masks_the_account_number() -> None:
    exc = refused({"account": [f"Account {ACCOUNT} can't trade; see {ACCOUNT_URL}"]})

    line = reason_line(exc, GateAccount(ACCOUNT, "margin", ()))

    assert line == (
        "reason: account: Account {id} can't trade; see https://api.robinhood.com/accounts/{id}/"
    )


def test_reason_line_for_retry_later_reads_its_body() -> None:
    exc = RetryLaterError(method="POST", url=ORDERS_URL, status=429, body={"detail": "Slow down."})

    assert reason_line(exc, GateAccount(ACCOUNT, "margin", ())) == "reason: detail: Slow down."


def test_reason_line_for_an_empty_body_is_the_fixed_text() -> None:
    assert reason_line(refused(""), GateAccount(ACCOUNT, "margin", ())) == "reason: no reason text"


@pytest.mark.parametrize(
    "exc",
    [
        RequestTimeoutError(method="POST", url=ORDERS_URL),
        ConnectionFailedError(method="POST", url=ORDERS_URL),
        UnexpectedResponseError(method="POST", url=ORDERS_URL, status=200, body={"detail": "x"}),
        ValueError(f"{MESSAGE} {ACCOUNT}"),
    ],
    ids=["timeout", "connection", "unexpected-answer", "not-a-request-error"],
)
def test_reason_line_is_none_without_robinhoods_refusal(exc: BaseException) -> None:
    assert reason_line(exc, GateAccount(ACCOUNT, "margin", ())) is None


class MessageRefusedError(RequestRefusedError):
    def __str__(self) -> str:
        return MESSAGE


def test_reason_line_never_holds_the_exceptions_message() -> None:
    exc = MessageRefusedError(method="POST", url=ORDERS_URL, status=400, body={"price": ["Off."]})
    exc.args = (MESSAGE,)

    line = reason_line(exc, GateAccount(ACCOUNT, "margin", ()))

    assert line == "reason: price: Off."
    assert MESSAGE not in str(line)


def test_reason_line_holds_no_part_of_the_real_message() -> None:
    exc = refused({"price": ["Off."]})

    line = str(reason_line(exc, GateAccount(ACCOUNT, "margin", ())))

    assert str(exc) not in line
    assert "Robinhood refused" not in line


def test_mask_account_replaces_every_occurrence_and_nothing_else() -> None:
    text = f"accounts/{ACCOUNT}/ positions/123/ {ACCOUNT}9 x{ACCOUNT}"

    assert (
        mask_account(text, GateAccount(ACCOUNT, "margin", ()))
        == "accounts/{id}/ positions/123/ {id}9 x{id}"
    )


def test_mask_account_with_an_empty_number_changes_nothing() -> None:
    assert mask_account("accounts/123/", GateAccount("", "margin", ())) == "accounts/123/"


def test_request_screen_shows_the_request_as_sent_with_the_account_masked() -> None:
    request = order_request()

    lines = request_screen(request, screen(most_cost=Decimal("0.50"), cancel_at_once=True))

    assert lines == [
        OPEN,
        "step: limit buy",
        "account type: margin",
        "request: POST https://api.robinhood.com/orders/",
        'body: {"account":"https://api.robinhood.com/accounts/{id}/","symbol":"AAPL",'
        '"price":"0.50","quantity":"1"}',
        "most it can cost: 0.50",
        CANCEL_NOTE,
        PROMPT,
        CLOSE,
    ]
    assert lines[4].removeprefix("body: ").replace("{id}", ACCOUNT) == request.content.decode()


def test_request_screen_shows_no_header_and_no_account_number() -> None:
    lines = request_screen(order_request(), screen(most_cost=Decimal(1), cancel_at_once=True))

    shown = "\n".join(lines)
    assert TOKEN not in shown
    assert "Bearer" not in shown
    assert "Authorization" not in shown
    assert ACCOUNT not in shown


def test_request_screen_masks_the_account_number_in_the_url() -> None:
    url = f"https://api.robinhood.com/accounts/{ACCOUNT}/orders/?ref={ACCOUNT}"

    lines = request_screen(order_request(url), screen())

    assert lines[3] == "request: POST https://api.robinhood.com/accounts/{id}/orders/?ref={id}"


def test_request_screen_without_cost_or_cancel_has_neither_line() -> None:
    lines = request_screen(order_request(), screen())

    assert lines[:4] == [
        OPEN,
        "step: limit buy",
        "account type: margin",
        f"request: POST {ORDERS_URL}",
    ]
    assert lines[4].startswith("body: ")
    assert lines[5:] == [PROMPT, CLOSE]


def test_request_screen_shows_the_cost_without_the_cancel_note() -> None:
    lines = request_screen(order_request(), screen(most_cost=Decimal("35.00")))

    assert lines[5:] == ["most it can cost: 35.00", PROMPT, CLOSE]


def test_call_screen_shows_the_call_and_says_no_request_is_built() -> None:
    call = OrderCall(
        method="order_buy_crypto_limit",
        pair="BTC-USD",
        quantity=Decimal("1E-7"),
        limit_price=Decimal("15000.00"),
    )
    gate_screen = Screen(
        step="no crypto account check",
        account=GateAccount(ACCOUNT, "cash", ()),
        most_cost=Decimal("0.0015"),
        cancel_at_once=False,
    )

    lines = call_screen(call, gate_screen)

    assert lines == [
        OPEN,
        "step: no crypto account check",
        "account type: cash",
        "call: order_buy_crypto_limit(BTC-USD, quantity 0.0000001, limit price 15000.00)",
        NO_REQUEST_NOTE,
        "most it can cost: 0.0015",
        PROMPT,
        CLOSE,
    ]


def test_call_screen_with_the_cancel_note_and_no_cost() -> None:
    call = OrderCall(method="m", pair="P", quantity=Decimal(1), limit_price=Decimal(2))
    gate_screen = Screen(
        step="s", account=GateAccount(ACCOUNT, "cash", ()), most_cost=None, cancel_at_once=True
    )

    assert call_screen(call, gate_screen)[4:] == [NO_REQUEST_NOTE, CANCEL_NOTE, PROMPT, CLOSE]


def test_a_screen_cancelled_at_once_cant_also_name_a_later_step() -> None:
    with pytest.raises(ValueError, match="not both"):
        Screen(
            "s",
            GateAccount(ACCOUNT, "cash", ()),
            None,
            cancel_at_once=True,
            cancelled_by="crypto API cancel",
        )


def test_request_screen_names_the_later_step_that_cancels_a_resting_order() -> None:
    gate_screen = Screen(
        step="crypto API limit buy",
        account=GateAccount(ACCOUNT, "cash", ()),
        most_cost=Decimal("0.50"),
        cancel_at_once=False,
        cancelled_by="crypto API cancel",
    )

    lines = request_screen(order_request(), gate_screen)

    assert lines[5:] == [
        "most it can cost: 0.50",
        "it rests until the crypto API cancel step cancels it",
        PROMPT,
        CLOSE,
    ]


@pytest.mark.parametrize(
    ("outcome", "expected"),
    [
        (RESTED, "limit buy: rested, cancel confirmed"),
        (FILLED, "limit buy: filled"),
        (HELD, "limit buy: held"),
        (PARKED, "limit buy: parked"),
        (DECLINED, "limit buy: declined"),
        (skipped("settled cash short"), "limit buy: skipped, settled cash short"),
    ],
)
def test_step_line_names_the_step_and_its_outcome(outcome: str, expected: str) -> None:
    assert step_line("limit buy", outcome) == expected


class StatusError(Exception):
    def __init__(self, status: object) -> None:
        super().__init__(MESSAGE)
        self.status = status


@pytest.mark.parametrize(
    ("exc", "expected"),
    [
        (refused({"price": ["Off."]}), "rejected, RequestRefusedError, status 400"),
        (StatusError(503), "rejected, StatusError, status 503"),
        (StatusError(True), "rejected, StatusError, no status"),
        (StatusError("400"), "rejected, StatusError, no status"),
        (
            RequestTimeoutError(method="POST", url=ORDERS_URL),
            "rejected, RequestTimeoutError, no status",
        ),
        (ValueError(MESSAGE), "rejected, ValueError, no status"),
    ],
    ids=["int-status", "other-int-status", "bool-status", "text-status", "no-answer", "no-status"],
)
def test_rejected_gives_class_and_status_by_the_report_rule(
    exc: BaseException, expected: str
) -> None:
    outcome = rejected(exc)

    assert outcome == expected
    assert MESSAGE not in outcome


def test_stop_lines_give_cause_then_the_lists_by_step_name() -> None:
    lines = stop_lines(
        "stop-limit buy",
        "RequestRefusedError, status 400",
        still_open=["limit buy", "limit sell"],
        unfinished=["penny round trip"],
    )

    assert lines == [
        "stopped at stop-limit buy: RequestRefusedError, status 400",
        "still open: limit buy, limit sell",
        "round trip unfinished: penny round trip",
    ]


def test_stop_lines_without_lists_is_one_line() -> None:
    lines = stop_lines("limit buy", "filled", still_open=[], unfinished=[])

    assert lines == ["stopped at limit buy: filled"]


@pytest.mark.parametrize(
    ("still_open", "unfinished", "expected"),
    [
        (["limit buy"], ["fractional round trip"], ["still open: limit buy", "round trip unfinished: fractional round trip"]),
        (["limit buy", "XSP buy limit"], [], ["still open: limit buy, XSP buy limit"]),
        ([], ["penny round trip"], ["round trip unfinished: penny round trip"]),
        ([], [], []),
    ],
    ids=["both", "open-only", "unfinished-only", "neither"],
)  # fmt: skip
def test_closing_lines_list_only_what_is_left(
    still_open: list[str], unfinished: list[str], expected: list[str]
) -> None:
    assert closing_lines(still_open, unfinished) == expected


# The library's fixed detail in a failure line


def unreadable(model: type[CryptoOrder | StockOrder], fields: dict[str, object]) -> Exception:
    """What building ``model`` from ``fields`` raises, built by the library itself."""
    with pytest.raises(UnreadableFieldError) as raised:
        build(model, fields)
    return raised.value


def crypto_reply_error(value: JSONValue) -> UnexpectedResponseError:
    """What the crypto order's 201 reply ``value`` raises, as the library's placement reads it."""
    with pytest.raises(UnexpectedResponseError) as raised:
        order_of_reply(Answer(201, value), url=CRYPTO_ORDERS_URL, outcome=PLACED_OUTCOME)
    return raised.value


PLANTED_PRICE = "PLANTED-9.87"


@pytest.mark.parametrize(
    ("exc", "expected"),
    [
        pytest.param(
            UnexpectedResponseError(
                method="POST", url=ORDERS_URL, status=201, body=MESSAGE, detail="body is not JSON"
            ),
            "UnexpectedResponseError, status 201, body is not JSON",
            id="a-body-not-json",
        ),
        pytest.param(
            crypto_reply_error({"id": "0a0000ff-0000-4000-8000-0000000000ff", "price": []}),
            "UnexpectedResponseError, status 201, the order may have been placed, but its reply "
            "can't be read: CryptoOrder.price: expected a decimal number",
            id="b-a-field-unreadable",
        ),
        pytest.param(
            crypto_reply_error({"state": "unconfirmed"}),
            "UnexpectedResponseError, status 201, the order may have been placed, but its reply "
            "can't be read: it has no order id",
            id="c-no-order-id",
        ),
        pytest.param(
            UnexpectedResponseError(
                method="GET", url=ORDERS_URL, body={"results": None}, detail="no results list"
            ),
            "UnexpectedResponseError, no status, no results list",
            id="no-status",
        ),
        pytest.param(
            UnexpectedResponseError(method="POST", url=ORDERS_URL, status=200, body={}),
            "UnexpectedResponseError, status 200",
            id="no-detail",
        ),
    ],
)
def test_error_kind_adds_an_unexpected_answers_fixed_detail(exc: Exception, expected: str) -> None:
    assert error_kind(exc) == expected


def test_error_kind_adds_an_unreadable_fields_message_and_never_its_value() -> None:
    exc = unreadable(StockOrder, {"price": [PLANTED_PRICE]})

    assert (
        error_kind(exc)
        == "UnreadableFieldError, no status, StockOrder.price: expected a decimal number"
    )
    assert PLANTED_PRICE not in error_kind(exc)


def test_error_kind_never_holds_a_planted_body_or_query_value() -> None:
    exc = UnexpectedResponseError(
        method="GET",
        url=f"{ACCOUNT_URL}?token={TOKEN}",
        status=200,
        body={"detail": MESSAGE},
        detail="page has no results list",
    )

    kind = error_kind(exc)

    assert kind == "UnexpectedResponseError, status 200, page has no results list"
    assert not any(value in kind for value in (MESSAGE, TOKEN, ACCOUNT))


@pytest.mark.parametrize(
    "exc",
    [
        RequestRefusedError(method="POST", url=ORDERS_URL, status=400, body={}, detail=MESSAGE),
        RetryLaterError(method="GET", url=ORDERS_URL, status=429, body={}),
        RequestTimeoutError(method="POST", url=ORDERS_URL, detail=MESSAGE),
    ],
    ids=["refused", "retry-later", "timeout"],
)
def test_error_kind_adds_no_detail_for_other_kinds(exc: Exception) -> None:
    assert error_kind(exc).count(",") == 1
    assert MESSAGE not in error_kind(exc)


# Every listed account number masked: the gate account's as {id}, every other as {other}

OTHER = "5QR90364"
SECOND_OTHER = "5QR71113"


def test_mask_account_shows_every_other_listed_number_as_other() -> None:
    text = f"from {ACCOUNT} to {OTHER}, not {SECOND_OTHER}; {OTHER}"

    assert mask_account(text, GateAccount(ACCOUNT, "margin", (OTHER, SECOND_OTHER))) == (
        "from {id} to {other}, not {other}; {other}"
    )


def test_request_screen_masks_every_listed_number_in_the_url_and_the_body() -> None:
    request = httpx2.Request(
        "POST",
        f"https://api.robinhood.com/transfers/?to={OTHER}",
        json={"from": ACCOUNT, "to": OTHER},
    )
    masked = Screen("a step", GateAccount(ACCOUNT, "margin", (OTHER,)), None, cancel_at_once=False)

    shown = "\n".join(request_screen(request, masked))

    assert "request: POST https://api.robinhood.com/transfers/?to={other}" in shown
    assert 'body: {"from":"{id}","to":"{other}"}' in shown
    assert OTHER not in shown
    assert ACCOUNT not in shown


def test_reason_line_masks_every_listed_number() -> None:
    exc = refused({"account": [f"{OTHER} isn't {ACCOUNT}"]})

    assert (
        reason_line(exc, GateAccount(ACCOUNT, "margin", (OTHER,)))
        == "reason: account: {other} isn't {id}"
    )


def test_a_held_orders_screen_says_how_long_it_is_held_before_its_cancel() -> None:
    held = Screen(
        "a spread",
        GateAccount(ACCOUNT, "margin", ()),
        Decimal(9),
        cancel_at_once=False,
        held_seconds=30,
    )

    lines = request_screen(order_request(), held)

    assert "it is held for 30 seconds after it rests, then cancelled" in lines
    assert CANCEL_NOTE not in lines


@pytest.mark.parametrize(
    "screen_fields",
    [
        pytest.param({"cancel_at_once": True}, id="cancelled-at-once"),
        pytest.param(
            {"cancel_at_once": False, "cancelled_by": "a later step"}, id="cancelled-later"
        ),
    ],
)
def test_a_held_order_cant_also_be_cancelled_at_once_or_by_a_later_step(
    screen_fields: dict[str, object],
) -> None:
    account = GateAccount(ACCOUNT, "margin", ())
    with pytest.raises(ValueError, match="held"):
        Screen("a spread", account, None, held_seconds=30, **screen_fields)  # pyright: ignore[reportArgumentType] -- the clashing fields are the test


def test_a_screens_notes_follow_the_request_and_its_body() -> None:
    noted = Screen(
        "a step", GateAccount(ACCOUNT, "margin", ()), None, cancel_at_once=False, notes=("to: A0",)
    )

    lines = request_screen(order_request(), noted)

    body = next(index for index, line in enumerate(lines) if line.startswith("body: "))
    assert lines[body + 1] == "to: A0"
