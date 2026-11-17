"""Synthetic values, Robinhood's answers and clock helpers for the session tests.

Every token, code and id here is made up, of letters, digits and ``-`` only, so the leak
check's substring match also catches a URL-, JSON- or form-encoded copy. The answers
builders give the shapes 3.4.16 reads (its ``authentication.py``).
"""

import asyncio
from collections.abc import Callable
from typing import TypeVar

from greenrobin_stocks import Client
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._request import JSONValue
from greenrobin_stocks._sessions import wire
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
