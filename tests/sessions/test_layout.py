"""The sessions package's layout: its leaf record module, its settings, and its state's encapsulation.

The leaf check reads the module's source with ``ast``; the planted cases run the same scan over
written sources, so they show it flags what it looks for. The other cases build real clients,
which send nothing.
"""

import ast
import asyncio
from pathlib import Path
from typing import cast

import pytest

import greenrobin_stocks
from greenrobin_stocks._sessions import SessionConstructArgs, record
from greenrobin_stocks._sessions.settings import SessionSettings, resolve_settings
from greenrobin_stocks._sessions.state import SessionState

pytestmark = pytest.mark.unit

AnyClient = greenrobin_stocks.Client | greenrobin_stocks.AsyncClient
CLIENTS = [greenrobin_stocks.Client, greenrobin_stocks.AsyncClient]
SESSIONS = "greenrobin_stocks._sessions"


def sessions_imports(source: str) -> list[str]:
    """Return each module of the sessions package that ``source`` imports, relative ones too."""
    found: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found += [alias.name for alias in node.names if alias.name.startswith(SESSIONS)]
        elif isinstance(node, ast.ImportFrom) and (
            node.level > 0 or (node.module or "").startswith(SESSIONS)
        ):
            found.append("." * node.level + (node.module or ""))
    return found


def test_the_record_module_imports_no_other_module_of_the_sessions_package():
    source = Path(record.__file__).read_text(encoding="utf-8")

    assert sessions_imports(source) == []


@pytest.mark.parametrize(
    ("planted", "found"),
    [
        ("import greenrobin_stocks._sessions.state\n", ["greenrobin_stocks._sessions.state"]),
        ("from greenrobin_stocks._sessions import wire\n", ["greenrobin_stocks._sessions"]),
        ("from greenrobin_stocks._sessions.store import load\n", [f"{SESSIONS}.store"]),
        ("from . import state\n", ["."]),
        ("from .state import Session\n", [".state"]),
        ("def f():\n    from greenrobin_stocks._sessions import state\n", [SESSIONS]),
    ],
)
def test_the_scan_flags_a_planted_import_of_the_sessions_package(planted: str, found: list[str]):
    source = Path(record.__file__).read_text(encoding="utf-8") + planted

    assert sessions_imports(source) == found


def test_the_scan_ignores_imports_of_other_packages():
    source = "import greenrobin_stocks._core\nfrom greenrobin_stocks._request import request\n"

    assert sessions_imports(source) == []


# SessionState: every attribute read-only


def built(cls: type[AnyClient]) -> SessionState:
    client = cls()
    if isinstance(client, greenrobin_stocks.AsyncClient):
        asyncio.run(client.close())
    else:
        client.close()
    return client._state.get(SessionState)


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize(
    "attribute",
    [
        "settings",
        "keep_alive_age",
        "private_lock_name",
        "login_lock_name",
        "current",
        "renewal_hold",
    ],
)
def test_assigning_a_session_state_attribute_raises(cls: type[AnyClient], attribute: str):
    state = built(cls)
    before = getattr(state, attribute)

    with pytest.raises(AttributeError, match=attribute):
        setattr(state, attribute, before)

    assert getattr(state, attribute) is before


@pytest.mark.parametrize("cls", CLIENTS)
def test_the_settings_stay_readable(cls: type[AnyClient]):
    state = built(cls)

    assert isinstance(state.settings, SessionSettings)
    assert state.keep_alive_age == state.settings.keep_alive_age == 86400.0


# SessionSettings: keep_alive_age validated with the other settings


def settings_with(tmp_path: Path, keep_alive_age: object) -> SessionConstructArgs:
    # Cast: a refused value arrives untyped, as a caller may pass it.
    return cast(
        "SessionConstructArgs",
        {
            "session_path": tmp_path,
            "session_name": "",
            "store_session": True,
            "expires_in": 86400,
            "scope": "internal",
            "keep_alive_age": keep_alive_age,
        },
    )


@pytest.mark.parametrize(
    "value", [0, -5, float("nan"), float("inf"), 10**400, True, "x", [1]], ids=repr
)
@pytest.mark.parametrize("cls", CLIENTS)
def test_the_settings_refuse_a_bad_keep_alive_age_as_building_a_client_does(
    cls: type[AnyClient], tmp_path: Path, value: object
):
    with pytest.raises((TypeError, ValueError)) as built_error:
        cls(session_path=tmp_path, keep_alive_age=value)  # pyright: ignore[reportArgumentType] -- the refused value under test

    with pytest.raises(type(built_error.value)) as resolved_error:
        resolve_settings(settings_with(tmp_path, value))

    assert str(resolved_error.value) == str(built_error.value)
    assert str(resolved_error.value).startswith("keep_alive_age must be a positive number")


@pytest.mark.parametrize(("given", "kept"), [(3600, 3600.0), (0.5, 0.5), (None, None)])
def test_the_settings_hold_the_validated_keep_alive_age(
    tmp_path: Path, given: object, kept: float | None
):
    settings = resolve_settings(settings_with(tmp_path, given))

    assert settings.keep_alive_age == kept
    assert type(settings.keep_alive_age) is type(kept)
