"""Offline runs of the live suite: a child pytest run on a scenario's mock, never the account.

``run_offline`` starts ``python -m pytest -m integration`` from the checkout root with the
suite's own options, a temporary ``HOME`` and this module loaded as a plugin, then any
further plugin. In the child, the plugin fills an ``HttpMock`` from the named scenario module
(``tests.integration.scenarios``) and sets the run configuration's client source to a client
on that mock, and the scenario's registry when it declares one. httpx2's default transports,
the live login and the setup's ``.env`` read raise ``OfflineGuardError`` if anything reaches
them. The parent gets the exit code, the whole output and the requests the mock recorded.
"""

import importlib
import json
import os
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final, NoReturn

import httpx2
import pytest

from greenrobin_stocks import Client
from greenrobin_stocks._core import set_clock
from greenrobin_stocks._sessions import store
from greenrobin_stocks._sessions.state import SessionRecord
from tests.conftest import HttpMock
from tests.harness import FakeClock, build_client
from tests.integration import live_login, setup_session
from tests.integration.live_run import RUN_CONFIG, RunConfig
from tests.integration.registry import Registry, collect
from tests.integration.report import result_line
from tests.integration.setup_session import CHECKOUT_ROOT

SCENARIO_ENV: Final = "GREENROBIN_LIVE_SCENARIO"
REQUESTS_ENV: Final = "GREENROBIN_LIVE_REQUESTS"
OFFLINE_HTTP: Final = pytest.StashKey[HttpMock]()

_PLUGIN: Final = "tests.integration.offline"
_PATCHES: Final = pytest.StashKey[pytest.MonkeyPatch]()
_TIMEOUT_SECONDS: Final = 120


class OfflineGuardError(Exception):
    """An offline run reached the network, the live login or the setup's ``.env`` read."""


@dataclass(frozen=True)
class OfflineRun:
    """What a child run gave: its exit code, its whole output and the mock's requests.

    Attributes:
        exit_code: The child's exit code.
        output: Its stdout and stderr, combined.
        requests: Each request the mock received, as ``(method, url)``, in order.
    """

    exit_code: int
    output: str
    requests: list[tuple[str, str]]


def run_offline(
    *, scenario: str, selection: Sequence[str], plugins: Sequence[str] = (), tmp_path: Path
) -> OfflineRun:
    """Run the live suite in a child process on ``scenario``'s mock.

    Args:
        scenario: The scenario module's dotted name.
        selection: The child's further arguments: node ids and options.
        plugins: Dotted names of further plugins, loaded with ``-p`` after this one.
        tmp_path: A directory for the child's ``HOME`` and its request record.

    Returns:
        The child's exit code, output and recorded requests.
    """
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    requests_file = tmp_path / "requests.json"
    env = os.environ | {
        "HOME": str(home),
        "USERPROFILE": str(home),
        SCENARIO_ENV: scenario,
        REQUESTS_ENV: str(requests_file),
    }
    plugin_args = [arg for plugin in plugins for arg in ("-p", plugin)]
    command = [
        sys.executable,
        "-m",
        "pytest",
        "-p",
        "no:cacheprovider",
        "-m",
        "integration",
        "-p",
        _PLUGIN,
        *plugin_args,
        *selection,
    ]
    done = subprocess.run(  # noqa: S603 -- this interpreter, test-owned arguments
        command,
        cwd=CHECKOUT_ROOT,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        timeout=_TIMEOUT_SECONDS,
        check=False,
    )
    requests: list[tuple[str, str]] = []
    if requests_file.exists():
        recorded: list[list[str]] = json.loads(requests_file.read_text(encoding="utf-8"))
        requests = [(method, url) for method, url in recorded]
    return OfflineRun(done.returncode, done.stdout, requests)


def harness_client(http: HttpMock) -> Client:
    """Return a logged-in harness ``Client`` answered by ``http``."""
    return build_client(Client, handler=http.handle)


def planted_record(
    access_token: str | None,
    refresh_token: str | None,
    device_token: str | None,
    *,
    issued_at: float = 1_699_000_000.0,
) -> SessionRecord:
    """Build a stored session's record from planted tokens: a day-long bearer session.

    Args:
        access_token: The planted access token.
        refresh_token: The planted refresh token.
        device_token: The planted device token.
        issued_at: When the tokens were issued, in seconds since the epoch.

    Returns:
        The record, with scope ``internal`` and no username.
    """
    return SessionRecord(
        token_type="Bearer",  # noqa: S106 -- a token type
        access_token=access_token,
        refresh_token=refresh_token,
        device_token=device_token,
        issued_at=issued_at,
        expires_in=86400,
        scope="internal",
        username=None,
    )


def stored_session_client(http: HttpMock, record: SessionRecord) -> Client:
    """Store ``record`` at the default session file, then log a client in with ``log_in``.

    Only for the child of an offline run, whose ``HOME`` is temporary.

    Raises:
        RuntimeError: The process isn't such a child: :data:`SCENARIO_ENV` is unset, so the
            home directory may be the owner's.
        SessionStop: As ``log_in`` raises it; the client is closed first, as for any failure.
    """
    if SCENARIO_ENV not in os.environ:
        msg = f"stored_session_client runs only in an offline child run, with {SCENARIO_ENV} set"
        raise RuntimeError(msg)
    session_file = setup_session.default_session_file()
    session_file.parent.mkdir(parents=True, exist_ok=True)
    session_file.write_bytes(store.encode(record))
    client = Client(
        http_client=httpx2.Client(
            transport=httpx2.MockTransport(http.handle), follow_redirects=True, timeout=None
        )
    )
    set_clock(client._state, FakeClock())
    try:
        live_login.log_in(client)
    except BaseException:
        client.close()
        raise
    return client


def _refuse(*_args: object, **_kwargs: object) -> NoReturn:
    raise OfflineGuardError


@pytest.hookimpl(tryfirst=True)
def pytest_configure(config: pytest.Config) -> None:
    """Guard the child run and set its configuration from the scenario module.

    It runs before any later ``-p`` plugin's ``pytest_configure``, which may replace fields.

    Raises:
        pytest.UsageError: No scenario module is named.
    """
    name = os.environ.get(SCENARIO_ENV)
    if not name:
        raise pytest.UsageError(f"{SCENARIO_ENV} names no scenario module")
    scenario = importlib.import_module(name)
    patches = pytest.MonkeyPatch()
    config.stash[_PATCHES] = patches
    patches.setattr(httpx2.HTTPTransport, "handle_request", _refuse)
    patches.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", _refuse)
    patches.setattr(live_login, "live_client", _refuse)
    patches.setattr(setup_session, "read_env", _refuse)
    http = HttpMock()
    scenario.replies(http)
    config.stash[OFFLINE_HTTP] = http
    source = getattr(scenario, "client_source", None)
    registry: Registry | None = getattr(scenario, "REGISTRY", None)
    config.stash[RUN_CONFIG] = RunConfig(
        (lambda: source(http)) if source is not None else (lambda: harness_client(http)),
        result_line,
        collect() if registry is None else registry,
    )


def pytest_unconfigure(config: pytest.Config) -> None:
    """Write the mock's requests to the parent's record, and undo the guards."""
    http = config.stash.get(OFFLINE_HTTP, None)
    record = os.environ.get(REQUESTS_ENV)
    if http is not None and record:
        calls = [[call.request.method, str(call.request.url)] for call in http.calls]
        Path(record).write_text(json.dumps(calls), encoding="utf-8")
    patches = config.stash.get(_PATCHES, None)
    if patches is not None:
        patches.undo()
