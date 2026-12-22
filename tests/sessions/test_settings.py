"""The session settings, validated and resolved when a client is built.

Each case builds a real ``Client`` and ``AsyncClient`` through its constructor and reads the
settings back from the client's ``SessionState``; no request is sent.
"""

import asyncio
import inspect
import os
from pathlib import Path

import pytest

import greenrobin_stocks
from greenrobin_stocks import _sessions
from greenrobin_stocks._core import LockEffect
from greenrobin_stocks._sessions import locking
from greenrobin_stocks._sessions.renewal import RENEW_MARGIN_SECONDS
from greenrobin_stocks._sessions.settings import SessionSettings
from greenrobin_stocks._sessions.state import SessionState
from tests.sessions.support import SYNTHETIC_USER, no_home_lookup, user_home_at
from tests.support import posix_only

pytestmark = pytest.mark.unit

AnyClient = greenrobin_stocks.Client | greenrobin_stocks.AsyncClient
ClientClass = type[AnyClient]
CLIENTS = [greenrobin_stocks.Client, greenrobin_stocks.AsyncClient]
SETTING_NAMES = ("session_dir", "session_name", "store_session", "expires_in", "scope")


class StrPath:
    """An ``os.PathLike`` that is not a ``Path``."""

    def __init__(self, path: str) -> None:
        self._path = path

    def __fspath__(self) -> str:
        return self._path


class BytesPath:
    """An ``os.PathLike`` whose path is bytes."""

    def __fspath__(self) -> bytes:
        return b"synthetic-dir"


def close(client: AnyClient) -> None:
    if isinstance(client, greenrobin_stocks.AsyncClient):
        asyncio.run(client.close())
    else:
        client.close()


def built(cls: ClientClass, **settings: object) -> SessionState:
    client = cls(**settings)  # pyright: ignore[reportArgumentType] -- the settings arrive typed object; each caller passes valid ones
    close(client)
    return client._state.get(SessionState)


def default_file() -> Path:
    return Path(os.environ["HOME"]) / ".tokens" / "robinhood.session.json"


# Defaults and accepted values


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("given", [{}, {"session_dir": None}, {"session_dir": ""}])
def test_no_session_dir_means_tokens_under_the_home_directory(
    cls: ClientClass, given: dict[str, object]
):
    settings = built(cls, **given).settings

    assert settings == SessionSettings(
        session_file=default_file(),
        store_session=True,
        expires_in=86400,
        scope="internal",
        keep_alive_age=86400.0,
    )


@pytest.mark.parametrize("cls", CLIENTS)
def test_the_home_directory_is_read_when_the_client_is_built(
    cls: ClientClass, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    state = built(cls)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))

    assert state.settings.session_file != tmp_path / ".tokens" / "robinhood.session.json"
    assert built(cls).settings.session_file == tmp_path / ".tokens" / "robinhood.session.json"


@pytest.mark.parametrize("cls", CLIENTS)
def test_without_a_home_directory_the_client_needs_a_session_dir(
    cls: ClientClass, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    def no_home() -> Path:
        raise RuntimeError("Could not determine home directory.")

    monkeypatch.setattr(Path, "home", no_home)

    with pytest.raises(RuntimeError, match="home directory"):
        built(cls, store_session=False)
    assert built(cls, session_dir=tmp_path, store_session=False).settings.session_file == (
        tmp_path / "robinhood.session.json"
    )


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("wrap", [str, Path, StrPath], ids=["str", "Path", "PathLike"])
def test_an_absolute_session_dir_names_the_directory(cls: ClientClass, wrap: type, tmp_path: Path):
    settings = built(cls, session_dir=wrap(str(tmp_path / "sessions"))).settings

    assert settings.session_file == tmp_path / "sessions" / "robinhood.session.json"


@pytest.mark.parametrize("cls", CLIENTS)
def test_a_relative_session_dir_is_resolved_once_against_the_working_directory(
    cls: ClientClass, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    (tmp_path / "work").mkdir()
    monkeypatch.chdir(tmp_path / "work")

    state = built(cls, session_dir="a/../sessions")
    monkeypatch.chdir(tmp_path)

    assert state.settings.session_file == tmp_path / "work" / "sessions" / "robinhood.session.json"


# A leading ``~`` or ``~user``: the home directory here is a temporary one, never the real one.


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A temporary home directory, the one ``~`` names while the case runs."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    return home


@pytest.fixture
def work(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An empty working directory, made the current one while the case runs."""
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    return work


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("wrap", [str, Path, StrPath], ids=["str", "Path", "PathLike"])
def test_a_leading_tilde_names_the_home_directory(
    cls: ClientClass, wrap: type, home: Path, work: Path
):
    settings = built(cls, session_dir=wrap("~/sessions")).settings

    assert settings.session_file == home / "sessions" / "robinhood.session.json"
    assert list(work.iterdir()) == []


@posix_only("~user is looked up in the user database")
@pytest.mark.parametrize("cls", CLIENTS)
def test_a_leading_tilde_user_names_that_users_home_directory(
    cls: ClientClass, tmp_path: Path, work: Path, monkeypatch: pytest.MonkeyPatch
):
    user_home_at(monkeypatch, tmp_path / "users" / SYNTHETIC_USER)

    settings = built(cls, session_dir=f"~{SYNTHETIC_USER}/sessions").settings

    assert settings.session_file == (
        tmp_path / "users" / SYNTHETIC_USER / "sessions" / "robinhood.session.json"
    )


@pytest.mark.parametrize("cls", CLIENTS)
def test_a_tilde_after_the_first_part_is_kept(cls: ClientClass, home: Path, work: Path):
    settings = built(cls, session_dir="a/~/sessions").settings

    assert settings.session_file == work / "a" / "~" / "sessions" / "robinhood.session.json"


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize(
    "unknown",
    [
        pytest.param("user", marks=posix_only("~user is looked up in the user database")),
        pytest.param("home"),
    ],
)
def test_a_tilde_that_cant_be_expanded_raises_runtime_error_when_built(
    cls: ClientClass, unknown: str, work: Path, monkeypatch: pytest.MonkeyPatch
):
    if unknown == "user":
        user_home_at(monkeypatch, None)
        given = f"~{SYNTHETIC_USER}/sessions"
    else:
        no_home_lookup(monkeypatch)
        given = "~/sessions"

    with pytest.raises(RuntimeError, match="home directory"):
        cls(session_dir=given)

    assert list(work.iterdir()) == []


@pytest.mark.parametrize("cls", CLIENTS)
def test_session_name_is_in_the_file_name(cls: ClientClass, tmp_path: Path):
    settings = built(cls, session_dir=tmp_path, session_name="-second").settings

    assert settings.session_file == tmp_path / "robinhood-second.session.json"


@pytest.mark.parametrize("cls", CLIENTS)
def test_each_other_setting_is_kept_as_passed(cls: ClientClass, tmp_path: Path):
    settings = built(
        cls, session_dir=tmp_path, store_session=False, expires_in=1, scope="web_limited"
    ).settings

    assert (settings.store_session, settings.expires_in, settings.scope) == (
        False,
        1,
        "web_limited",
    )


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize(("age", "kept"), [(86400, 86400.0), (3600.5, 3600.5), (None, None)])
def test_keep_alive_age_is_kept_as_validated(cls: ClientClass, age: object, kept: float | None):
    # The refused values (-5, "x", ...) are test_keep_alive_rule's and test_keep_alive's.
    stored = built(cls, keep_alive_age=age).keep_alive_age

    assert stored == kept
    assert type(stored) is type(kept)


@pytest.mark.parametrize("cls", CLIENTS)
def test_locked_takes_the_named_lock_of_its_file(cls: ClientClass, tmp_path: Path):
    settings = built(cls, session_dir=tmp_path).settings
    routine = locking.locked(settings.session_file)

    next(routine)  # the directory step; skipped, not performed
    # Its answer is the file in its resolved directory, which tmp_path already is.
    effect = routine.send(settings.session_file)
    routine.close()

    assert isinstance(effect, LockEffect)
    assert effect.name == f"greenrobin_stocks._sessions:{settings.session_file}"


# Refused values: each raises when the client is built, naming the setting


REFUSED: list[tuple[str, object, type[Exception]]] = [
    ("session_dir", 42, TypeError),
    ("session_dir", b"synthetic-dir", TypeError),
    ("session_dir", BytesPath(), TypeError),
    ("session_dir", ["synthetic-dir"], TypeError),
    ("session_name", None, TypeError),
    ("session_name", 1, TypeError),
    ("store_session", 1, TypeError),
    ("store_session", "yes", TypeError),
    ("store_session", None, TypeError),
    ("expires_in", True, TypeError),
    ("expires_in", "86400", TypeError),
    ("expires_in", 1.5, TypeError),
    ("expires_in", None, TypeError),
    ("expires_in", 0, ValueError),
    ("expires_in", -1, ValueError),
    ("scope", None, TypeError),
    ("scope", 1, TypeError),
]


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize(
    ("setting", "value", "error"),
    REFUSED,
    ids=[f"{setting}-{value!r}" for setting, value, _ in REFUSED],
)
def test_a_refused_setting_raises_naming_it(
    cls: ClientClass, setting: str, value: object, error: type[Exception], tmp_path: Path
):
    settings: dict[str, object] = {"session_dir": tmp_path, setting: value}

    with pytest.raises(error, match=rf"^{setting} ") as excinfo:
        cls(**settings)  # pyright: ignore[reportArgumentType] -- the refused value is the test

    assert type(excinfo.value) is error
    for other in SETTING_NAMES:
        if other != setting:
            assert other not in str(excinfo.value)


# The settings' documentation


def test_client_doc_names_the_settings():
    assert _sessions.CLIENT_DOC
    for name in SETTING_NAMES:
        assert f"``{name}``" in _sessions.CLIENT_DOC, name
    assert "robinhood<session_name>.session.json" in _sessions.CLIENT_DOC
    assert "~/.tokens" in _sessions.CLIENT_DOC


def test_client_doc_states_the_constructors_default_expires_in_and_scope():
    (expires_in,) = {inspect.signature(cls).parameters["expires_in"].default for cls in CLIENTS}
    (scope,) = {inspect.signature(cls).parameters["scope"].default for cls in CLIENTS}
    text = " ".join(_sessions.CLIENT_DOC.split())

    assert f'they default to ``{expires_in}`` and ``"{scope}"``' in text


def test_client_doc_states_the_margin_renewal_uses():
    text = " ".join(_sessions.CLIENT_DOC.split())

    assert f"within {RENEW_MARGIN_SECONDS} seconds of the end of its lifetime" in text
    assert f"lifetime is {RENEW_MARGIN_SECONDS} seconds or less" in text


@pytest.mark.parametrize("cls", CLIENTS)
def test_client_doc_is_in_both_class_docstrings(cls: ClientClass):
    assert _sessions.CLIENT_DOC in (cls.__doc__ or "")
