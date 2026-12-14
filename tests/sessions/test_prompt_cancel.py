"""Cancelling an ``AsyncClient`` login while a terminal prompt waits.

The prompt waits in a worker thread, which can't be stopped, so a cancellation takes effect
once the prompt returns, as the authentication guide states: the login stays pending while the
prompt waits, then ends cancelled without asking the next prompt or sending anything. The
prompt stands in for the terminal by blocking on an event the test sets.
"""

import asyncio
import threading
from pathlib import Path
from typing import Literal

import httpx2
import pytest

from tests.sessions.renewal_support import async_guarded_client
from tests.sessions.support import USERNAME

pytestmark = pytest.mark.unit

# Bounds a wait that only a broken test reaches, so it fails instead of hanging.
SAFETY_SECONDS = 10.0
# Enough event-loop turns for a cancelled task that doesn't wait for its prompt to end.
LOOP_TURNS = 10


class BlockingPrompt:
    """``input`` and ``getpass.getpass``: each call waits until the test answers it."""

    def __init__(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop
        self.entered = asyncio.Event()
        self.answer = threading.Event()
        self.asked: list[str] = []
        self.returned = False

    def __call__(self, prompt: str = "") -> str:
        self.asked.append(prompt)
        self._loop.call_soon_threadsafe(self.entered.set)
        if not self.answer.wait(SAFETY_SECONDS):
            msg = "the test never answered the prompt"
            raise AssertionError(msg)
        self.returned = True
        return USERNAME


async def cancel_while_prompting(
    session_dir: Path, monkeypatch: pytest.MonkeyPatch, way: Literal["cancel", "timeout"]
) -> None:
    # GIVEN a logged-out AsyncClient whose login, given no username, waits at the prompt
    loop = asyncio.get_running_loop()
    prompt = BlockingPrompt(loop)
    monkeypatch.setattr("builtins.input", prompt)
    monkeypatch.setattr("getpass.getpass", prompt)
    sent: list[httpx2.Request] = []

    async def refuse(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        return httpx2.Response(500)

    client = async_guarded_client(refuse, session_path=session_dir)
    deadline = asyncio.timeout(None)

    async def login() -> None:
        async with deadline:
            await client.login()

    task = asyncio.create_task(login())
    async with asyncio.timeout(SAFETY_SECONDS):
        await prompt.entered.wait()

    # WHEN the login is cancelled while the prompt waits
    if way == "cancel":
        task.cancel()
    else:
        deadline.reschedule(loop.time())
    for _ in range(LOOP_TURNS):
        await asyncio.sleep(0)

    # THEN the login waits for the prompt, and ends cancelled once it is answered
    pending_while_prompting = not task.done()
    prompt.answer.set()
    with pytest.raises(asyncio.CancelledError if way == "cancel" else TimeoutError):
        await task
    assert pending_while_prompting
    assert prompt.returned
    assert prompt.asked == ["Robinhood username: "]
    assert sent == []
    assert not (await client.get_login_state()).logged_in
    await client.close()


@pytest.mark.parametrize("way", ["cancel", "timeout"])
def test_a_login_cancelled_at_its_prompt_ends_once_the_prompt_returns(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, way: Literal["cancel", "timeout"]
) -> None:
    asyncio.run(cancel_while_prompting(tmp_path / "sessions", monkeypatch, way))
