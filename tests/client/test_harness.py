"""The harness's own tests: one case text on a ``Client`` and on an ``AsyncClient``.

The cases here run on ``sample_package``'s clients, which carry the sample slot's methods,
and take the harness's fixtures by name, as an area's case does. The inner ``pytester``
runs show what a case's own report says when it passes, fails on one client, or sends a
request nothing mocks.
"""

import ast
import asyncio
import inspect
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import AsyncClient, Client, LoginRequiredError
from greenrobin_stocks._core import ClientState, Routine, send, wait
from tests.client import sample_package
from tests.client.sample_area import URL
from tests.conftest import HttpMock, sent
from tests.harness import SYNTHETIC_AUTHORIZATION, FakeClock, HarnessRun, build_client

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
QUOTE_URL = f"{URL}quotes/AAPL/"
ACCOUNT_URL = f"{URL}account/"
ORDER_URL = f"{URL}orders/"


@pytest.fixture
def harness_clients() -> tuple[type[Client], type[AsyncClient]]:
    return sample_package.Client, sample_package.AsyncClient


# One case, two runs


def test_a_case_runs_once_per_client_under_an_id_naming_it(
    client: sample_package.Client,
    harness_run: HarnessRun,
    http: HttpMock,
    request: pytest.FixtureRequest,
):
    http.get(QUOTE_URL, json={"symbol": "AAPL", "price": "150.00"})

    quote = client.get_sample_quote("AAPL")

    assert (quote.symbol, quote.price) == ("AAPL", "150.00")
    assert request.node.name.endswith(f"[{harness_run.kind}]")
    expected = {"Client": sample_package.Client, "AsyncClient": sample_package.AsyncClient}
    assert type(harness_run.client) is expected[harness_run.kind]


class TestTheAsyncRunAwaitsOnItsOwnLoop:
    @pytest.fixture
    def loops(self) -> list[asyncio.AbstractEventLoop | None]:
        return []

    @pytest.fixture
    def http(
        self,
        http: HttpMock,
        loops: list[asyncio.AbstractEventLoop | None],
        monkeypatch: pytest.MonkeyPatch,
    ) -> HttpMock:
        handle = http.handle

        def recording(request: httpx2.Request) -> httpx2.Response:
            try:
                loops.append(asyncio.get_running_loop())
            except RuntimeError:
                loops.append(None)
            return handle(request)

        monkeypatch.setattr(http, "handle", recording)
        return http

    def test_each_call_is_the_coroutine_method_awaited_on_the_runs_loop(
        self,
        client: sample_package.Client,
        harness_run: HarnessRun,
        http: HttpMock,
        loops: list[asyncio.AbstractEventLoop | None],
    ):
        http.get(QUOTE_URL, json={"symbol": "AAPL", "price": "150.00"})

        first = client.get_sample_quote("AAPL")
        second = client.get_sample_quote("AAPL")

        assert (first.price, second.price) == ("150.00", "150.00")
        underlying = harness_run.client
        if isinstance(underlying, sample_package.AsyncClient):
            assert harness_run.kind == "AsyncClient"
            assert inspect.iscoroutinefunction(underlying.get_sample_quote)
            assert loops[0] is not None
            assert loops == [loops[0], loops[0]]
        else:
            assert isinstance(underlying, sample_package.Client)
            assert not inspect.iscoroutinefunction(underlying.get_sample_quote)
            assert loops == [None, None]


# Logged in or not


def test_a_logged_in_client_runs_guarded_methods_with_synthetic_credentials(
    client: sample_package.Client, http: HttpMock
):
    http.get(ACCOUNT_URL, json={"symbol": "ACCT", "price": "1.00"})

    assert client.get_sample_account().symbol == "ACCT"

    assert [str(call.request.url) for call in http.calls] == [ACCOUNT_URL]
    assert http.calls[0].request.headers["Authorization"] == SYNTHETIC_AUTHORIZATION


def test_a_logged_out_client_raises_the_guard_exception_and_sends_nothing(
    logged_out_client: sample_package.Client, http: HttpMock
):
    with pytest.raises(LoginRequiredError, match="get_sample_account can only be called"):
        logged_out_client.get_sample_account()

    assert http.calls == []


def test_a_logged_out_client_sends_no_authorization(
    logged_out_client: sample_package.Client, harness_run: HarnessRun, http: HttpMock
):
    http.get(QUOTE_URL, json={"symbol": "AAPL", "price": "150.00"})

    logged_out_client.get_sample_quote("AAPL")

    assert "Authorization" not in http.calls[0].request.headers
    assert not harness_run.client._state.logged_in


# Methods a test defines the same way an area does


def _place(state: ClientState, symbol: str, quantity: str) -> Routine[dict[str, Any]]:
    request = state.http.build_request(
        "POST",
        ORDER_URL,
        params={"account": "5QR00000"},
        json={"symbol": symbol, "quantity": quantity},
        headers=state.headers(),
    )
    response = yield from send(request)
    return response.json()


class _OrderClient(sample_package.Client):
    def place_sample_order(self, symbol: str, *, quantity: str) -> dict[str, Any]:
        return self._run(_place(self._state, symbol, quantity))

    def pause(self, seconds: float) -> None:
        self._run(wait(seconds))


class _AsyncOrderClient(sample_package.AsyncClient):
    async def place_sample_order(self, symbol: str, *, quantity: str) -> dict[str, Any]:
        return await self._run(_place(self._state, symbol, quantity))

    async def pause(self, seconds: float) -> None:
        await self._run(wait(seconds))


class TestTestDefinedMethods:
    @pytest.fixture
    def harness_clients(self) -> tuple[type[Client], type[AsyncClient]]:
        return _OrderClient, _AsyncOrderClient

    def test_replies_and_records_read_the_same_on_both_runs(
        self, client: _OrderClient, http: HttpMock
    ):
        http.post(ORDER_URL, query={"account": "5QR00000"}, json={"id": "order-1"})

        result = client.place_sample_order("AAPL", quantity="2")

        assert result == {"id": "order-1"}
        (call,) = http.calls
        assert sent(call) == (
            "POST",
            f"{ORDER_URL}?account=5QR00000",
            {"symbol": "AAPL", "quantity": "2"},
        )
        assert call.request.url.params["account"] == "5QR00000"
        assert call.request.headers["Content-Type"] == "application/json"
        assert call.request.headers["Authorization"] == SYNTHETIC_AUTHORIZATION

    def test_a_wait_advances_the_fake_clock_without_sleeping(
        self, client: _OrderClient, harness_run: HarnessRun, monkeypatch: pytest.MonkeyPatch
    ):
        def no_sleep(seconds: float) -> None:
            pytest.fail(f"slept {seconds} s for real")

        monkeypatch.setattr(time, "sleep", no_sleep)
        before = harness_run.clock.now()

        client.pause(5)

        assert harness_run.clock.now() == before + 5
        assert harness_run.clock.waits == [5]
        assert harness_run.client._state.clock is harness_run.clock


# The fake clock and the plain builder


def test_the_fake_clock_treats_a_negative_wait_as_none():
    clock = FakeClock(10.0)

    clock.sleep(-3)
    asyncio.run(clock.asleep(2))

    assert clock.now() == 12.0
    assert clock.waits == [0.0, 2.0]


def test_the_builder_marks_a_client_logged_in_with_the_synthetic_header_only_when_asked():
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200)

    clock = FakeClock()
    logged_in = build_client(Client, handler=handler, clock=clock)
    logged_out = build_client(AsyncClient, handler=handler, logged_in=False)

    assert logged_in._state.logged_in
    assert logged_in._state.headers()["Authorization"] == SYNTHETIC_AUTHORIZATION
    assert logged_in._state.clock is clock
    assert not logged_out._state.logged_in
    assert "Authorization" not in logged_out._state.headers()
    assert isinstance(logged_out._state.clock, FakeClock)
    for state in (logged_in._state, logged_out._state):
        assert state.http.follow_redirects
        assert state.http.timeout == httpx2.Timeout(None)


_CHILD = """
import asyncio, json
import httpx2
import greenrobin_stocks
from greenrobin_stocks._core import send
from tests.harness import build_client

def handler(request):
    return httpx2.Response(200, json={
        "url": str(request.url),
        "authorization": request.headers.get("Authorization"),
    })

def request_of(client):
    state = client._state
    return state.http.build_request(
        "GET", "https://api.robinhood.com/child/", headers=state.headers()
    )

sync = build_client(greenrobin_stocks.Client, handler=handler)
async_ = build_client(greenrobin_stocks.AsyncClient, handler=handler)
print(json.dumps([
    sync._run(send(request_of(sync))).json(),
    asyncio.run(async_._run(send(request_of(async_)))).json(),
]))
"""


def test_the_builder_sends_through_its_handler_in_a_child_process():
    done = subprocess.run(  # noqa: S603 -- the interpreter running this suite, on a fixed script
        [sys.executable, "-c", _CHILD], cwd=ROOT, capture_output=True, text=True, check=False
    )

    assert done.returncode == 0, done.stderr
    reply = {"url": "https://api.robinhood.com/child/", "authorization": SYNTHETIC_AUTHORIZATION}
    assert json.loads(done.stdout) == [reply, reply]


# The harness imports nothing outside the clients


def _imports_outside_the_clients(source: str) -> list[str]:
    """Return each import of a module, or a root name, the harness may not depend on."""
    allowed_roots = set(sys.stdlib_module_names) | {"httpx2", "pytest"}
    allowed_modules = {"greenrobin_stocks", "greenrobin_stocks._core", "tests.conftest"}
    found: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            modules = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            modules = [node.module]
            if node.module == "greenrobin_stocks":
                exported = set(sample_package.greenrobin_stocks.__all__)
                found += [
                    f"greenrobin_stocks.{alias.name}"
                    for alias in node.names
                    if alias.name not in exported
                ]
        else:
            continue
        found += [
            module
            for module in modules
            if module.split(".")[0] not in allowed_roots and module not in allowed_modules
        ]
    return found


def test_the_harness_imports_nothing_outside_the_clients():
    source = (ROOT / "tests" / "harness.py").read_text()

    assert _imports_outside_the_clients(source) == []


@pytest.mark.parametrize(
    ("line", "named"),
    [
        ("from greenrobin_stocks import sessions", "greenrobin_stocks.sessions"),
        ("from greenrobin_stocks.globals import SESSION", "greenrobin_stocks.globals"),
        ("import greenrobin_stocks.crypto", "greenrobin_stocks.crypto"),
    ],
)
def test_the_import_check_names_an_import_outside_the_clients(line: str, named: str):
    assert _imports_outside_the_clients(line) == [named]


# Inner runs: what a case's own report says

_INNER_CONFTEST = """
import pytest

from tests.conftest import HttpMock, fail_on_unmatched

pytest_plugins = ["tests.harness"]


@pytest.fixture
def http():
    mock = HttpMock()
    yield mock
    fail_on_unmatched(mock)
"""

_INNER_HEADER = """
import httpx2
import pytest

from greenrobin_stocks._core import set_logged_in
from tests.client import sample_package
from tests.client.sample_area import SampleQuote


@pytest.fixture
def harness_clients():
    return sample_package.Client, sample_package.AsyncClient


QUOTE_URL = "https://api.robinhood.com/sample/quotes/AAPL/"
"""


def _inner_run(pytester: pytest.Pytester, cases: str) -> pytest.HookRecorder:
    pytester.makeconftest(_INNER_CONFTEST)
    pytester.makepyfile(test_inner=_INNER_HEADER + cases)
    return pytester.inline_run("-p", "no:cacheprovider")  # pyright: ignore[reportUnknownMemberType] -- pytest leaves inline_run's plugins parameter unannotated


def _ids(reports: Any) -> list[str]:
    """Each failing or passing test's ID once, in run order (a teardown failure repeats one)."""
    return list(dict.fromkeys(report.nodeid.split("::")[-1] for report in reports))


def test_inner_a_case_passes_on_both_clients(pytester: pytest.Pytester, http: HttpMock):
    recorder = _inner_run(
        pytester,
        """
def test_quote(client, http):
    http.get(QUOTE_URL, json={"symbol": "AAPL", "price": "150.00"})
    assert client.get_sample_quote("AAPL").price == "150.00"
""",
    )

    passed, _, failed = recorder.listoutcomes()
    assert _ids(passed) == ["test_quote[Client]", "test_quote[AsyncClient]"]
    assert failed == []
    assert http.calls == []


def test_inner_a_case_fails_only_on_the_client_that_differs(
    pytester: pytest.Pytester, http: HttpMock
):
    recorder = _inner_run(
        pytester,
        """
class DriftingAsyncClient(sample_package.AsyncClient):
    async def get_sample_quote(self, symbol):
        return SampleQuote(symbol=symbol, price="0.00")


@pytest.fixture
def harness_clients():
    return sample_package.Client, DriftingAsyncClient


def test_quote(client, http):
    http.get(QUOTE_URL, json={"symbol": "AAPL", "price": "150.00"})
    assert client.get_sample_quote("AAPL").price == "150.00"
""",
    )

    passed, _, failed = recorder.listoutcomes()
    assert _ids(passed) == ["test_quote[Client]"]
    assert _ids(failed) == ["test_quote[AsyncClient]"]
    assert "'0.00' == '150.00'" in failed[0].longreprtext
    assert http.calls == []


def test_inner_an_unmocked_request_fails_both_runs_naming_method_and_url(
    pytester: pytest.Pytester, http: HttpMock
):
    recorder = _inner_run(
        pytester,
        """
def test_unmocked(client):
    client.get_sample_quote("NOPE")
""",
    )

    passed, _, failed = recorder.listoutcomes()
    assert passed == []
    assert _ids(failed) == ["test_unmocked[Client]", "test_unmocked[AsyncClient]"]
    # The call fails on the mock's ConnectError and its teardown on fail_on_unmatched.
    assert {report.when for report in failed} == {"call", "teardown"}
    for report in failed:
        assert "GET https://api.robinhood.com/sample/quotes/NOPE/" in report.longreprtext
    assert http.calls == []


def test_inner_no_run_sees_another_runs_state(pytester: pytest.Pytester, http: HttpMock):
    recorder = _inner_run(
        pytester,
        """
EARLIER = {}


def test_first_changes_everything(client, http, harness_run):
    http.get(QUOTE_URL, json={"symbol": "AAPL", "price": "150.00"})
    client.get_sample_quote("AAPL")
    harness_run.client._state.set_header("X-Leak", "1")
    set_logged_in(harness_run.client._state, False)
    EARLIER[harness_run.kind] = harness_run.client


def test_second_sees_none_of_it(client, http, harness_run):
    state = harness_run.client._state
    earlier = EARLIER[harness_run.kind]
    assert earlier is not harness_run.client
    assert earlier._state.http.is_closed
    assert state.logged_in
    assert "X-Leak" not in state.headers()
    assert http.calls == []
    with pytest.raises(httpx2.ConnectError, match="unmocked request: GET"):
        client.get_sample_quote("AAPL")
    http.reset()
""",
    )

    passed, _, failed = recorder.listoutcomes()
    assert failed == []
    assert _ids(passed) == [
        "test_first_changes_everything[Client]",
        "test_first_changes_everything[AsyncClient]",
        "test_second_sees_none_of_it[Client]",
        "test_second_sees_none_of_it[AsyncClient]",
    ]
    assert http.calls == []
