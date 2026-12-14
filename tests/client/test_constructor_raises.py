"""The constructors' ``Raises:`` sections: what they name is what a bad setting raises.

Each exception a constructor's docstring names is raised by building that client with a bad
``http_client``, ``timeout``, ``max_retries`` or session setting, or with no home directory;
each such case raises an exception the section names. The two sections are twins.
"""

from pathlib import Path

import httpx2
import pytest

from greenrobin_stocks import AsyncClient, Client
from tests.docstring_raises import entries, raised

pytestmark = pytest.mark.unit

ClientClass = type[Client | AsyncClient]
CLIENTS = [Client, AsyncClient]
# Each constructor's entries name its own client's httpx2 class.
HTTPX2_CLASS = {Client: "httpx2.Client", AsyncClient: "httpx2.AsyncClient"}
# An httpx2 client of the other kind, which each constructor refuses.
OTHER_HTTP_CLIENT = {Client: httpx2.AsyncClient, AsyncClient: httpx2.Client}

# One bad setting per case, with the exception it raises.
BAD_SETTINGS: list[tuple[str, dict[str, object], type[Exception]]] = [
    ("timeout-type", {"timeout": "30"}, TypeError),
    ("timeout-range", {"timeout": 0}, ValueError),
    ("max_retries-type", {"max_retries": 1.5}, TypeError),
    ("max_retries-below", {"max_retries": -1}, ValueError),
    ("max_retries-above", {"max_retries": 11}, ValueError),
    ("session_path-type", {"session_path": 7}, TypeError),
    ("session_name-type", {"session_name": None}, TypeError),
    ("store_session-type", {"store_session": 1}, TypeError),
    ("expires_in-type", {"expires_in": "86400"}, TypeError),
    ("expires_in-range", {"expires_in": 0}, ValueError),
    ("scope-type", {"scope": None}, TypeError),
    ("keep_alive_age-type", {"keep_alive_age": "1"}, TypeError),
    ("keep_alive_age-range", {"keep_alive_age": 0}, ValueError),
]


@pytest.mark.parametrize("cls", CLIENTS)
def test_each_constructor_names_type_value_and_runtime_errors(cls: ClientClass):
    assert raised(cls.__init__) == {TypeError, ValueError, RuntimeError}


@pytest.mark.parametrize("cls", CLIENTS)
def test_the_type_error_entry_names_the_http_client_class(cls: ClientClass):
    assert HTTPX2_CLASS[cls] in entries(cls.__init__)["TypeError"]


def test_the_two_raises_sections_differ_only_in_their_httpx2_class():
    sync, coroutine = (
        {
            name: text.replace(HTTPX2_CLASS[cls], "<httpx2 class>")
            for name, text in entries(cls.__init__).items()
        }
        for cls in CLIENTS
    )

    assert coroutine == sync


@pytest.mark.parametrize("cls", CLIENTS)
def test_an_http_client_of_the_other_kind_raises_a_named_type_error(cls: ClientClass):
    other = OTHER_HTTP_CLIENT[cls]()

    with pytest.raises(TypeError, match="http_client must be an httpx2") as caught:
        cls(http_client=other)  # pyright: ignore[reportArgumentType] -- the refused kind

    assert type(caught.value) in raised(cls.__init__)


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize(
    ("bad", "error"),
    [pytest.param(bad, error, id=case) for case, bad, error in BAD_SETTINGS],
)
def test_a_bad_setting_raises_a_named_exception(
    cls: ClientClass, bad: dict[str, object], error: type[Exception], tmp_path: Path
):
    settings: dict[str, object] = {"session_path": tmp_path, **bad}
    (name,) = bad

    with pytest.raises(error, match=name) as caught:
        cls(**settings)  # pyright: ignore[reportArgumentType] -- each case passes a refused value

    assert type(caught.value) in raised(cls.__init__)


@pytest.mark.parametrize("cls", CLIENTS)
def test_no_home_directory_raises_a_named_runtime_error(
    cls: ClientClass, monkeypatch: pytest.MonkeyPatch
):
    def no_home() -> Path:
        raise RuntimeError("Could not determine home directory.")

    monkeypatch.setattr(Path, "home", no_home)

    with pytest.raises(RuntimeError, match="home directory") as caught:
        cls()

    assert type(caught.value) in raised(cls.__init__)
