"""The session state types, their exports, and the test isolation of this directory."""

import asyncio
import dataclasses
import os
from pathlib import Path

import pytest

import greenrobin_stocks
from greenrobin_stocks import _sessions
from greenrobin_stocks._sessions import store
from greenrobin_stocks._sessions.state import (
    LoginKind,
    LoginState,
    Session,
    SessionRecord,
    SessionState,
)

pytestmark = pytest.mark.unit

BEARER = "Bearer"
ACCESS = "synthetic-access-1"
REFRESH = "synthetic-refresh-1"
DEVICE = "synthetic-device-1"
ACCESS_2 = "synthetic-access-2"
REFRESH_2 = "synthetic-refresh-2"
DEVICE_2 = "synthetic-device-2"

AnyClient = greenrobin_stocks.Client | greenrobin_stocks.AsyncClient
CLIENTS = [greenrobin_stocks.Client, greenrobin_stocks.AsyncClient]

RECORD = SessionRecord(
    token_type=BEARER,
    access_token=ACCESS,
    refresh_token=REFRESH,
    device_token=DEVICE,
    issued_at=1_700_000_000.0,
    expires_in=86400,
    scope="internal",
    username=None,
)


def close(client: AnyClient) -> None:
    if isinstance(client, greenrobin_stocks.AsyncClient):
        asyncio.run(client.close())
    else:
        client.close()


# LoginKind and LoginState


def test_login_kind_has_the_three_kinds():
    assert [(kind.name, kind.value) for kind in LoginKind] == [
        ("FULL", "full"),
        ("STORED_SESSION", "stored_session"),
        ("TOKEN", "token"),
    ]
    assert LoginKind("token") is LoginKind.TOKEN


def test_login_state_is_frozen_and_keyword_only(tmp_path: Path):
    state = LoginState(logged_in=True, kind=LoginKind.FULL, session_file=tmp_path)

    assert (state.logged_in, state.kind, state.session_file) == (True, LoginKind.FULL, tmp_path)
    assert state == LoginState(logged_in=True, kind=LoginKind.FULL, session_file=tmp_path)
    with pytest.raises(dataclasses.FrozenInstanceError):
        state.logged_in = False  # pyright: ignore[reportAttributeAccessIssue] -- assigning a frozen field is the test
    with pytest.raises(TypeError):
        LoginState(True, LoginKind.FULL, tmp_path)  # pyright: ignore[reportCallIssue] -- positional arguments are the test


def test_login_state_docstring_names_each_field():
    doc = LoginState.__doc__ or ""

    for field in dataclasses.fields(LoginState):
        assert f"{field.name}:" in doc, field.name


# SessionRecord and Session


def test_same_pair_compares_both_tokens_only():
    other_fields = dataclasses.replace(
        RECORD, device_token=DEVICE_2, issued_at=1.0, expires_in=1, scope="x"
    )

    assert RECORD.same_pair(other_fields)
    assert not RECORD.same_pair(dataclasses.replace(RECORD, access_token=ACCESS_2))
    assert not RECORD.same_pair(dataclasses.replace(RECORD, refresh_token=REFRESH_2))
    assert not RECORD.same_pair(dataclasses.replace(RECORD, access_token=None))


def test_record_and_session_are_frozen(tmp_path: Path):
    session = Session(record=RECORD, kind=LoginKind.FULL, session_file=tmp_path)

    with pytest.raises(dataclasses.FrozenInstanceError):
        RECORD.access_token = None  # pyright: ignore[reportAttributeAccessIssue] -- assigning a frozen field is the test
    with pytest.raises(dataclasses.FrozenInstanceError):
        session.kind = LoginKind.TOKEN  # pyright: ignore[reportAttributeAccessIssue] -- assigning a frozen field is the test


@pytest.mark.parametrize("cls", CLIENTS)
def test_the_current_session_is_replaced_whole(cls: type[AnyClient], tmp_path: Path):
    client = cls(session_path=tmp_path)
    close(client)
    state = client._state.get(SessionState)
    first = Session(record=RECORD, kind=LoginKind.FULL, session_file=tmp_path)
    renewed = dataclasses.replace(RECORD, access_token=ACCESS_2)
    second = Session(record=renewed, kind=LoginKind.FULL, session_file=tmp_path)

    assert state.current is None
    state._set_current(first)
    assert state.current is first
    state._set_current(second)
    assert state.current is second
    assert first.record is RECORD
    state._set_current(None)
    assert state.current is None


@pytest.mark.parametrize("cls", CLIENTS)
def test_two_clients_have_independent_session_states(cls: type[AnyClient], tmp_path: Path):
    one, two = cls(session_path=tmp_path), cls(session_path=tmp_path)
    close(one)
    close(two)
    first, second = one._state.get(SessionState), two._state.get(SessionState)

    first._set_current(Session(record=RECORD, kind=LoginKind.TOKEN, session_file=None))

    assert first is not second
    assert second.current is None
    assert first.settings == second.settings


# Exports


def test_login_state_and_login_kind_are_exported():
    assert {"LoginKind", "LoginState", "VerificationTimeoutError"} <= set(_sessions.__all__)
    assert "LoginKind" in greenrobin_stocks.__all__
    assert "LoginState" in greenrobin_stocks.__all__
    assert greenrobin_stocks.LoginKind is LoginKind
    assert greenrobin_stocks.LoginState is LoginState


def test_write_private_is_importable_from_the_slot_but_not_exported():
    from greenrobin_stocks._sessions import write_private  # noqa: PLC0415

    assert write_private is store.write_private
    assert "write_private" not in _sessions.__all__
    assert "write_private" not in greenrobin_stocks.__all__
    assert not hasattr(greenrobin_stocks, "write_private")


# Isolation: HOME and USERPROFILE at one temporary directory


def test_home_and_profile_point_at_one_temporary_directory(
    tmp_path_factory: pytest.TempPathFactory,
):
    home = Path(os.environ["HOME"])

    assert os.environ["USERPROFILE"] == os.environ["HOME"]
    assert home.is_relative_to(tmp_path_factory.getbasetemp())
    assert Path.home() == home
