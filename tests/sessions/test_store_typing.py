# pyright: reportUnnecessaryTypeIgnoreComment=true
"""Strict type checking refuses a session file read or write without the file's locks.

``load`` and ``save`` take the ``HeldFile`` that ``locked`` returns, not the file's path.
``make check`` runs pyright over this file, and the rule enabled above makes an ignore that
suppresses nothing an error: if a call below stopped being reported, pyright would fail on
its ignore. The tests show what each call does at run time.
"""

from pathlib import Path

import pytest

from greenrobin_stocks._sessions import store
from greenrobin_stocks._sessions.record import SessionRecord

pytestmark = pytest.mark.unit

RECORD = SessionRecord(
    token_type="Bearer",  # noqa: S106 -- synthetic
    access_token="synthetic-access-1",  # noqa: S106 -- synthetic
    refresh_token="synthetic-refresh-1",  # noqa: S106 -- synthetic
    device_token="synthetic-device-1",  # noqa: S106 -- synthetic
    issued_at=1_700_000_000.0,
    expires_in=86400,
    scope="internal",
    username=None,
)


def test_load_without_the_held_file_is_reported():
    with pytest.raises(TypeError, match="required positional argument: 'held'"):
        store.load()  # pyright: ignore[reportCallIssue] -- the missing held file under test


def test_load_given_the_path_in_place_of_the_held_file_is_reported(tmp_path: Path):
    routine = store.load(tmp_path / "robinhood.session.json")  # pyright: ignore[reportArgumentType] -- the path under test

    with pytest.raises(AttributeError, match="'path'"):
        next(routine)


def test_save_without_the_held_file_is_reported():
    with pytest.raises(TypeError, match="required positional argument: 'held'"):
        store.save(record=RECORD)  # pyright: ignore[reportCallIssue] -- the missing held file under test


def test_save_given_the_path_in_place_of_the_held_file_is_reported(tmp_path: Path):
    path = tmp_path / "robinhood.session.json"
    routine = store.save(path, RECORD)  # pyright: ignore[reportArgumentType] -- the path under test

    with pytest.raises(AttributeError, match="'path'"):
        next(routine)
    assert not path.exists()
