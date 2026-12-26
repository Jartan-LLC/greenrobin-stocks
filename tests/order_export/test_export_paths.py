"""Where each export writes and what it returns, by the rules the exports share.

Each case runs every export over an empty history, so the file holds the header only.
"""

import datetime
import os
import time
from pathlib import Path
from typing import Any

import pytest

from greenrobin_stocks import Client
from tests.conftest import HttpMock
from tests.harness import FakeClock, HarnessRun
from tests.order_export.support import (
    CRYPTO_HEADER,
    CRYPTO_ORDERS_URL,
    OPTION_HEADER,
    OPTION_ORDERS_URL,
    ORDERS_URL,
    STOCK_HEADER,
    answer_listing,
    files_under,
    page,
    read_csv,
    register_crypto_account,
)

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def one_crypto_account(http: HttpMock) -> None:
    """The login's one crypto account, in the listing the crypto export reads first."""
    register_crypto_account(http)


# Each export: its default name's kind, its method, its history URL and its header.
EXPORTS = [
    pytest.param(("stock", "export_completed_stock_orders", ORDERS_URL, STOCK_HEADER), id="stock"),
    pytest.param(
        ("option", "export_completed_option_orders", OPTION_ORDERS_URL, OPTION_HEADER), id="option"
    ),
    pytest.param(
        ("crypto", "export_completed_crypto_orders", CRYPTO_ORDERS_URL, CRYPTO_HEADER), id="crypto"
    ),
]
Export = tuple[str, str, str, list[str]]


class BytesPath:
    """An ``os.PathLike`` whose path is bytes."""

    def __fspath__(self) -> bytes:
        return b"out"


def export(client: Client, kind: Export, dir_path: Any, **options: Any) -> Any:
    return getattr(client, kind[1])(dir_path, **options)


@pytest.fixture
def empty_history(http: HttpMock) -> None:
    """Answer the account listing, and each history with one empty page."""
    answer_listing(http)
    for url in (ORDERS_URL, OPTION_ORDERS_URL, CRYPTO_ORDERS_URL):
        http.get(url, json=page([]))


# The file lands under dir_path, never in the working directory


@pytest.mark.parametrize("kind", EXPORTS)
@pytest.mark.usefixtures("empty_history")
def test_a_named_file_lands_under_dir_path_and_its_absolute_path_is_returned(
    client: Client, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: Export
):
    working, target = tmp_path / "working", tmp_path / "target"
    working.mkdir()
    target.mkdir()
    monkeypatch.chdir(working)

    result = export(client, kind, target, file_name="stocks")

    assert isinstance(result, Path)
    assert result.is_absolute()
    assert result == (target / "stocks.csv").resolve()
    assert read_csv(result) == [kind[3]]
    assert files_under(working) == []
    assert files_under(target) == ["stocks.csv"]


# Every form of dir_path names the same directory


@pytest.mark.parametrize("kind", EXPORTS)
@pytest.mark.usefixtures("empty_history")
def test_each_form_of_dir_path_gives_the_same_file(
    client: Client, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: Export
):
    target = tmp_path / "target"
    target.mkdir()
    monkeypatch.chdir(tmp_path)
    forms: list[Any] = [str(target), str(target) + os.sep, target, Path("target"), "target"]

    results = [export(client, kind, form, file_name="out") for form in forms]

    assert results == [(target / "out.csv").resolve()] * len(forms)
    assert all(path.is_absolute() for path in results)
    assert files_under(target) == ["out.csv"]
    assert files_under(tmp_path) == ["target", "target/out.csv"]


# The name always ends in .csv, replacing the last suffix


@pytest.mark.parametrize("kind", EXPORTS)
@pytest.mark.parametrize(
    ("file_name", "expected"),
    [
        ("stocks", "stocks.csv"),
        ("stocks.csv", "stocks.csv"),
        ("stocks.txt", "stocks.csv"),
        (Path("stocks"), "stocks.csv"),
        ("report.2026", "report.csv"),
    ],
)
@pytest.mark.usefixtures("empty_history")
def test_the_name_gets_the_csv_suffix(
    client: Client, tmp_path: Path, kind: Export, file_name: Any, expected: str
):
    result = export(client, kind, tmp_path, file_name=file_name)

    assert result == (tmp_path / expected).resolve()
    assert files_under(tmp_path) == [expected]


@pytest.mark.parametrize("kind", EXPORTS)
@pytest.mark.usefixtures("empty_history")
def test_a_name_with_folders_lands_in_them_under_dir_path(
    client: Client, tmp_path: Path, kind: Export
):
    (tmp_path / "2026").mkdir()

    result = export(client, kind, tmp_path, file_name="2026/stocks")

    assert result == (tmp_path / "2026" / "stocks.csv").resolve()


# A name that would place the file outside dir_path raises, and nothing is written


@pytest.mark.parametrize("kind", EXPORTS)
@pytest.mark.parametrize(
    "file_name",
    # {root} is the test's tmp_path, which holds dir_path.
    # A bare ".." names no file, so it gets that message (test_export_safety.py).
    ["../out", "2026/../../out", "{root}/out"],
    ids=["parent", "climbs-back-out", "absolute"],
)
@pytest.mark.usefixtures("empty_history")
def test_a_name_leaving_dir_path_raises_before_any_request(
    client: Client, http: HttpMock, tmp_path: Path, kind: Export, file_name: str
):
    target = tmp_path / "target"
    (target / "2026").mkdir(parents=True)

    with pytest.raises(ValueError, match=r"^file_name must name a file inside the directory"):
        export(client, kind, target, file_name=file_name.format(root=tmp_path))

    assert http.calls == []
    assert files_under(tmp_path) == ["target", "target/2026"]


# No name, or "", is <kind>_orders_<Mon-DD-YYYY>.csv from the client's clock, in local time


# 2 a.m. UTC on 17 November 2026, still 16 November five hours behind UTC.
EARLY_UTC = datetime.datetime(2026, 11, 17, 2, tzinfo=datetime.UTC).timestamp()
UNSET_NAMES = [
    pytest.param({}, id="omitted"),
    pytest.param({"file_name": None}, id="None"),
    pytest.param({"file_name": ""}, id="empty"),
]


def utc_minus_five(seconds: float) -> time.struct_time:
    """Return the calendar time at ``seconds`` five hours behind UTC."""
    return time.gmtime(seconds - 5 * 3600)


@pytest.fixture
def five_hours_behind_utc(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the exports' local time UTC-5, so the local date differs from UTC's."""
    monkeypatch.setattr("greenrobin_stocks._order_export.files.localtime", utc_minus_five)


@pytest.mark.parametrize("kind", EXPORTS)
@pytest.mark.parametrize("options", UNSET_NAMES)
@pytest.mark.usefixtures("empty_history", "five_hours_behind_utc")
def test_without_a_name_the_dated_default_is_used(
    client: Client,
    harness_run: HarnessRun,
    tmp_path: Path,
    kind: Export,
    options: dict[str, Any],
):
    harness_run.client._state.set_clock(FakeClock(EARLY_UTC))
    name = f"{kind[0]}_orders_Nov-16-2026.csv"

    result = export(client, kind, tmp_path, **options)

    assert result == (tmp_path / name).resolve()
    assert files_under(tmp_path) == [name]


@pytest.mark.usefixtures("five_hours_behind_utc")
def test_the_default_name_reads_the_clock_not_the_system_date(
    client: Client, http: HttpMock, harness_run: HarnessRun, tmp_path: Path
):
    answer_listing(http)
    http.get(ORDERS_URL, json=page([]))
    harness_run.client._state.set_clock(FakeClock(EARLY_UTC - 400 * 86_400))

    result = client.export_completed_stock_orders(tmp_path)

    assert result.name == "stock_orders_Oct-12-2025.csv"


@pytest.mark.parametrize(
    ("month", "abbreviation"),
    list(
        enumerate(
            ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
            start=1,
        )
    ),
)
@pytest.mark.usefixtures("five_hours_behind_utc")
def test_the_default_name_abbreviates_each_month_in_english(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    harness_run: HarnessRun,
    tmp_path: Path,
    month: int,
    abbreviation: str,
):
    answer_listing(http)
    http.get(ORDERS_URL, json=page([]))
    noon = datetime.datetime(2026, month, 15, 12, tzinfo=datetime.UTC).timestamp()
    harness_run.client._state.set_clock(FakeClock(noon))

    result = client.export_completed_stock_orders(tmp_path)

    assert result.name == f"stock_orders_{abbreviation}-15-2026.csv"


# A file already at the target ends holding the new CSV only


@pytest.mark.parametrize("kind", EXPORTS)
@pytest.mark.usefixtures("empty_history")
def test_an_existing_file_is_replaced(client: Client, tmp_path: Path, kind: Export):
    (tmp_path / "out.csv").write_text("older,content,here\n" * 50)

    result = export(client, kind, tmp_path, file_name="out")

    # csv.writer's default dialect ends each row with \r\n.
    assert result.read_bytes() == (",".join(kind[3]) + "\r\n").encode()


@pytest.mark.parametrize("kind", EXPORTS)
@pytest.mark.usefixtures("empty_history")
def test_a_failed_write_raises(client: Client, tmp_path: Path, kind: Export):
    # A directory at the CSV's path makes the write raise an OSError naming it.
    (tmp_path / "out.csv").mkdir()

    with pytest.raises(OSError, match=r"out\.csv"):
        export(client, kind, tmp_path, file_name="out")

    assert files_under(tmp_path) == ["out.csv"]


# A missing folder raises before any request, and nothing is created


@pytest.mark.parametrize("kind", EXPORTS)
@pytest.mark.parametrize(
    ("dir_name", "file_name"),
    [("missing", "out"), ("target", "missing/out"), ("a-file", "out")],
    ids=["dir_path", "folder-in-file_name", "dir_path-is-a-file"],
)
@pytest.mark.usefixtures("empty_history")
def test_a_missing_folder_raises_before_any_request(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    tmp_path: Path,
    kind: Export,
    dir_name: str,
    file_name: str,
):
    (tmp_path / "target").mkdir()
    (tmp_path / "a-file").write_text("")

    with pytest.raises(FileNotFoundError) as raised:
        export(client, kind, tmp_path / dir_name, file_name=file_name)

    assert raised.value.filename == str((tmp_path / dir_name / file_name).parent)
    assert http.calls == []
    assert files_under(tmp_path) == ["a-file", "target"]


# Refused inputs raise before any request


@pytest.mark.parametrize("kind", EXPORTS)
@pytest.mark.parametrize(
    ("options", "error", "named"),
    [
        pytest.param({"dir_path": 5}, TypeError, "dir_path", id="dir_path"),
        pytest.param({"dir_path": b"out"}, TypeError, "dir_path", id="dir_path-bytes"),
        pytest.param({"dir_path": BytesPath()}, TypeError, "dir_path", id="dir_path-bytes-path"),
        pytest.param(
            {"dir_path": ""}, ValueError, "^dir_path must not be empty$", id="dir_path-empty"
        ),
        pytest.param({"file_name": 5}, TypeError, "file_name", id="file_name"),
        pytest.param(
            {"file_name": BytesPath()},
            TypeError,
            r"^file_name must be a str, an os\.PathLike of str or None, not BytesPath$",
            id="file_name-bytes-path",
        ),
        pytest.param(
            {"file_name": "."},
            ValueError,
            r"^file_name must end in a file name: ",
            id="file_name-no-stem",
        ),
        pytest.param(
            {"file_name": "reports/"},
            ValueError,
            r"^file_name must end in a file name, not a separator$",
            id="file_name-ending-in-a-separator",
        ),
        *(
            pytest.param(
                {"file_name": name},
                ValueError,
                r"^file_name must end in a file name, not just '\.csv'$",
                id=f"file_name-{label}",
            )
            for name, label in [
                (".csv", "suffix-only"),
                (".CSV", "suffix-only-upper-case"),
                ("2026/.csv", "folder-and-suffix-only"),
            ]
        ),
    ],
)
def test_a_refused_input_raises_before_any_request(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    tmp_path: Path,
    kind: Export,
    options: dict[str, Any],
    error: type[Exception],
    named: str,
):
    given = {"dir_path": tmp_path, **options}

    with pytest.raises(error, match=named):
        export(client, kind, **given)

    assert http.calls == []
    assert files_under(tmp_path) == []


@pytest.mark.parametrize("kind", EXPORTS[:2])
def test_an_account_number_of_the_wrong_type_raises_before_any_request(
    client: Client, http: HttpMock, tmp_path: Path, kind: Export
):
    with pytest.raises(
        TypeError,
        match=(
            r"^account_number must be a string of ASCII letters and digits, or a sequence of "
            r"them, not int$"
        ),
    ):
        export(client, kind, tmp_path, account_number=5)

    assert http.calls == []
    assert files_under(tmp_path) == []


@pytest.mark.parametrize("kind", EXPORTS[:2])
def test_an_empty_account_number_raises_before_any_request(
    client: Client, http: HttpMock, tmp_path: Path, kind: Export
):
    with pytest.raises(
        ValueError,
        match=r"^account_number must be one or more ASCII letters and digits; the value isn't shown$",
    ):
        export(client, kind, tmp_path, account_number="")

    assert http.calls == []
    assert files_under(tmp_path) == []


@pytest.mark.parametrize("kind", EXPORTS[:2])
def test_an_account_number_that_isnt_letters_and_digits_raises_before_any_request(
    client: Client, http: HttpMock, tmp_path: Path, kind: Export
):
    with pytest.raises(ValueError, match=r"^account_number must .*ASCII letters and digits"):
        export(client, kind, tmp_path, account_number="12/34")

    assert http.calls == []
    assert files_under(tmp_path) == []


@pytest.mark.parametrize("kind", EXPORTS[:2])
@pytest.mark.parametrize(
    ("account_number", "error", "message"),
    [
        pytest.param(
            {"987650001"},
            TypeError,
            r"^account_number must be a string of ASCII letters and digits, or a sequence of "
            r"them, not set$",
            id="set",
        ),
        pytest.param(
            iter(["987650001"]),
            TypeError,
            r"^account_number must be a string of ASCII letters and digits, or a sequence of "
            r"them, not list_iterator$",
            id="generator",
        ),
        pytest.param(
            [],
            ValueError,
            r"^account_number must name at least one account when it is a sequence$",
            id="empty-list",
        ),
        pytest.param(
            ["987650001", "12/34"],
            ValueError,
            r"^account_number\[1\] must be one or more ASCII letters and digits; the value isn't shown$",
            id="malformed-entry",
        ),
    ],
)
def test_a_refused_form_of_account_number_raises_before_any_request(  # noqa: PLR0913, PLR0917 -- pytest fixtures and cases
    client: Client,
    http: HttpMock,
    tmp_path: Path,
    kind: Export,
    account_number: object,
    error: type[Exception],
    message: str,
):
    with pytest.raises(error, match=message):
        export(client, kind, tmp_path / "missing", account_number=account_number)

    assert http.calls == []
    assert files_under(tmp_path) == []


@pytest.mark.parametrize("kind", EXPORTS[:2])
@pytest.mark.parametrize("account_number", ["", "12/34"], ids=["empty", "not-letters-and-digits"])
def test_a_bad_account_number_raises_before_the_folder_is_checked(
    client: Client, http: HttpMock, tmp_path: Path, kind: Export, account_number: str
):
    with pytest.raises(ValueError, match=r"^account_number must "):
        export(client, kind, tmp_path / "missing", account_number=account_number)

    assert http.calls == []
    assert files_under(tmp_path) == []
