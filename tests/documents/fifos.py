"""Helpers for FIFO cases: their skip marker, and a guard against a call blocking on a FIFO.

The guard makes a regression fail its case instead of hanging the suite.
"""

import os
import threading
from collections.abc import Callable
from pathlib import Path
from typing import TypeVar

import pytest

_T = TypeVar("_T")

# Skips a case on a platform without FIFOs at a path (Windows).
fifos = pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs os.mkfifo")

# Long enough for a slow runner; the probe answers at once or blocks for good.
SECONDS = 5.0


def call_within(fifo: Path, call: Callable[[], _T]) -> _T:
    """Return what ``call`` returns, or raise what it raises, when it ends within ``SECONDS``.

    ``call`` runs on a daemon thread. When it is still running after ``SECONDS``, the FIFO's
    read end is opened, which lets a writer blocked on opening it go on, and the case fails.
    """
    outcome: list[_T | BaseException] = []

    def run() -> None:
        try:
            outcome.append(call())
        except BaseException as error:
            outcome.append(error)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    thread.join(SECONDS)
    if thread.is_alive():
        reader = os.open(fifo, os.O_RDONLY | os.O_NONBLOCK)
        try:
            thread.join(SECONDS)
        finally:
            os.close(reader)
        pytest.fail(f"the call blocked on a FIFO for {SECONDS} s")
    result = outcome[0]
    if isinstance(result, BaseException):
        raise result
    return result
