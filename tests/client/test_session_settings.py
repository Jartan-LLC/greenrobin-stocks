"""The session settings on both constructors, handed unchanged to the ``_sessions`` hook.

The constructors take the settings ``SessionConstructArgs`` lists and pass each, by
keyword, to ``_sessions.construct``, which a recorder replaces here; the hook's behaviour is
the sessions package's. No test sends a request.
"""

import asyncio
import inspect
import os
import pathlib
import re
import typing

import httpx2
import pytest

import greenrobin_stocks
from greenrobin_stocks import _request, _sessions
from greenrobin_stocks._core import OMITTED, ClientState
from greenrobin_stocks._sessions import SessionConstructArgs

pytestmark = pytest.mark.unit

ClientClass = type[greenrobin_stocks.Client | greenrobin_stocks.AsyncClient]
CLIENTS = [greenrobin_stocks.Client, greenrobin_stocks.AsyncClient]

# Name, annotation and default of each parameter after http_client.
AFTER_HTTP_CLIENT: list[tuple[str, object, object]] = [
    ("timeout", float, OMITTED),
    ("session_path", str | os.PathLike[str] | None, None),
    ("session_name", str, ""),
    ("store_session", bool, True),
    ("expires_in", int, 86400),
    ("scope", str, "internal"),
    ("keep_alive_age", float | None, 86400),
]
SETTINGS = [name for name, _, _ in AFTER_HTTP_CLIENT[1:]]
DEFAULTS = {name: default for name, _, default in AFTER_HTTP_CLIENT[1:]}
HTTP_CLIENT = {
    greenrobin_stocks.Client: httpx2.Client | None,
    greenrobin_stocks.AsyncClient: httpx2.AsyncClient | None,
}


class HookCalls:
    """Records each call of a construction hook: its state, positional and keyword arguments."""

    def __init__(self) -> None:
        self.calls: list[tuple[ClientState, tuple[object, ...], dict[str, object]]] = []

    def __call__(self, state: ClientState, *args: object, **kwargs: object) -> None:
        self.calls.append((state, args, kwargs))


@pytest.fixture
def sessions_hook(monkeypatch: pytest.MonkeyPatch) -> HookCalls:
    hook = HookCalls()
    monkeypatch.setattr(_sessions, "construct", hook)
    return hook


def close(client: greenrobin_stocks.Client | greenrobin_stocks.AsyncClient) -> None:
    if isinstance(client, greenrobin_stocks.AsyncClient):
        asyncio.run(client.close())
    else:
        client.close()


# The constructors' parameters


@pytest.mark.parametrize("cls", CLIENTS)
def test_both_constructors_take_their_settings_keyword_only(cls: ClientClass):
    own = ["http_client", *[n for n, _, _ in AFTER_HTTP_CLIENT]]
    every = list(inspect.signature(cls.__init__, eval_str=True).parameters.values())[1:]
    parameters = [p for p in every if p.name in own]

    assert [p.name for p in parameters] == own
    assert all(p.kind is inspect.Parameter.KEYWORD_ONLY for p in every)
    http_client, *rest = parameters
    assert http_client.default is None
    assert http_client.annotation == HTTP_CLIENT[cls]
    for parameter, (name, annotation, default) in zip(rest, AFTER_HTTP_CLIENT, strict=True):
        assert parameter.annotation == annotation, name
        assert type(parameter.default) is type(default), name
        assert parameter.default == default, name
    assert rest[0].default is OMITTED
    assert rest[1].default is None


# The settings reach the _sessions hook unchanged


@pytest.mark.parametrize("cls", CLIENTS)
def test_an_omitted_setting_reaches_the_hook_as_its_default(
    cls: ClientClass, sessions_hook: HookCalls
):
    client = cls()
    close(client)

    [(state, args, kwargs)] = sessions_hook.calls
    assert state is client._state
    assert args == ()
    assert kwargs == DEFAULTS
    assert kwargs["store_session"] is True


@pytest.mark.parametrize("cls", CLIENTS)
def test_each_passed_setting_reaches_the_hook_as_the_same_object(
    cls: ClientClass, sessions_hook: HookCalls
):
    passed: dict[str, object] = {
        "session_path": pathlib.Path("synthetic", "sessions"),
        "session_name": "-".join(["synthetic", "name"]),
        "store_session": False,
        "expires_in": 10**12,
        "scope": "".join(["web", "_limited"]),
        "keep_alive_age": 3600.5,
    }

    client = cls(**passed)  # pyright: ignore[reportArgumentType]
    close(client)

    [(state, _, kwargs)] = sessions_hook.calls
    assert state is client._state
    assert list(kwargs) == SETTINGS
    assert all(kwargs[name] is passed[name] for name in SETTINGS)


@pytest.mark.parametrize("cls", CLIENTS)
def test_a_wrong_typed_setting_reaches_the_hook_unchecked_and_is_not_stored(
    cls: ClientClass, sessions_hook: HookCalls
):
    wrong: dict[str, object] = {
        "session_path": 42,
        "session_name": ["not", "a", "str"],
        "store_session": "yes",
        "expires_in": "soon",
        "scope": 7,
        "keep_alive_age": "1h",
    }

    client = cls(**wrong)  # pyright: ignore[reportArgumentType]
    close(client)

    [(_, _, kwargs)] = sessions_hook.calls
    assert all(kwargs[name] is wrong[name] for name in SETTINGS)
    assert list(vars(client)) == ["_state"]


@pytest.mark.parametrize("cls", CLIENTS)
def test_the_request_hook_still_receives_timeout_and_max_retries(
    cls: ClientClass, sessions_hook: HookCalls, monkeypatch: pytest.MonkeyPatch
):
    request_hook = HookCalls()
    monkeypatch.setattr(_request, "construct", request_hook)

    timed = cls(timeout=5)
    default = cls()
    close(timed)
    close(default)

    assert request_hook.calls == [
        (timed._state, (), {"timeout": 5, "max_retries": _request.MAX_RETRIES}),
        (default._state, (), {"timeout": OMITTED, "max_retries": _request.MAX_RETRIES}),
    ]
    assert request_hook.calls[1][2]["timeout"] is OMITTED
    assert [kwargs for _, _, kwargs in sessions_hook.calls] == [DEFAULTS, DEFAULTS]


# The hook's shape


def test_the_sessions_hook_takes_the_state_and_the_settings_by_keyword():
    parameters = inspect.signature(_sessions.construct).parameters

    assert [(p.name, p.kind) for p in parameters.values()] == [
        ("state", inspect.Parameter.POSITIONAL_OR_KEYWORD),
        ("settings", inspect.Parameter.VAR_KEYWORD),
    ]


def test_the_settings_typeddict_has_exactly_the_constructors_settings_as_required_keys():
    constructor = inspect.signature(greenrobin_stocks.Client.__init__, eval_str=True).parameters

    assert SessionConstructArgs.__required_keys__ == frozenset(SETTINGS)
    assert SessionConstructArgs.__optional_keys__ == frozenset()
    assert typing.get_type_hints(SessionConstructArgs) == {
        name: constructor[name].annotation for name in SETTINGS
    }


def test_the_settings_typeddict_is_not_exported():
    assert "SessionConstructArgs" not in _sessions.__all__
    assert "SessionConstructArgs" not in greenrobin_stocks.__all__


# The constructors' docstrings


@pytest.mark.parametrize("cls", CLIENTS)
def test_each_constructor_docstring_has_an_entry_for_every_parameter(cls: ClientClass):
    doc = cls.__init__.__doc__ or ""
    args = doc.split("Args:", 1)[1]

    for name in ["http_client", *[n for n, _, _ in AFTER_HTTP_CLIENT]]:
        assert re.search(rf"^\s+{name}: \S", args, re.MULTILINE), name
    assert "{" not in doc
    assert "}" not in doc
