"""Two latent windows in ``_core``: the async lock handle's second release, a replace's temporary.

The async driver's named lock is an ``asyncio.Lock``, which has no owner: a handle that
released it twice would free whichever task held it next. ``replace_whole`` and
``write_private`` promise that a failure, an interrupt included, leaves no temporary file; the
interrupt tests raise ``KeyboardInterrupt`` from a wrapped ``os.open`` right after it creates
the temporary beside the target, the window a Ctrl-C can land in.
"""

import asyncio
import os
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx2
import pytest

from greenrobin_stocks._core import (
    ClientState,
    Routine,
    drivers,
    files,
    lock,
    new_async_state,
    run_async,
    wait,
)

pytestmark = pytest.mark.unit

OLD = b"old content"
NEW = b"new content"


# The async lock handle


def refuse(request: httpx2.Request) -> httpx2.Response:
    raise AssertionError(f"nothing is sent here: {request.url}")


class GatedClock:
    """A fake clock whose awaited waits hold until ``go`` is set."""

    def __init__(self) -> None:
        self.waiting = asyncio.Event()
        self.go = asyncio.Event()

    def now(self) -> float:
        return 0.0

    def sleep(self, seconds: float) -> None:
        raise AssertionError("the async driver awaits its waits")

    async def asleep(self, seconds: float) -> None:
        self.waiting.set()
        await self.go.wait()


def gated_state() -> tuple[ClientState, GatedClock]:
    state = new_async_state(httpx2.AsyncClient(transport=httpx2.MockTransport(refuse)))
    clock = GatedClock()
    state.set_clock(clock)
    return state, clock


def test_an_async_handle_released_twice_leaves_another_tasks_hold_held():
    name = "core-latent-async-release-once"

    def releasing_twice() -> Routine[None]:
        handle = yield from lock(name)
        handle.release()
        yield from wait(1)
        handle.release()

    def holding() -> Routine[None]:
        handle = yield from lock(name)
        try:
            yield from wait(1)
        finally:
            handle.release()

    async def main() -> bool:
        # Held here: the registry holds locks weakly, so a lookup after the run makes a new one.
        named = drivers._loop_lock(name)
        first, first_clock = gated_state()
        other, other_clock = gated_state()

        # GIVEN the first task released its handle and the other task holds the lock
        one = asyncio.create_task(run_async(first, releasing_twice()))
        await first_clock.waiting.wait()
        two = asyncio.create_task(run_async(other, holding()))
        await other_clock.waiting.wait()
        assert named.locked()

        # WHEN the first task releases its handle again
        first_clock.go.set()
        await one

        # THEN the other task's hold stays held until it releases it itself
        assert named.locked()
        other_clock.go.set()
        await two
        return named.locked()

    assert not asyncio.run(main())


# The temporary file


Write = Callable[[Path, bytes], None]


def replacing(path: Path, data: bytes) -> None:
    files.replace_whole(path, data, None)


WRITERS: list[Any] = [
    pytest.param(replacing, id="replace_whole"),
    pytest.param(files.write_private, id="write_private"),
]


def creating_temporaries(
    monkeypatch: pytest.MonkeyPatch, target: Path, *, interrupt: bool
) -> list[Path]:
    """Wrap ``os.open`` to record each temporary created beside ``target``, then interrupt."""
    created: list[Path] = []
    real_open = os.open

    def wrapped(path: Any, flags: int, mode: int = 0o777, **kwargs: Any) -> int:
        fd = real_open(path, flags, mode, **kwargs)
        opened = Path(path)
        if opened.parent == target.parent and opened.name.endswith(".tmp"):
            created.append(opened)
            if interrupt:
                # The descriptor is closed so the test leaks none; the file stays, as after
                # a real Ctrl-C landing here.
                os.close(fd)
                raise KeyboardInterrupt
        return fd

    monkeypatch.setattr(os, "open", wrapped)
    return created


@pytest.mark.parametrize("write", WRITERS)
def test_an_interrupt_right_after_the_temporary_is_created_leaves_no_temporary(
    write: Write, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    target = tmp_path / "robinhood.session.json"
    target.write_bytes(OLD)
    created = creating_temporaries(monkeypatch, target, interrupt=True)

    with pytest.raises(KeyboardInterrupt):
        write(target, NEW)

    assert len(created) == 1
    assert sorted(tmp_path.iterdir()) == [target]
    assert target.read_bytes() == OLD


def test_write_privates_temporary_has_the_name_the_session_store_clears(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    target = tmp_path / "robinhood.session.json"
    created = creating_temporaries(monkeypatch, target, interrupt=False)

    files.write_private(target, NEW)

    [temporary] = created
    assert re.fullmatch(r"\.robinhood\.session\.json\.[a-z0-9_]{8}\.tmp", temporary.name)
    assert sorted(tmp_path.iterdir()) == [target]
    assert target.read_bytes() == NEW


@pytest.mark.parametrize("write", WRITERS)
def test_a_temporary_name_already_taken_is_left_as_it_was(
    write: Write, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    target = tmp_path / "robinhood.session.json"
    target.write_bytes(OLD)
    created = creating_temporaries(monkeypatch, target, interrupt=False)

    def taken(_nbytes: int) -> str:
        return "taken000"

    monkeypatch.setattr(files.secrets, "token_hex", taken)
    # Another writer's file: the create refuses its name, and the cleanup mustn't remove it.
    theirs = tmp_path / ".robinhood.session.json.taken000.tmp"
    theirs.write_bytes(b"theirs")

    with pytest.raises(FileExistsError):
        write(target, NEW)

    assert created == []
    assert sorted(tmp_path.iterdir()) == sorted([target, theirs])
    assert theirs.read_bytes() == b"theirs"
    assert target.read_bytes() == OLD
