"""Synthetic values, Robinhood's answers, session files and clock helpers for the session tests.

Every token, code and id here is made up, of letters, digits and ``-`` only, so the leak
check's substring match also catches a URL-, JSON- or form-encoded copy. The answers
builders give the shapes 3.4.16 reads (its ``authentication.py``).
"""

import asyncio
import inspect
import json
import logging
import math
import os
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any, TypeVar

import pytest

from greenrobin_stocks import AsyncClient, Client
from greenrobin_stocks._core import ClientState, Routine, requires_login
from greenrobin_stocks._request import JSONValue, request
from greenrobin_stocks._sessions import codec, wire
from greenrobin_stocks._sessions.record import SessionRecord
from tests.conftest import HttpMock
from tests.harness import FakeClock, run_routine
from tests.support import posix_only

_T = TypeVar("_T")

PLANTED_PASSWORD = "pwd-Gq5Hn2"  # noqa: S105 -- synthetic
PLANTED_ACCESS_TOKEN = "acc-Lm3Vb8"  # noqa: S105 -- synthetic
PLANTED_REFRESH_TOKEN = "ref-Yt6Dc4"  # noqa: S105 -- synthetic
PLANTED_DEVICE_TOKEN = "dev-Wk9Fs1"  # noqa: S105 -- synthetic
PLANTED_SMS_CODE = "740219"
OTHER_SMS_CODE = "318655"
WORKFLOW_ID = "wf-Ra7Pe3"
MACHINE_ID = "mach-Ju2Xo6"
CHALLENGE_ID = "chal-Ni8Qz5"
SMS_CHALLENGE_ID = "chal-Sv4Mk7"

MACHINE_URL = wire.MACHINE_URL
INQUIRIES_URL = wire.inquiries_url(MACHINE_ID)
PROMPT_STATUS_URL = wire.prompt_status_url(CHALLENGE_ID)
SMS_RESPOND_URL = wire.challenge_respond_url(SMS_CHALLENGE_ID)

USERNAME = "user-Hb4Tc2"
SYNTHETIC_USER = "synthetic-user"  # a user ``user_home_at`` gives a home
PLANTED_GR_TOKEN = "grt-Pz3Ka9"  # noqa: S105 -- synthetic
TOKEN_URL = wire.TOKEN_URL
GUARDED_URL = f"{wire.API}/synthetic-guarded/"
RELOGIN_PENDING = "workflow_status_internal_pending"


def requests_sent(http: HttpMock) -> list[tuple[str, str]]:
    """Each request the mock received, as its method and URL, in order."""
    return [(call.request.method, str(call.request.url)) for call in http.calls]


def machine_answer(machine_id: str = MACHINE_ID) -> dict[str, JSONValue]:
    """The answer to the workflow start: the machine's id."""
    return {"id": machine_id}


def challenge_answer(
    challenge_type: str, status: str, challenge_id: str = CHALLENGE_ID
) -> dict[str, JSONValue]:
    """An inquiries answer holding a sheriff challenge."""
    return {
        "context": {
            "sheriff_challenge": {"type": challenge_type, "status": status, "id": challenge_id}
        }
    }


def prompt_status(status: str) -> dict[str, JSONValue]:
    """An app-approval status answer: ``"issued"`` until the person approves, then ``"validated"``."""
    return {"challenge_status": status}


def code_answer(status: str) -> dict[str, JSONValue]:
    """The answer to an SMS or email code."""
    return {"status": status}


def completion_answer(result: str) -> dict[str, JSONValue]:
    """A workflow-continue answer whose result is ``result``."""
    return {"type_context": {"result": result}}


APPROVED = completion_answer("workflow_status_approved")
PENDING = completion_answer("workflow_status_internal_pending")


class YieldingClock(FakeClock):
    """A fake clock whose awaited wait also yields to the event loop once."""

    async def asleep(self, seconds: float) -> None:
        """Advance as ``FakeClock`` does, then let the loop run its other tasks."""
        await super().asleep(seconds)
        await asyncio.sleep(0)


def run_on(client: Client, make: Callable[[ClientState], Routine[_T]]) -> _T:
    """Run the routine ``make`` gives for ``client``'s state, on that client's driver."""
    return run_routine(client, make(client._state))


def token_answer(
    *,
    access_token: str = PLANTED_ACCESS_TOKEN,
    refresh_token: str = PLANTED_REFRESH_TOKEN,
    token_type: str = "Bearer",  # noqa: S107 -- a token type, not a secret
    expires_in: int | None = 734000,
    scope: str | None = "internal",
) -> dict[str, JSONValue]:
    """Robinhood's answer to a login it accepts; ``None`` leaves a field out."""
    answer: dict[str, JSONValue] = {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": token_type,
    }
    if expires_in is not None:
        answer["expires_in"] = expires_in
    if scope is not None:
        answer["scope"] = scope
    return answer


def workflow_refusal(status: str = RELOGIN_PENDING) -> dict[str, JSONValue]:
    """The body of Robinhood's 403 to a login that needs verification."""
    return {"verification_workflow": {"id": WORKFLOW_ID, "workflow_status": status}}


def register_approval_flow(http: HttpMock, completion: JSONValue = APPROVED) -> None:
    """A verification by app approval: one "not yet", then approved, then ``completion``."""
    http.post(MACHINE_URL, json=machine_answer())
    http.get(INQUIRIES_URL, json=challenge_answer("prompt", "issued"))
    http.get(PROMPT_STATUS_URL, json=prompt_status("issued"))
    http.get(PROMPT_STATUS_URL, json=prompt_status("validated"))
    http.post(INQUIRIES_URL, json=completion)


def register_sms_flow(http: HttpMock) -> None:
    """A verification by an SMS code, validated at once."""
    http.post(MACHINE_URL, json=machine_answer())
    http.get(INQUIRIES_URL, json=challenge_answer("sms", "issued", SMS_CHALLENGE_ID))
    http.post(SMS_RESPOND_URL, json=code_answer("validated"))
    http.post(INQUIRIES_URL, json={})


def register_verified_login(http: HttpMock, flow: Callable[[HttpMock], None]) -> None:
    """A login answered 403 with a workflow, verified by ``flow``, then given tokens."""
    http.post(TOKEN_URL, status=403, json=workflow_refusal())
    flow(http)
    http.post(TOKEN_URL, json=token_answer())


def answer_prompts(
    monkeypatch: pytest.MonkeyPatch,
    *,
    username: str = USERNAME,
    password: str = PLANTED_PASSWORD,
    code: str = PLANTED_SMS_CODE,
) -> list[str]:
    """Answer the username, password and code prompts; return the prompts asked, in order."""
    asked: list[str] = []

    def fake_input(prompt: str = "") -> str:
        asked.append(prompt)
        return username if "username" in prompt else code

    def fake_getpass(prompt: str = "Password: ") -> str:
        asked.append(prompt)
        return password

    monkeypatch.setattr("builtins.input", fake_input)
    monkeypatch.setattr("getpass.getpass", fake_getpass)
    return asked


class GuardedClient(Client):
    """A ``Client`` with one guarded test-side method that sends a GET."""

    @requires_login
    def get_guarded(self) -> JSONValue | None:
        """Send one GET of ``GUARDED_URL``; logged in only."""
        return self._run(request(self._state, "GET", GUARDED_URL))


class AsyncGuardedClient(AsyncClient):
    """An ``AsyncClient`` with the coroutine twin of ``GuardedClient.get_guarded``."""

    @requires_login
    async def get_guarded(self) -> JSONValue | None:
        """Send one GET of ``GUARDED_URL``; logged in only."""
        return await self._run(request(self._state, "GET", GUARDED_URL))


def clients_with(**settings: Any) -> tuple[type[GuardedClient], type[AsyncGuardedClient]]:
    """The guarded client pair, each built with ``settings`` as constructor keywords."""

    class SettingsClient(GuardedClient):
        def __init__(self, **kwargs: Any) -> None:
            super().__init__(**settings, **kwargs)

    class AsyncSettingsClient(AsyncGuardedClient):
        def __init__(self, **kwargs: Any) -> None:
            super().__init__(**settings, **kwargs)

    return SettingsClient, AsyncSettingsClient


CHECK_URL = wire.CHECK_URL
CHECK_QUERY = wire.CHECK_PARAMS
# A stored session's age and lifetime, as a client whose clock and settings differ saved them.
SAVED_AT = 1_650_000_000.5
SAVED_EXPIRES_IN = 4321
SAVED_SCOPE = "saved-scope"


def saved_record(
    *,
    access_token: str | None = PLANTED_ACCESS_TOKEN,
    issued_at: float | None = SAVED_AT,
    expires_in: int | None = SAVED_EXPIRES_IN,
    scope: str | None = SAVED_SCOPE,
    username: str | None = None,
) -> SessionRecord:
    """A session record as a 4.0.0 login saves it, with the planted tokens."""
    return SessionRecord(
        token_type="Bearer",  # noqa: S106 -- a token type, not a secret
        access_token=access_token,
        refresh_token=PLANTED_REFRESH_TOKEN,
        device_token=PLANTED_DEVICE_TOKEN,
        issued_at=issued_at,
        expires_in=expires_in,
        scope=scope,
        username=username,
    )


def write_session_file(path: Path, record: SessionRecord) -> None:
    """Write ``record`` to ``path`` in the 4.0.0 format, ``0600``, creating the directory."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(codec.encode(record))
    path.chmod(0o600)


def write_legacy_session_file(path: Path) -> None:
    """Write the planted tokens to ``path``, ``0600``, as a token login stores them, and no more."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "token_type": "Bearer",
                "access_token": PLANTED_ACCESS_TOKEN,
                "refresh_token": PLANTED_REFRESH_TOKEN,
                "device_token": PLANTED_DEVICE_TOKEN,
            }
        ),
        encoding="utf-8",
    )
    path.chmod(0o600)


# ``read_private``'s logger, which the session and key loads warn through.
FILES_LOGGER = "greenrobin_stocks._core.files"
posix_files = posix_only("POSIX file modes and owners")


def privacy_warnings(caplog: pytest.LogCaptureFixture) -> list[str]:
    """The messages of the WARNING records a load logged for a file that isn't private."""
    return [
        record.getMessage()
        for record in caplog.records
        if record.name == FILES_LOGGER and record.levelno == logging.WARNING
    ]


def run_as_another_user(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the effective user differ from the owner of every file the test writes."""
    other = os.geteuid() + 1
    monkeypatch.setattr(os, "geteuid", lambda: other)


def run_as_root_owning(monkeypatch: pytest.MonkeyPatch, path: Path) -> None:
    """Run as root, with ``path`` reported as root's: a test can't ``chown`` a file to root."""
    inode = path.stat().st_ino
    real_fstat = os.fstat

    def fstat(fd: int) -> os.stat_result:
        status = real_fstat(fd)
        if status.st_ino != inode:
            return status
        fields = list(status[:10])
        fields[4] = 0  # st_uid
        return os.stat_result(fields)

    monkeypatch.setattr(os, "geteuid", lambda: 0)
    monkeypatch.setattr(os, "fstat", fstat)


def accept_check(http: HttpMock) -> None:
    """Answer the stored session's check as Robinhood does for a token it accepts."""
    http.get(CHECK_URL, query=CHECK_QUERY, json={"next": None, "results": []})


def refuse_check(http: HttpMock) -> None:
    """Answer the stored session's check 401, so a login from a stored file is a full login."""
    http.get(CHECK_URL, status=401, json={"detail": "synthetic: token refused"})


def refuse_prompts(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make every terminal prompt fail the test."""

    def refuse(prompt: str = "") -> str:
        pytest.fail(f"unexpected prompt: {prompt!r}")

    monkeypatch.setattr("builtins.input", refuse)
    monkeypatch.setattr("getpass.getpass", refuse)


def call(client: Client | AsyncClient, name: str, *args: Any, **kwargs: Any) -> Any:
    """Call a method of a client built outside the harness, running a coroutine to its end."""
    result = getattr(client, name)(*args, **kwargs)
    if inspect.isawaitable(result):
        return asyncio.run(_awaited(result))
    return result


async def _awaited(awaitable: Any) -> Any:
    return await awaitable


NOT_POSITIVE_OR_FINITE: list[object] = [0, 0.0, -1, -5, -0.5, math.nan, math.inf, -math.inf]
NOT_A_NUMBER: list[object] = [True, False, "x", "1h", b"1", [1], Decimal(1)]


def user_home_at(monkeypatch: pytest.MonkeyPatch, user_home: Path | None) -> None:
    """Make ``SYNTHETIC_USER``'s home ``user_home``; with ``None``, no user is known."""

    def getpwnam(name: str) -> SimpleNamespace:
        if user_home is None or name != SYNTHETIC_USER:
            raise KeyError(name)
        return SimpleNamespace(pw_dir=str(user_home))

    # A string target: ``pwd`` exists only on POSIX, where the cases using this run.
    monkeypatch.setattr("pwd.getpwnam", getpwnam)


def no_home_lookup(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make every home lookup fail, as where there is no home directory: ``~`` stays as given."""

    def expanduser(path: str) -> str:
        return path

    monkeypatch.setattr(os.path, "expanduser", expanduser)
