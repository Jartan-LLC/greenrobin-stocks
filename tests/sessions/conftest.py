"""Isolation for the session tests: no test here can reach the real home directory.

The root conftest points ``HOME`` at a temporary directory, which Windows' ``Path.home()``
ignores: it reads ``USERPROFILE``. So every test in this directory also gets ``USERPROFILE``
set to that same directory. ``HOME`` itself is left as the root set it, which the interim
login tests here read.
"""

import os

import pytest

from tests.conftest import HttpMock


@pytest.fixture(autouse=True)
def _profile_is_home(http: HttpMock, monkeypatch: pytest.MonkeyPatch) -> None:
    # Requesting ``http`` orders this after the root's ``_isolate``, which has set HOME.
    monkeypatch.setenv("USERPROFILE", os.environ["HOME"])
