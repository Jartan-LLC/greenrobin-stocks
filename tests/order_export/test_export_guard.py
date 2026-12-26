"""The login guard, the write off the event loop, no leak, no records and nothing remembered."""

import logging
import pathlib
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from greenrobin_stocks import Client, LoginRequiredError, RequestRefusedError
from tests.conftest import API, HttpMock
from tests.harness import HarnessRun
from tests.order_export.support import (
    ACCOUNT,
    CRYPTO_ACCOUNTS_URL,
    CRYPTO_ORDERS_URL,
    INSTRUMENTS_URL,
    OPTION_ORDERS_URL,
    ORDERS_URL,
    PAIRS_URL,
    RECORDED_ACCOUNT,
    answer_listing,
    btc_pair,
    crypto_order,
    files_under,
    instrument_id,
    instrument_record,
    option_order,
    page,
    register_crypto_account,
    register_instruments,
    register_pages,
    requested,
    stock_order,
)
from tests.request.leak_check import leak_check

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def one_crypto_account(http: HttpMock) -> None:
    """The login's one crypto account, in the listing the crypto export reads first."""
    register_crypto_account(http)


def register_every_history(http: HttpMock) -> None:
    """Answer the listing, and each export's reads with one written order and what it needs."""
    answer_listing(http)
    default = {"account_numbers": RECORDED_ACCOUNT}
    register_pages(http, ORDERS_URL, [stock_order(1)], query=default)
    register_instruments(http, [instrument_id(1)], [instrument_record(instrument_id(1), "AAA")])
    register_pages(http, OPTION_ORDERS_URL, [option_order(1)], query=default)
    register_pages(http, CRYPTO_ORDERS_URL, [crypto_order(1)])
    register_pages(http, PAIRS_URL, [btc_pair()])


def stock(client: Client, folder: Path, **options: Any) -> Path:
    return client.export_completed_stock_orders(folder, file_name="out", **options)


def option(client: Client, folder: Path, **options: Any) -> Path:
    return client.export_completed_option_orders(folder, file_name="out", **options)


def crypto(client: Client, folder: Path, **options: Any) -> Path:
    return client.export_completed_crypto_orders(folder, file_name="out", **options)


EXPORTS = [stock, option, crypto]
Export = Callable[..., Path]


# A client not logged in sends nothing and writes nothing


@pytest.mark.parametrize("export", EXPORTS)
def test_a_client_not_logged_in_raises_and_does_nothing(
    logged_out_client: Client, http: HttpMock, tmp_path: Path, export: Export
):
    register_every_history(http)

    with pytest.raises(
        LoginRequiredError, match=r"needs a logged-in client: call login\(\) first$"
    ):
        export(logged_out_client, tmp_path)

    assert http.calls == []
    assert files_under(tmp_path) == []


@pytest.mark.parametrize("export", EXPORTS)
def test_the_login_is_checked_before_the_inputs(
    logged_out_client: Client, http: HttpMock, export: Export
):
    with pytest.raises(LoginRequiredError):
        export(logged_out_client, 5)


# The folder is checked, and the file resolved and written, off the event loop's thread


@pytest.fixture
def disk_threads(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, int]]:
    """Each ``Path.is_dir``, ``open``, ``resolve`` and ``replace`` call's name and thread, in order."""
    seen: list[tuple[str, int]] = []
    for name in ("is_dir", "open", "resolve", "replace"):
        original = getattr(pathlib.Path, name)

        def recorded(
            self: Path, *args: Any, _name: str = name, _original: Any = original, **kwargs: Any
        ) -> Any:
            seen.append((_name, threading.get_ident()))
            return _original(self, *args, **kwargs)

        monkeypatch.setattr(pathlib.Path, name, recorded)
    return seen


@pytest.mark.parametrize("export", EXPORTS)
def test_the_write_runs_off_the_event_loop(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    harness_run: HarnessRun,
    tmp_path: Path,
    disk_threads: list[tuple[str, int]],
    export: Export,
):
    register_every_history(http)
    disk_threads.clear()  # the fixture reads above, on this thread

    path = export(client, tmp_path)

    assert path.exists()
    assert {name for name, _ in disk_threads} >= {"is_dir", "resolve", "replace"}
    here = threading.get_ident()
    if harness_run.kind == "AsyncClient":
        assert all(thread != here for _, thread in disk_threads)
    else:
        assert harness_run.kind == "Client"
        assert all(thread == here for _, thread in disk_threads)


# The account number appears in no record and no exception


@pytest.mark.parametrize("export", [stock, option])
def test_a_successful_export_leaks_no_account_number(
    client: Client, http: HttpMock, tmp_path: Path, export: Export
):
    answer_listing(http, RECORDED_ACCOUNT, ACCOUNT)
    stock_order_of_account = stock_order(1, account=f"{API}/accounts/{ACCOUNT}/")
    register_pages(http, ORDERS_URL, [stock_order_of_account], query={"account_numbers": ACCOUNT})
    register_instruments(http, [instrument_id(1)], [instrument_record(instrument_id(1), "AAA")])
    option_order_of_account = option_order(1, account_number=ACCOUNT)
    register_pages(
        http, OPTION_ORDERS_URL, [option_order_of_account], query={"account_numbers": ACCOUNT}
    )

    with leak_check(ACCOUNT) as check:
        export(client, tmp_path, account_number=ACCOUNT)

    assert check.records


@pytest.mark.parametrize(
    ("export", "url"), [(stock, ORDERS_URL), (option, OPTION_ORDERS_URL)], ids=["stock", "option"]
)
def test_a_failed_export_leaks_no_account_number(
    client: Client, http: HttpMock, tmp_path: Path, export: Export, url: str
):
    answer_listing(http, RECORDED_ACCOUNT, ACCOUNT)
    first = page([], f"{url}?account_numbers={ACCOUNT}&cursor=2")
    http.get(url, query={"account_numbers": ACCOUNT}, json=first)
    http.get(url, query={"account_numbers": ACCOUNT, "cursor": "2"}, status=500, body="synthetic")

    with leak_check(ACCOUNT) as check:
        with pytest.raises(RequestRefusedError) as raised:
            export(client, tmp_path, account_number=ACCOUNT)
        check.inspect(raised.value)

    assert files_under(tmp_path) == []


# The export logs nothing of its own


@pytest.mark.parametrize("export", EXPORTS)
def test_the_export_logs_nothing_of_its_own(
    client: Client,
    http: HttpMock,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    export: Export,
):
    register_every_history(http)

    with caplog.at_level(logging.DEBUG):
        export(client, tmp_path)

    names = {record.name for record in caplog.records}
    assert any(name.startswith("greenrobin_stocks._request") for name in names)
    assert not any(name.startswith("greenrobin_stocks._order_export") for name in names)


# A repeated export reads everything again


def test_a_repeated_stock_export_reads_its_symbols_again(
    client: Client, http: HttpMock, tmp_path: Path
):
    register_every_history(http)

    stock(client, tmp_path)
    stock(client, tmp_path)

    calls = requested(http)
    assert sum(call.startswith(f"GET {ORDERS_URL}?account_numbers=") for call in calls) == 2
    assert sum(call.startswith(f"GET {INSTRUMENTS_URL}?ids=") for call in calls) == 2


def test_a_repeated_crypto_export_reads_the_pairs_again(
    client: Client, http: HttpMock, tmp_path: Path
):
    register_every_history(http)

    crypto(client, tmp_path)
    crypto(client, tmp_path)

    assert (
        requested(http)
        == [
            f"GET {CRYPTO_ACCOUNTS_URL}",
            f"GET {CRYPTO_ORDERS_URL}",
            f"GET {PAIRS_URL}",
        ]
        * 2
    )
