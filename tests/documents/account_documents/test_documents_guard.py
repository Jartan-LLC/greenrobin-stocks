"""The login guard (AC-001-6, AC-002-6) and the saves kept off the event loop (AC-001-7, AC-002-7)."""

import pathlib
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from greenrobin_stocks import Client, LoginRequiredError
from tests.conftest import HttpMock
from tests.documents.account_documents.support import (
    ID_1,
    ID_2,
    document,
    download_url,
    files_under,
    pdf,
    register_pages,
)
from tests.harness import HarnessRun

pytestmark = pytest.mark.unit


def list_documents(client: Client, folder: Path) -> object:
    return client.get_documents()


def download_one(client: Client, folder: Path) -> object:
    return client.download_document(download_url(ID_1), name="statement", dirpath=folder)


def download_one_by_default(client: Client, folder: Path) -> object:
    return client.download_document(download_url(ID_1))


def download_all(client: Client, folder: Path) -> object:
    return client.download_all_documents(dirpath=folder)


def download_all_by_default(client: Client, folder: Path) -> object:
    return client.download_all_documents()


CALLS = [
    list_documents,
    download_one,
    download_one_by_default,
    download_all,
    download_all_by_default,
]


# AC-001-6, AC-002-6: a client not logged in sends nothing and creates nothing


@pytest.mark.parametrize("call", CALLS)
def test_a_client_not_logged_in_raises_and_does_nothing(
    logged_out_client: Client,
    http: HttpMock,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    call: Callable[[Client, Path], object],
):
    monkeypatch.chdir(tmp_path)
    register_pages(http, [document(ID_1)])
    http.get(download_url(ID_1), body=pdf(ID_1))

    with pytest.raises(LoginRequiredError, match=r"can only be called when logged in$"):
        call(logged_out_client, tmp_path / "d")

    assert http.calls == []
    assert files_under(tmp_path) == []


def test_the_login_is_checked_before_the_inputs(logged_out_client: Client, http: HttpMock):
    with pytest.raises(LoginRequiredError):
        logged_out_client.download_document("")


# AC-001-7, AC-002-7: directories and files are written off the event loop's thread


@pytest.fixture
def disk_threads(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, int]]:
    """Each ``Path.mkdir`` and ``Path.write_bytes`` call's name and thread, in order."""
    seen: list[tuple[str, int]] = []
    for name in ("mkdir", "write_bytes"):
        original = getattr(pathlib.Path, name)

        def recorded(
            self: Path, *args: Any, _name: str = name, _original: Any = original, **kwargs: Any
        ) -> Any:
            seen.append((_name, threading.get_ident()))
            return _original(self, *args, **kwargs)

        monkeypatch.setattr(pathlib.Path, name, recorded)
    return seen


def assert_on_the_drivers_thread(seen: list[tuple[str, int]], run: HarnessRun) -> None:
    assert {name for name, _ in seen} == {"mkdir", "write_bytes"}
    here = threading.get_ident()
    if run.kind == "AsyncClient":
        assert all(thread != here for _, thread in seen)
    else:
        assert run.kind == "Client"
        assert all(thread == here for _, thread in seen)


def test_download_document_saves_off_the_event_loop(
    client: Client,
    http: HttpMock,
    harness_run: HarnessRun,
    tmp_path: Path,
    disk_threads: list[tuple[str, int]],
):
    http.get(download_url(ID_1), body=pdf(ID_1))

    saved = client.download_document(download_url(ID_1), dirpath=tmp_path / "d")

    assert saved.read_bytes() == pdf(ID_1)
    assert_on_the_drivers_thread(disk_threads, harness_run)


def test_download_all_documents_saves_off_the_event_loop(
    client: Client,
    http: HttpMock,
    harness_run: HarnessRun,
    tmp_path: Path,
    disk_threads: list[tuple[str, int]],
):
    register_pages(http, [document(ID_1), document(ID_2)])
    http.get(download_url(ID_1), body=pdf(ID_1))
    http.get(download_url(ID_2), body=pdf(ID_2))

    saved = client.download_all_documents(dirpath=tmp_path / "d")

    assert len(saved) == 2
    assert [name for name, _ in disk_threads].count("write_bytes") == 2
    assert_on_the_drivers_thread(disk_threads, harness_run)
