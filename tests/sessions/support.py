"""Synthetic values, Robinhood's answers and clock helpers for the session tests.

Every token, code and id here is made up, of letters, digits and ``-`` only, so the leak
check's substring match also catches a URL-, JSON- or form-encoded copy. The answers
builders give the shapes 3.4.16 reads (its ``authentication.py``).
"""

import asyncio
import inspect
from collections.abc import Callable
from typing import Any, TypeVar

import pytest

from greenrobin_stocks import AsyncClient, Client
from greenrobin_stocks._core import ClientState, Routine, requires_login
from greenrobin_stocks._request import JSONValue, request
from greenrobin_stocks._sessions import wire
from tests.conftest import HttpMock
from tests.harness import FakeClock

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
PLANTED_GR_TOKEN = "grt-Pz3Ka9"  # noqa: S105 -- synthetic
TOKEN_URL = wire.TOKEN_URL
GUARDED_URL = f"{wire.API}/synthetic-guarded/"
RELOGIN_PENDING = "workflow_status_internal_pending"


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
    return client._run(make(client._state))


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


def call(client: Client | AsyncClient, name: str, *args: Any, **kwargs: Any) -> Any:
    """Call a method of a client built outside the harness, running a coroutine to its end."""
    result = getattr(client, name)(*args, **kwargs)
    if inspect.isawaitable(result):
        return asyncio.run(_awaited(result))
    return result


async def _awaited(awaitable: Any) -> Any:
    return await awaitable
