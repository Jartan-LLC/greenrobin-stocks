"""The library configures no logging: no handler, no level; one filter on ``httpx2``.

The import cases run in a fresh interpreter, so no other test's imports or settings count.
The filter rewrites httpx2's URL arguments only while the request path sends.
"""

import contextlib
import json
import logging
import subprocess
import sys
from collections.abc import Callable

import httpx2
import pytest

from greenrobin_stocks import Client, RequestFailedError
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._request import request
from greenrobin_stocks._request.recordfilter import SENDING, HttpxRecordFilter, send_gated
from tests.conftest import HttpMock
from tests.harness import CLIENT_KINDS, run_routine
from tests.request.support import (
    API,
    PLANTED_ACCOUNT_PATH,
    REDACTED_PLANTED_ACCOUNT_PATH,
    URL,
    caller_http,
    close_http,
    run_built,
)

pytestmark = pytest.mark.unit

NAMES = ("", "greenrobin_stocks", "httpx2", "httpcore2")

# Records the levels and handlers, imports the package, builds and closes both clients, and
# prints what changed.
IMPORT_AND_BUILD = """
import asyncio, json, logging, sys

def handlers():
    loggers = dict(logging.root.manager.loggerDict, root=logging.root)
    return {n: [type(h).__name__ for h in l.handlers] for n, l in loggers.items()
            if isinstance(l, logging.Logger) and l.handlers}

names = sys.argv[1:]
levels = [logging.getLogger(n).level for n in names]
root_handlers = list(logging.root.handlers)
before = handlers()

import greenrobin_stocks

with greenrobin_stocks.Client():
    pass

async def build_async():
    async with greenrobin_stocks.AsyncClient():
        pass

asyncio.run(build_async())
filters = [type(f).__qualname__ for f in logging.getLogger("httpx2").filters]
print(json.dumps({
    "levels": levels == [logging.getLogger(n).level for n in names],
    "root_handlers": root_handlers == list(logging.root.handlers),
    "handlers_before": before,
    "handlers_after": handlers(),
    "filters": filters,
}))
"""

# Reloads the filter module twice and prints the filters left, and, for each filter removed
# through `removeFilter`, whether another filter of the class was on the logger at that
# moment, to redact a record another thread emits then.
RELOAD = """
import importlib, json, logging
import greenrobin_stocks
from greenrobin_stocks._request import recordfilter

logger = logging.getLogger("httpx2")
remove = logger.removeFilter
other_filter_at_removal = []

def watched_remove(removed):
    other_filter_at_removal.append(any(
        f is not removed and type(f).__qualname__ == "HttpxRecordFilter" for f in logger.filters
    ))
    remove(removed)

logger.removeFilter = watched_remove
importlib.reload(recordfilter)
importlib.reload(recordfilter)
print(json.dumps({
    "filters": [type(f).__qualname__ for f in logger.filters],
    "other_filter_at_removal": other_filter_at_removal,
}))
"""

# Collects httpx2's lines; `send` sends one request through a given copy of the package, and
# `report` prints the lines and, for each filter on the logger, whether it is the current
# module's.
SEND_AND_REPORT = """
import json, logging, sys
import httpx2

def import_copy():
    import greenrobin_stocks
    from greenrobin_stocks._core import run_sync
    from greenrobin_stocks._request import request
    return greenrobin_stocks, request, run_sync

def send(package, request, run_sync, url):
    http = httpx2.Client(transport=httpx2.MockTransport(lambda _: httpx2.Response(200, json={})))
    with package.Client(http_client=http) as client:
        run_sync(client._state, request(client._state, "GET", url))
    http.close()

def report():
    current = sys.modules["greenrobin_stocks._request.recordfilter"].HttpxRecordFilter
    print(json.dumps({"lines": lines, "current": [type(f) is current for f in logger.filters]}))

lines = []

class Collect(logging.Handler):
    def emit(self, record):
        lines.append(record.getMessage())

logger = logging.getLogger("httpx2")
logger.setLevel(logging.INFO)
logger.addHandler(Collect())
"""

# Imports the package, removes it from sys.modules and imports it again, as coverage does for
# a dotted --cov target, then sends one request through each copy.
REIMPORT = (
    SEND_AND_REPORT
    + """
first = import_copy()
for name in [n for n in sys.modules if n.split(".")[0] == "greenrobin_stocks"]:
    del sys.modules[name]
second = import_copy()
assert second[0] is not first[0]
send(*second, sys.argv[1])
send(*first, sys.argv[1])
report()
"""
)

# Puts a filter of the same class module and name but with no `sending`, as another version
# of the module could leave, on the logger, then imports the package and sends one request.
FOREIGN_FILTER = (
    SEND_AND_REPORT
    + """
class HttpxRecordFilter(logging.Filter):
    pass

HttpxRecordFilter.__module__ = "greenrobin_stocks._request.recordfilter"
logger.addFilter(HttpxRecordFilter())
send(*import_copy(), sys.argv[1])
report()
"""
)


def python(code: str, *args: str) -> str:
    done = subprocess.run(  # noqa: S603 -- this interpreter, fixed code
        [sys.executable, "-I", "-c", code, *args], capture_output=True, text=True, check=True
    )
    return done.stdout


# Importing the package and building both clients adds no handler and sets no level


def test_importing_and_building_both_clients_configures_no_logging():
    report = json.loads(python(IMPORT_AND_BUILD, *NAMES))

    assert report == {
        "levels": True,
        "root_handlers": True,
        "handlers_before": {},
        "handlers_after": {},
        "filters": ["HttpxRecordFilter"],
    }


def test_reloading_the_filter_module_keeps_a_filter_on_the_logger_throughout_and_one_after():
    assert json.loads(python(RELOAD)) == {
        "filters": ["HttpxRecordFilter"],
        "other_filter_at_removal": [True, True],
    }


def test_after_a_re_import_one_filter_redacts_the_sends_of_both_copies():
    report = json.loads(python(REIMPORT, f"{PLANTED_ACCOUNT_PATH}?cursor=c9"))

    assert report == {
        "lines": [f'HTTP Request: GET {REDACTED_PLANTED_ACCOUNT_PATH} "HTTP/1.1 200 OK"'] * 2,
        "current": [True],
    }


def test_a_same_named_filter_without_a_variable_is_replaced_and_the_send_redacted():
    report = json.loads(python(FOREIGN_FILTER, f"{PLANTED_ACCOUNT_PATH}?cursor=c9"))

    assert report == {
        "lines": [f'HTTP Request: GET {REDACTED_PLANTED_ACCOUNT_PATH} "HTTP/1.1 200 OK"'],
        "current": [True],
    }


# The filter rewrites URL arguments only inside the gate, and keeps every record


def httpx2_record(*args: object) -> logging.LogRecord:
    return logging.LogRecord("httpx2", logging.INFO, __file__, 1, "%s %s", args, None)


ASKED = httpx2.URL(f"{PLANTED_ACCOUNT_PATH}?cursor=c9")


def test_outside_the_gate_a_record_is_kept_as_httpx2_wrote_it():
    record = httpx2_record("GET", ASKED)

    assert HttpxRecordFilter(SENDING).filter(record) is True
    assert record.args == ("GET", ASKED)
    assert isinstance(record.args, tuple)
    assert isinstance(record.args[1], httpx2.URL)


def test_inside_the_gate_each_url_argument_is_redacted_and_the_record_kept():
    tuple_record = httpx2_record("GET", ASKED, 200)
    mapping_record = httpx2_record()
    mapping_record.args = {"method": "GET", "url": ASKED}

    token = SENDING.set(True)
    try:
        kept = [HttpxRecordFilter(SENDING).filter(r) for r in (tuple_record, mapping_record)]
    finally:
        SENDING.reset(token)

    assert kept == [True, True]
    assert tuple_record.args == ("GET", REDACTED_PLANTED_ACCOUNT_PATH, 200)
    assert mapping_record.args == {"method": "GET", "url": REDACTED_PLANTED_ACCOUNT_PATH}


def test_the_installed_filter_rewrites_a_record_on_the_httpx2_logger(
    caplog: pytest.LogCaptureFixture,
):
    caplog.set_level(logging.INFO)
    token = SENDING.set(True)
    try:
        logging.getLogger("httpx2").info("HTTP Request: %s %s", "GET", ASKED)
    finally:
        SENDING.reset(token)

    assert [r.getMessage() for r in caplog.records] == [
        f"HTTP Request: GET {REDACTED_PLANTED_ACCOUNT_PATH}"
    ]


# The gate is set during each send, hops included, and clear however the send ended


START = f"{API}/redirecting/"


def gate_after(make: Callable[[ClientState], Routine[object]]) -> Callable[..., Routine[bool]]:
    """Run ``make``'s routine, then return the gate as that routine's context sees it."""

    def routine(state: ClientState) -> Routine[bool]:
        with contextlib.suppress(RequestFailedError):
            yield from make(state)
        return SENDING.get()

    return routine


@pytest.mark.parametrize(
    "answer",
    ["completed", "hop", "transport-error", "refused"],
)
def test_the_gate_is_clear_after_the_send(client: Client, http: HttpMock, answer: str):
    if answer == "completed":
        http.get(URL, json={"ok": True})
    elif answer == "hop":
        http.get(URL, status=302, headers={"Location": START})
        http.get(START, json={"ok": True})
    elif answer == "transport-error":
        http.get(URL, body=httpx2.ConnectError("synthetic"))
    else:
        http.get(URL, status=400, json={"detail": "refused"})

    assert (
        run_routine(client, gate_after(lambda state: request(state, "GET", URL))(client._state))
        is False
    )
    assert len(http.calls) == (2 if answer == "hop" else 1)


@pytest.mark.parametrize("kind", CLIENT_KINDS)
def test_the_gate_is_set_during_each_send_and_each_hop_the_path_follows(kind: str):
    seen: list[tuple[str, bool]] = []

    def handler(sent: httpx2.Request) -> httpx2.Response:
        seen.append((str(sent.url), SENDING.get()))
        if sent.url == httpx2.URL(URL):
            return httpx2.Response(302, headers={"Location": START})
        return httpx2.Response(200, json={"ok": True})

    http = caller_http(kind, transport=httpx2.MockTransport(handler))
    try:
        result = run_built(
            kind,
            gate_after(lambda state: request(state, "GET", URL)),
            own=False,
            http_client=http,
        )
    finally:
        close_http(http)

    assert result is False
    assert seen == [(URL, True), (START, True)]


def test_a_send_closed_mid_send_clears_the_gate():
    gated = send_gated(httpx2.Request("GET", URL))
    next(gated)
    assert SENDING.get() is True

    gated.close()

    assert SENDING.get() is False


def test_a_send_error_thrown_in_clears_the_gate():
    gated = send_gated(httpx2.Request("GET", URL))
    next(gated)
    error = httpx2.ConnectError("synthetic")

    with pytest.raises(httpx2.ConnectError) as raised:
        gated.throw(error)

    assert raised.value is error
    assert SENDING.get() is False
