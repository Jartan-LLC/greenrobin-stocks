"""The final-gate tool's approval gate, driven through real order methods on the harness client.

Every client here is the harness client on the suite mock, its handler wrapped by the gate
(``final_gate_setup``), so ``http.calls`` holds exactly what the gate let out. The account
number is the suite's synthetic one; the order body carries it, so the screen must show it
only as ``{id}``.
"""

import io
import os
import sys
from collections.abc import Callable, Iterator
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import TextIO

import httpx2
import pytest

from greenrobin_stocks import Client, GreenrobinStocksError
from greenrobin_stocks._banking._internal_transfers.routine import CREATE_URL
from greenrobin_stocks._core import set_clock
from greenrobin_stocks._sessions import store
from greenrobin_stocks._sessions.wire import CHECK_URL, TOKEN_URL
from tests.conftest import (
    ACCOUNT_NUMBER,
    ACCOUNT_URL,
    API,
    CHAIN_ID,
    INSTRUMENT_ID,
    INSTRUMENT_URL,
    NUMMUS,
    QUOTE,
    SYMBOL,
    HttpMock,
)
from tests.harness import FakeClock
from tests.integration.final_gate import gate as gate_module
from tests.integration.final_gate.gate import (
    APPROVAL_WORD,
    Declined,
    Gate,
    GatedTransport,
    Refused,
    UnclearableTerminal,
    gated_http_client,
)
from tests.integration.final_gate.output import (
    SCREEN_CLOSE,
    SCREEN_OPEN,
    Ending,
    GateAccount,
    Screen,
)
from tests.integration.final_gate_offline import FinalGateFactory, FinalGateSetup, non_gets
from tests.integration.live_login import log_in
from tests.integration.offline import planted_record

pytestmark = pytest.mark.unit

ORDERS_URL = f"{API}/orders/"
ORDER_ID = "77777777-7777-4777-8777-777777777777"
OTHER_ORDER_ID = "88888888-8888-4888-8888-888888888888"
LIMIT_PRICE = "0.5"
MOST_COST = Decimal("0.50")


STORED = planted_record("acc-Tq6Vn3", "ref-Hb2Zx8", "dev-Mw4Jc5")
RENEWED = {
    "access_token": "acc-Yd9Ke1",
    "refresh_token": "ref-Ns7Gu4",
    "token_type": "Bearer",
    "expires_in": 86400,
    "scope": "internal",
}


def cancel_url(order_id: str) -> str:
    return f"{ORDERS_URL}{order_id}/cancel/"


def stock_reads(http: HttpMock) -> None:
    """The reads ``order_buy_limit`` makes before its POST, and the order's answer."""
    http.get(f"{API}/quotes/", query={"symbols": SYMBOL}, json={"results": [QUOTE]})
    http.get(
        f"{API}/instruments/",
        query={"symbol": SYMBOL},
        json={
            "results": [
                {
                    "id": INSTRUMENT_ID,
                    "url": INSTRUMENT_URL,
                    "symbol": SYMBOL,
                    "tradable_chain_id": CHAIN_ID,
                }
            ]
        },
    )
    http.get(
        f"{API}/accounts/",
        query={"default_to_all_accounts": "true", "include_multiple_individual": "true"},
        json={"next": None, "results": [{"url": ACCOUNT_URL, "account_number": ACCOUNT_NUMBER}]},
    )
    http.post(ORDERS_URL, json={"id": ORDER_ID, "state": "queued"})


def screen() -> Screen:
    return Screen(
        step="limit buy",
        account=GateAccount(ACCOUNT_NUMBER, "margin", {}),
        most_cost=MOST_COST,
        ending=Ending.AT_ONCE,
    )


def limit_buy(setup: FinalGateSetup) -> object:
    return setup.client.order_buy_limit(SYMBOL, 1, LIMIT_PRICE, account_number=ACCOUNT_NUMBER)


def output(setup: FinalGateSetup) -> list[str]:
    return setup.stdout.getvalue().splitlines()


def shown(lines: list[str], prefix: str) -> str:
    (line,) = [line for line in lines if line.startswith(prefix)]
    return line.removeprefix(prefix)


def test_an_approved_order_is_sent_once_exactly_as_the_screen_shows_it(
    final_gate_setup: FinalGateFactory, http: HttpMock
) -> None:
    # GIVEN a limit buy armed with its screen and the owner's approval scripted
    setup = final_gate_setup(f"{APPROVAL_WORD}\n")
    stock_reads(http)

    # WHEN the real order method runs through the gate
    with setup.gate.armed(screen()):
        limit_buy(setup)

    # THEN one POST went out, equal to the screen's request with {id} restored
    (sent,) = non_gets(http)
    lines = output(setup)
    method, url = shown(lines, "request: ").split(" ", 1)
    body = shown(lines, "body: ")
    assert (method, url.replace("{id}", ACCOUNT_NUMBER)) == (sent.method, str(sent.url))
    assert body.replace("{id}", ACCOUNT_NUMBER) == sent.content.decode("utf-8")
    assert ACCOUNT_NUMBER in sent.content.decode("utf-8")
    assert ACCOUNT_NUMBER not in setup.stdout.getvalue()
    assert lines[0] == SCREEN_OPEN
    assert lines[-1] == SCREEN_CLOSE
    assert "account type: margin" in lines
    assert "most it can cost: 0.50" in lines


@pytest.mark.parametrize(
    "answers",
    [
        pytest.param("no\n", id="refusal"),
        pytest.param("\n", id="empty-line"),
        pytest.param("", id="end-of-input"),
        pytest.param(f"{APPROVAL_WORD}d\n", id="another-word"),
    ],
)
def test_anything_but_the_approval_raises_declined_out_of_the_order_method_unchanged(
    final_gate_setup: FinalGateFactory, http: HttpMock, answers: str
) -> None:
    setup = final_gate_setup(answers)
    stock_reads(http)

    with setup.gate.armed(screen()), pytest.raises(Declined) as caught:
        limit_buy(setup)

    assert caught.value.__cause__ is None
    assert caught.value.__context__ is None
    assert non_gets(http) == []
    assert output(setup)[0] == SCREEN_OPEN
    assert ACCOUNT_NUMBER not in str(caught.value)
    assert SYMBOL not in str(caught.value)


def test_the_approval_line_is_read_with_its_surrounding_spaces_stripped(
    final_gate_setup: FinalGateFactory, http: HttpMock
) -> None:
    setup = final_gate_setup(f"  {APPROVAL_WORD} \n")
    stock_reads(http)

    with setup.gate.armed(screen()):
        limit_buy(setup)

    assert len(non_gets(http)) == 1


def test_the_gates_exceptions_are_neither_library_nor_httpx2_errors() -> None:
    for exc in (Declined(), Refused()):
        assert not isinstance(exc, GreenrobinStocksError)
        assert not isinstance(exc, httpx2.HTTPError)


def test_a_disarmed_order_is_refused_with_nothing_sent_and_nothing_shown(
    final_gate_setup: FinalGateFactory, http: HttpMock
) -> None:
    setup = final_gate_setup(f"{APPROVAL_WORD}\n")
    stock_reads(http)

    with pytest.raises(Refused) as caught:
        limit_buy(setup)

    assert caught.value.__cause__ is None
    assert caught.value.__context__ is None
    assert non_gets(http) == []
    assert setup.stdout.getvalue() == ""


def test_a_disarmed_cancel_is_refused(final_gate_setup: FinalGateFactory, http: HttpMock) -> None:
    setup = final_gate_setup()
    http.post(cancel_url(ORDER_ID), json={})

    with pytest.raises(Refused):
        setup.client.cancel_stock_order(ORDER_ID)

    assert non_gets(http) == []


def test_a_second_order_in_an_approved_step_is_refused(
    final_gate_setup: FinalGateFactory, http: HttpMock
) -> None:
    # Each build gets its own ref_id, so a second order's request differs from the first.
    setup = final_gate_setup(f"{APPROVAL_WORD}\n{APPROVAL_WORD}\n")
    stock_reads(http)
    http.post(ORDERS_URL, json={"id": OTHER_ORDER_ID, "state": "queued"})

    with setup.gate.armed(screen()):
        limit_buy(setup)
        with pytest.raises(Refused):
            limit_buy(setup)

    assert len(non_gets(http)) == 1
    assert output(setup).count(SCREEN_OPEN) == 1


def test_a_cancel_in_an_approved_order_step_is_refused(
    final_gate_setup: FinalGateFactory, http: HttpMock
) -> None:
    setup = final_gate_setup(f"{APPROVAL_WORD}\n")
    stock_reads(http)
    http.post(cancel_url(ORDER_ID), json={})

    with setup.gate.armed(screen()):
        limit_buy(setup)
        with pytest.raises(Refused):
            setup.client.cancel_stock_order(ORDER_ID)

    assert [str(request.url) for request in non_gets(http)] == [ORDERS_URL]


def order_post(content: bytes) -> httpx2.Request:
    return httpx2.Request("POST", ORDERS_URL, content=content)


def test_a_window_letting_resends_pass_lets_an_identical_one_out_without_a_second_prompt() -> None:
    stdout = io.StringIO()
    gate = Gate(io.StringIO(f"{APPROVAL_WORD}\n"), stdout)

    with gate.armed(screen(), resend=True):
        gate.check(order_post(b'{"ref_id":"a"}'))
        gate.check(order_post(b'{"ref_id":"a"}'))

    assert stdout.getvalue().splitlines().count(SCREEN_OPEN) == 1


@pytest.mark.parametrize(
    "resend",
    [
        pytest.param(httpx2.Request("POST", ORDERS_URL, content=b'{"ref_id":"b"}'), id="body"),
        pytest.param(
            httpx2.Request("POST", f"{ORDERS_URL}?x=1", content=b'{"ref_id":"a"}'), id="url"
        ),
        pytest.param(httpx2.Request("PUT", ORDERS_URL, content=b'{"ref_id":"a"}'), id="method"),
    ],
)
def test_a_resend_that_differs_from_the_approved_request_is_refused(
    resend: httpx2.Request,
) -> None:
    gate = Gate(io.StringIO(f"{APPROVAL_WORD}\n{APPROVAL_WORD}\n"), io.StringIO())

    with gate.armed(screen(), resend=True):
        gate.check(order_post(b'{"ref_id":"a"}'))
        with pytest.raises(Refused):
            gate.check(resend)


def test_gets_and_the_token_request_pass_disarmed(
    final_gate_setup: FinalGateFactory, http: HttpMock
) -> None:
    setup = final_gate_setup()
    stock_reads(http)
    http.get(
        f"{API}/instruments/",
        query={"symbols": SYMBOL},
        json={"results": [{"id": INSTRUMENT_ID, "url": INSTRUMENT_URL, "symbol": SYMBOL}]},
    )

    assert len(setup.client.get_instruments_by_symbols(SYMBOL)) == 1
    setup.gate.check(httpx2.Request("POST", TOKEN_URL, json={"grant_type": "refresh_token"}))

    assert http.calls
    assert non_gets(http) == []
    assert setup.stdout.getvalue() == ""


def test_the_librarys_own_session_refresh_passes_disarmed(http: HttpMock, tmp_path: Path) -> None:
    gate = Gate(io.StringIO(), io.StringIO())
    session_dir = tmp_path / "tokens"
    session_dir.mkdir()
    (session_dir / "robinhood.session.json").write_bytes(store.encode(STORED))
    http.get(CHECK_URL, status=401, json={"detail": "synthetic refusal"})
    http.post(TOKEN_URL, json=RENEWED)

    with httpx2.Client(
        transport=GatedTransport(gate, httpx2.MockTransport(http.handle)),
        follow_redirects=True,
        timeout=None,
    ) as http_client:
        client = Client(session_path=session_dir, http_client=http_client)
        set_clock(client._state, FakeClock())
        try:
            log_in(client)
        finally:
            client.close()

    assert [(request.method, str(request.url)) for request in non_gets(http)] == [
        ("POST", TOKEN_URL)
    ]


def test_a_post_to_another_session_url_is_refused_disarmed() -> None:
    gate = Gate(io.StringIO(), io.StringIO())

    with pytest.raises(Refused):
        gate.check(httpx2.Request("POST", f"{API}/oauth2/revoke_token/"))


@pytest.mark.parametrize("method", ["PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"])
def test_any_other_method_is_refused_disarmed(method: str) -> None:
    gate = Gate(io.StringIO(), io.StringIO())

    with pytest.raises(Refused):
        gate.check(httpx2.Request(method, cancel_url(ORDER_ID)))


NOT_REFRESH = [
    pytest.param(httpx2.Request("POST", TOKEN_URL, json={"grant_type": "password"}), id="password"),
    pytest.param(httpx2.Request("POST", TOKEN_URL, json={}), id="no-grant"),
    pytest.param(
        httpx2.Request("POST", TOKEN_URL, data={"grant_type": "refresh_token"}), id="form"
    ),
    pytest.param(httpx2.Request("POST", TOKEN_URL), id="empty"),
    pytest.param(httpx2.Request("PUT", TOKEN_URL, json={"grant_type": "refresh_token"}), id="put"),
    pytest.param(
        httpx2.Request(
            "POST",
            TOKEN_URL,
            params={"grant_type": "refresh_token"},
            json={"grant_type": "password"},
        ),
        id="with-a-query",
    ),
]
"""Token requests that aren't the session's refresh."""


@pytest.mark.parametrize("request_", NOT_REFRESH)
def test_a_token_request_that_is_not_a_refresh_is_refused_disarmed(
    request_: httpx2.Request,
) -> None:
    gate = Gate(io.StringIO(), io.StringIO())

    with pytest.raises(Refused):
        gate.check(request_)


@pytest.mark.parametrize("url", [ORDERS_URL, CREATE_URL], ids=["an-order", "a-transfer"])
def test_a_refresh_grant_sent_anywhere_but_the_token_url_is_refused_disarmed(url: str) -> None:
    # Only the session's refresh passes unasked, and only to the token URL
    gate = Gate(io.StringIO(), io.StringIO())

    with pytest.raises(Refused):
        gate.check(httpx2.Request("POST", url, json={"grant_type": "refresh_token"}))


@pytest.mark.parametrize("request_", NOT_REFRESH)
@pytest.mark.parametrize("window", ["armed", "cancelling", "refusing"])
def test_a_token_request_that_is_not_a_refresh_is_refused_unshown_in_every_window(
    request_: httpx2.Request, window: str
) -> None:
    stdin = io.StringIO(f"{APPROVAL_WORD}\n")
    stdout = io.StringIO()
    gate = Gate(stdin, stdout)
    windows = {
        "armed": lambda: gate.armed(screen()),
        # The token URL's path holds "token" as a whole segment.
        "cancelling": lambda: gate.cancelling("token"),
        "refusing": gate.refusing,
    }

    with windows[window](), pytest.raises(Refused):
        gate.check(request_)

    assert stdout.getvalue() == ""
    assert stdin.read() == f"{APPROVAL_WORD}\n"


def test_cancelling_passes_that_orders_cancel_with_no_prompt(
    final_gate_setup: FinalGateFactory, http: HttpMock
) -> None:
    setup = final_gate_setup()
    http.post(cancel_url(ORDER_ID), json={})

    with setup.gate.cancelling(ORDER_ID):
        setup.client.cancel_stock_order(ORDER_ID)

    assert [str(request.url) for request in non_gets(http)] == [cancel_url(ORDER_ID)]
    assert setup.stdout.getvalue() == ""


@pytest.mark.parametrize(
    "cancelled",
    [
        pytest.param(OTHER_ORDER_ID, id="another-id"),
        pytest.param(ORDER_ID[:8], id="part-of-the-id"),
    ],
)
def test_cancelling_refuses_any_other_orders_cancel(
    final_gate_setup: FinalGateFactory, http: HttpMock, cancelled: str
) -> None:
    setup = final_gate_setup()
    http.post(cancel_url(ORDER_ID), json={})

    with setup.gate.cancelling(cancelled), pytest.raises(Refused):
        setup.client.cancel_stock_order(ORDER_ID)

    assert non_gets(http) == []


@pytest.mark.parametrize(
    "url",
    [
        pytest.param(f"{API}/options/orders/{ORDER_ID}/cancel/", id="option-order"),
        pytest.param(f"{NUMMUS}/orders/{ORDER_ID}/cancel/", id="crypto-order"),
        pytest.param(
            f"https://trading.robinhood.com/api/v1/crypto/trading/orders/{ORDER_ID}/cancel/",
            id="crypto-trading-api-order",
        ),
    ],
)
def test_cancelling_passes_the_orders_cancel_on_each_cancel_host(url: str) -> None:
    gate = Gate(io.StringIO(), io.StringIO())

    with gate.cancelling(ORDER_ID):
        gate.check(httpx2.Request("POST", url))


@pytest.mark.parametrize(
    "request_",
    [
        pytest.param(httpx2.Request("DELETE", cancel_url(ORDER_ID)), id="delete-of-the-cancel"),
        pytest.param(httpx2.Request("PUT", cancel_url(ORDER_ID)), id="put-of-the-cancel"),
        pytest.param(httpx2.Request("POST", f"{ORDERS_URL}{ORDER_ID}/"), id="post-to-the-order"),
        pytest.param(
            httpx2.Request("PATCH", f"{API}/midlands/lists/{ORDER_ID}/"), id="patch-naming-the-id"
        ),
        pytest.param(httpx2.Request("POST", f"{cancel_url(ORDER_ID)}extra/"), id="past-the-cancel"),
        pytest.param(
            httpx2.Request("POST", f"https://example.com/orders/{ORDER_ID}/cancel/"),
            id="another-host",
        ),
    ],
)
def test_cancelling_refuses_a_request_naming_the_order_that_is_not_its_cancel(
    request_: httpx2.Request,
) -> None:
    gate = Gate(io.StringIO(), io.StringIO())

    with gate.cancelling(ORDER_ID), pytest.raises(Refused):
        gate.check(request_)


def test_a_cancel_window_for_an_empty_id_does_not_open(
    final_gate_setup: FinalGateFactory, http: HttpMock
) -> None:
    setup = final_gate_setup(f"{APPROVAL_WORD}\n")
    stock_reads(http)
    http.post(cancel_url(ORDER_ID), json={})

    with pytest.raises(ValueError, match="needs the order's id"), setup.gate.cancelling(""):
        pass
    with pytest.raises(Refused):
        limit_buy(setup)
    with pytest.raises(Refused):
        setup.client.cancel_stock_order(ORDER_ID)

    assert non_gets(http) == []
    assert setup.stdout.getvalue() == ""


def test_cancelling_refuses_an_order_request(
    final_gate_setup: FinalGateFactory, http: HttpMock
) -> None:
    setup = final_gate_setup(f"{APPROVAL_WORD}\n")
    stock_reads(http)

    with setup.gate.cancelling(ORDER_ID), pytest.raises(Refused):
        limit_buy(setup)

    assert non_gets(http) == []
    assert setup.stdout.getvalue() == ""


def test_refusing_refuses_any_order_request_with_reads_still_passing(
    final_gate_setup: FinalGateFactory, http: HttpMock
) -> None:
    setup = final_gate_setup(f"{APPROVAL_WORD}\n")
    stock_reads(http)
    http.post(cancel_url(ORDER_ID), json={})

    with setup.gate.refusing():
        with pytest.raises(Refused):
            limit_buy(setup)
        with pytest.raises(Refused):
            setup.client.cancel_stock_order(ORDER_ID)

    assert non_gets(http) == []
    assert http.calls
    assert setup.stdout.getvalue() == ""


@pytest.mark.parametrize("inner", ["armed", "cancelling", "refusing"])
def test_a_window_inside_another_raises(inner: str) -> None:
    gate = Gate(io.StringIO(), io.StringIO())
    windows = {
        "armed": lambda: gate.armed(screen()),
        "cancelling": lambda: gate.cancelling(ORDER_ID),
        "refusing": gate.refusing,
    }

    with gate.armed(screen()), pytest.raises(RuntimeError), windows[inner]():
        pass


def test_leaving_a_window_disarms_the_gate(
    final_gate_setup: FinalGateFactory, http: HttpMock
) -> None:
    setup = final_gate_setup()
    http.post(cancel_url(ORDER_ID), json={})

    with setup.gate.cancelling(ORDER_ID):
        pass
    with pytest.raises(Refused):
        setup.client.cancel_stock_order(ORDER_ID)
    with setup.gate.refusing():
        pass

    assert non_gets(http) == []


@pytest.mark.parametrize(
    ("answers", "approved"),
    [
        pytest.param(f"{APPROVAL_WORD}\n", True, id="approval"),
        pytest.param("yes\n", False, id="refusal"),
        pytest.param("", False, id="end-of-input"),
    ],
)
def test_ask_shows_the_lines_and_approves_only_on_the_approval(
    answers: str, approved: bool
) -> None:
    stdout = io.StringIO()
    gate = Gate(io.StringIO(answers), stdout)

    assert gate.ask([SCREEN_OPEN, "call: x", SCREEN_CLOSE]) is approved

    assert stdout.getvalue().splitlines() == [SCREEN_OPEN, "call: x", SCREEN_CLOSE]


class TypingOwner(io.StringIO):
    """The owner's screen; each time a screen is shown, the owner types its answer."""

    def __init__(self, terminal: int, answers: list[str]) -> None:
        super().__init__()
        self._terminal = terminal
        self._answers = answers

    def write(self, text: str, /) -> int:
        written = super().write(text)
        if SCREEN_CLOSE in text and self._answers:
            os.write(self._terminal, self._answers.pop(0).encode())
        return written


posix_terminal = pytest.mark.skipif(sys.platform == "win32", reason="no pseudo-terminal")


@pytest.fixture
def terminal() -> Iterator[tuple[int, TextIO]]:
    """A pseudo-terminal: the end the owner types into, and the input the gate reads."""
    typed, read = os.openpty()
    stdin = os.fdopen(read, "r")
    try:
        yield typed, stdin
    finally:
        stdin.close()
        os.close(typed)


SCREEN = [SCREEN_OPEN, "call: x", SCREEN_CLOSE]


@posix_terminal
def test_an_approval_typed_before_its_screen_is_shown_doesnt_answer_it(
    terminal: tuple[int, TextIO],
) -> None:
    typed, stdin = terminal
    os.write(typed, f"{APPROVAL_WORD}\n".encode())
    gate = Gate(stdin, TypingOwner(typed, ["no\n"]))

    assert gate.ask(SCREEN) is False


@posix_terminal
def test_one_paste_of_two_approvals_answers_only_the_screen_shown(
    terminal: tuple[int, TextIO],
) -> None:
    # GIVEN the owner pasting two approvals at the first screen, and typing no at the second
    typed, stdin = terminal
    gate = Gate(stdin, TypingOwner(typed, [f"{APPROVAL_WORD}\n{APPROVAL_WORD}\n", "no\n"]))

    assert gate.ask(SCREEN) is True
    assert gate.ask(SCREEN) is False


class ClaimingATerminal(io.StringIO):
    """Input that says it is a terminal, with a descriptor."""

    def isatty(self) -> bool:
        return True

    def fileno(self) -> int:
        return 0


def flush_nothing(*_: object) -> None:
    """A terminal flush that drops nothing."""


def test_on_windows_the_gate_shows_no_screen_it_cant_clear_typed_ahead_input_for(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "platform", "win32")
    # A flush that would do nothing, so only the gate's refusal can keep the screen from showing
    flush = SimpleNamespace(tcflush=flush_nothing, TCIFLUSH=0)
    monkeypatch.setattr(gate_module, "termios", flush, raising=False)
    stdout = io.StringIO()
    gate = Gate(ClaimingATerminal(f"{APPROVAL_WORD}\n"), stdout)

    with pytest.raises(UnclearableTerminal, match="Linux or macOS"):
        gate.ask(SCREEN)

    assert stdout.getvalue() == ""


def test_the_gated_transport_asks_the_gate_before_its_inner_transport() -> None:
    stdout = io.StringIO()
    gate = Gate(io.StringIO(f"{APPROVAL_WORD}\n"), stdout)
    seen: list[tuple[str, bool]] = []

    def inner(request: httpx2.Request) -> httpx2.Response:
        seen.append((request.method, SCREEN_OPEN in stdout.getvalue()))
        return httpx2.Response(200, json={})

    with httpx2.Client(transport=GatedTransport(gate, httpx2.MockTransport(inner))) as http_client:
        http_client.get(f"{API}/quotes/")
        with pytest.raises(Refused):
            http_client.post(ORDERS_URL, json={"a": 1})
        with gate.armed(screen()):
            http_client.post(ORDERS_URL, json={"a": 1})

    assert seen == [("GET", False), ("POST", True)]


def test_the_gated_http_client_follows_redirects_sets_no_timeout_and_gates_every_request(
    http: HttpMock,
) -> None:
    gate = Gate(io.StringIO(), io.StringIO())
    http.get(f"{API}/quotes/", json={})

    with gated_http_client(gate) as http_client:
        assert http_client.follow_redirects is True
        assert http_client.timeout == httpx2.Timeout(None)
        http_client.get(f"{API}/quotes/")
        with pytest.raises(Refused):
            http_client.post(ORDERS_URL, json={"a": 1})

    assert [call.request.method for call in http.calls] == ["GET"]


def test_the_setup_input_is_a_terminal_unless_told_not(
    final_gate_setup: FinalGateFactory,
) -> None:
    assert final_gate_setup().stdin.isatty() is True
    assert final_gate_setup(terminal=False).stdin.isatty() is False


# The restamp: the approved request signed again just after the approval word


def test_a_restamp_runs_after_the_approval_word_before_on_approve_and_the_send() -> None:
    # GIVEN an armed window with a restamp that changes one header and records the order
    events: list[str] = []
    gate = Gate(io.StringIO(f"{APPROVAL_WORD}\n"), io.StringIO())
    request = httpx2.Request("POST", ORDERS_URL, json={"price": LIMIT_PRICE}, headers={"x-a": "1"})

    def restamp(held: httpx2.Request) -> None:
        events.append("restamp")
        held.headers["x-a"] = "2"

    # WHEN the request goes through the window
    with gate.armed(
        screen(), resend=False, on_approve=lambda: events.append("approved"), restamp=restamp
    ) as window:
        gate.check(request)

    # THEN the restamp ran once, before on_approve; the approved request is its method, URL and
    # body, unchanged; and the header the restamp changed is on the request let out
    assert events == ["restamp", "approved"]
    assert window.approved == ("POST", ORDERS_URL, request.content)
    assert request.headers["x-a"] == "2"


def test_a_restamp_that_raises_leaves_the_window_unapproved_and_runs_no_on_approve() -> None:
    gate = Gate(io.StringIO(f"{APPROVAL_WORD}\n"), io.StringIO())
    approved: list[str] = []

    def restamp(held: httpx2.Request) -> None:
        raise ValueError("planted")

    with (
        gate.armed(
            screen(), resend=False, on_approve=lambda: approved.append("yes"), restamp=restamp
        ) as window,
        pytest.raises(ValueError, match="planted"),
    ):
        gate.check(httpx2.Request("POST", ORDERS_URL, json={"price": LIMIT_PRICE}))

    assert window.approved is None
    assert approved == []


def test_a_window_with_no_restamp_lets_the_request_out_unchanged(
    final_gate_setup: FinalGateFactory, http: HttpMock
) -> None:
    setup = final_gate_setup(f"{APPROVAL_WORD}\n")
    stock_reads(http)

    with setup.gate.armed(screen()):
        limit_buy(setup)

    (sent,) = non_gets(http)
    assert "x-signature" not in sent.headers
    assert "x-timestamp" not in sent.headers


# A window of two approvals: two distinct requests, each on its own screen


PRE_CREATE = "https://bonfire.robinhood.com/transfer/pre_create/"
CREATE = "https://bonfire.robinhood.com/transfer/create/"


def transfer_post(url: str) -> httpx2.Request:
    return httpx2.Request("POST", url, json={"id": "planted-id", "amount": "1.00"})


def test_a_window_of_two_approvals_asks_on_each_distinct_request_and_refuses_a_third() -> None:
    out = io.StringIO()
    gate = Gate(io.StringIO(f"{APPROVAL_WORD}\n{APPROVAL_WORD}\n{APPROVAL_WORD}\n"), out)
    approvals: list[str] = []

    with gate.armed(
        screen(), resend=False, approvals=2, on_approve=lambda: approvals.append("approved")
    ) as window:
        gate.check(transfer_post(PRE_CREATE))
        gate.check(transfer_post(CREATE))
        with pytest.raises(Refused):
            gate.check(transfer_post(f"{CREATE}?again"))

    assert out.getvalue().count(SCREEN_OPEN) == 2
    assert window.approved == ("POST", PRE_CREATE, transfer_post(PRE_CREATE).content)
    assert approvals == ["approved", "approved"]


def test_a_window_of_two_approvals_refuses_an_identical_resend() -> None:
    gate = Gate(io.StringIO(f"{APPROVAL_WORD}\n{APPROVAL_WORD}\n"), io.StringIO())

    with gate.armed(screen(), resend=False, approvals=2):
        gate.check(transfer_post(PRE_CREATE))
        with pytest.raises(Refused):
            gate.check(transfer_post(PRE_CREATE))


def test_a_decline_at_the_second_screen_leaves_the_first_approval_recorded() -> None:
    gate = Gate(io.StringIO(f"{APPROVAL_WORD}\nno\n"), io.StringIO())

    with gate.armed(screen(), resend=False, approvals=2) as window:
        gate.check(transfer_post(PRE_CREATE))
        with pytest.raises(Declined):
            gate.check(transfer_post(CREATE))

    assert window.approved == ("POST", PRE_CREATE, transfer_post(PRE_CREATE).content)
    assert len(window.given) == 1


def test_a_restamped_window_refuses_an_identical_resend() -> None:
    gate = Gate(io.StringIO(f"{APPROVAL_WORD}\n"), io.StringIO())

    with gate.armed(screen(), restamp=lambda _held: None):
        gate.check(httpx2.Request("POST", ORDERS_URL, json={"price": LIMIT_PRICE}))
        with pytest.raises(Refused):
            gate.check(httpx2.Request("POST", ORDERS_URL, json={"price": LIMIT_PRICE}))


def test_a_restamped_window_that_would_let_a_resend_pass_is_refused() -> None:
    # A resend is matched without its headers and passes as it comes, not restamped
    gate = Gate(io.StringIO(f"{APPROVAL_WORD}\n"), io.StringIO())

    with (
        pytest.raises(ValueError, match="resend"),
        gate.armed(screen(), resend=True, restamp=lambda _held: None),
    ):
        pass


def new_method(held: httpx2.Request) -> None:
    held.method = "PUT"


def new_url(held: httpx2.Request) -> None:
    held.url = httpx2.URL(f"{ORDERS_URL}x/")


def new_body(held: httpx2.Request) -> None:
    setattr(held, "_content", b'{"price":"9"}')  # noqa: B010 -- the request's own body store


@pytest.mark.parametrize(
    "change",
    [
        pytest.param(new_method, id="method"),
        pytest.param(new_url, id="url"),
        pytest.param(new_body, id="body"),
    ],
)
def test_a_restamp_that_changes_more_than_headers_is_refused_and_lets_nothing_out(
    change: Callable[[httpx2.Request], None],
) -> None:
    # The screen showed the request as approved: a restamp may re-sign it, never change it
    gate = Gate(io.StringIO(f"{APPROVAL_WORD}\n"), io.StringIO())
    approved: list[str] = []

    with (
        gate.armed(
            screen(), resend=False, on_approve=lambda: approved.append("yes"), restamp=change
        ) as window,
        pytest.raises(ValueError, match="restamp"),
    ):
        gate.check(httpx2.Request("POST", ORDERS_URL, json={"price": LIMIT_PRICE}))

    assert window.approved is None
    assert approved == []
