"""The key file on both clients."""

import fnmatch
import json
import logging
import os
import re
import tempfile
from pathlib import Path

import pytest

from greenrobin_stocks import AsyncClient, Client, CryptoApiKeysMissingError
from greenrobin_stocks._core import files, write_private
from greenrobin_stocks._crypto_trading_api import keyfile
from tests.crypto_trading_api.support import (
    FAKE_API_KEY,
    FAKE_PRIVATE_KEY,
    OTHER_API_KEY,
    OTHER_PRIVATE_KEY,
    PLANTED_PRIVATE_KEY,
    clients_in,
    finish,
    held,
    mode,
    posix_modes,
    umask,
)
from tests.harness import HarnessRun
from tests.sessions.support import (
    privacy_warnings,
    run_as_another_user,
    run_as_root_owning,
)

pytestmark = pytest.mark.unit

GITIGNORE = Path(__file__).parents[2] / ".gitignore"
DEFAULT_NAME = "robinhood.crypto-api-keys.json"
MISSING = (
    "This client holds no Crypto Trading API keys: call set_crypto_api_keys or "
    "load_crypto_api_keys first"
)
PATH_TYPE = "path must be a str, an os.PathLike giving a str, or None, not "


def saved(path: Path) -> dict[str, object]:
    return json.loads(path.read_text(encoding="utf-8"))


def file_of(api_key: str, private_key: str) -> dict[str, object]:
    return {
        "format": "greenrobin_stocks.crypto_api_keys",
        "version": 1,
        "api_key": api_key,
        "private_key": private_key,
    }


def write_file(path: Path, content: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(content), encoding="utf-8")


class _Fspath:
    def __init__(self, value: str | bytes) -> None:
        self.value = value

    def __fspath__(self) -> str | bytes:
        return self.value


# Saving: where, what, and without keys


def test_save_writes_both_keys_in_the_session_directory(logged_out_client: Client, key_dir: Path):
    logged_out_client.set_crypto_api_keys(FAKE_API_KEY, FAKE_PRIVATE_KEY)

    assert logged_out_client.save_crypto_api_keys() is None

    assert [p.name for p in key_dir.iterdir()] == [DEFAULT_NAME]
    assert saved(key_dir / DEFAULT_NAME) == file_of(FAKE_API_KEY, FAKE_PRIVATE_KEY)


@pytest.mark.parametrize("harness_clients", [(Client, AsyncClient)], ids=["defaults"])
def test_save_defaults_to_tokens_in_the_home_directory(logged_out_client: Client):
    logged_out_client.set_crypto_api_keys(FAKE_API_KEY, FAKE_PRIVATE_KEY)

    logged_out_client.save_crypto_api_keys()

    target = Path(os.environ["HOME"]) / ".tokens" / DEFAULT_NAME
    assert saved(target) == file_of(FAKE_API_KEY, FAKE_PRIVATE_KEY)


@pytest.mark.parametrize(
    "harness_clients", [clients_in(session_name="second")], ids=["session_name"]
)
def test_the_default_name_carries_the_session_name(logged_out_client: Client):
    logged_out_client.set_crypto_api_keys(FAKE_API_KEY, FAKE_PRIVATE_KEY)

    logged_out_client.save_crypto_api_keys()

    target = Path(os.environ["HOME"]) / ".tokens" / "robinhoodsecond.crypto-api-keys.json"
    assert saved(target) == file_of(FAKE_API_KEY, FAKE_PRIVATE_KEY)


def test_the_default_name_is_one_git_ignores(logged_out_client: Client, harness_run: HarnessRun):
    patterns = [line.strip() for line in GITIGNORE.read_text(encoding="utf-8").splitlines()]
    name = keyfile.key_file_path(harness_run.client._state, None).name

    assert "*.crypto-api-keys.json" in patterns
    assert fnmatch.fnmatch(name, "*.crypto-api-keys.json")


@pytest.mark.parametrize("file_name", [DEFAULT_NAME, "robinhood.session.json"])
def test_the_temporary_file_a_save_writes_first_is_one_git_ignores(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, file_name: str
):
    made: list[str] = []
    mkstemp = tempfile.mkstemp

    def recording_mkstemp(
        *,
        dir: Path,  # noqa: A002 -- write_private passes dir=
        prefix: str,
        suffix: str,
    ) -> tuple[int, str]:
        fd, name = mkstemp(dir=dir, prefix=prefix, suffix=suffix)
        made.append(Path(name).name)
        return fd, name

    monkeypatch.setattr(tempfile, "mkstemp", recording_mkstemp)
    write_private(tmp_path / file_name, b"synthetic")
    lines = GITIGNORE.read_text(encoding="utf-8").splitlines()
    patterns = [line for line in lines if line and not line.startswith(("#", "!"))]

    (temporary,) = made
    assert any(fnmatch.fnmatchcase(temporary, pattern) for pattern in patterns), temporary


@pytest.mark.parametrize("kind", ["str", "PathLike"])
def test_save_writes_the_path_given_instead(
    logged_out_client: Client, tmp_path: Path, key_dir: Path, kind: str
):
    target = tmp_path / "elsewhere" / "keys.json"
    logged_out_client.set_crypto_api_keys(FAKE_API_KEY, FAKE_PRIVATE_KEY)

    logged_out_client.save_crypto_api_keys(path=str(target) if kind == "str" else target)

    assert saved(target) == file_of(FAKE_API_KEY, FAKE_PRIVATE_KEY)
    assert not key_dir.exists()


def test_a_relative_path_is_taken_from_the_working_directory(
    logged_out_client: Client, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.chdir(tmp_path)
    logged_out_client.set_crypto_api_keys(FAKE_API_KEY, FAKE_PRIVATE_KEY)

    logged_out_client.save_crypto_api_keys(path="~/keys.json")

    assert saved(tmp_path / "~" / "keys.json") == file_of(FAKE_API_KEY, FAKE_PRIVATE_KEY)


@pytest.mark.parametrize(
    ("value", "type_name"),
    [(7, "int"), (b"keys.json", "bytes"), (_Fspath(b"keys.json"), "bytes")],
    ids=["int", "bytes", "PathLike-bytes"],
)
@pytest.mark.parametrize("method", ["save", "load"])
def test_a_path_of_another_type_raises_type_error_naming_it(
    client: Client, key_dir: Path, value: object, type_name: str, method: str
):
    client.set_crypto_api_keys(FAKE_API_KEY, FAKE_PRIVATE_KEY)
    call = client.save_crypto_api_keys if method == "save" else client.load_crypto_api_keys

    with pytest.raises(TypeError) as excinfo:
        call(path=value)  # pyright: ignore[reportArgumentType]

    assert str(excinfo.value) == PATH_TYPE + type_name
    assert not key_dir.exists()


def test_a_pathlike_giving_a_str_is_used(logged_out_client: Client, tmp_path: Path):
    target = tmp_path / "keys.json"
    logged_out_client.set_crypto_api_keys(FAKE_API_KEY, FAKE_PRIVATE_KEY)

    logged_out_client.save_crypto_api_keys(path=_Fspath(str(target)))  # pyright: ignore[reportArgumentType]

    assert saved(target) == file_of(FAKE_API_KEY, FAKE_PRIVATE_KEY)


def test_save_without_keys_raises_the_missing_error_and_writes_nothing(
    logged_out_client: Client, key_dir: Path
):
    with pytest.raises(CryptoApiKeysMissingError) as excinfo:
        logged_out_client.save_crypto_api_keys()

    assert str(excinfo.value) == MISSING
    assert excinfo.value.args == (MISSING,)
    assert not key_dir.exists()


# The file's modes and whole replacement: the session file's cases


@posix_modes
@pytest.mark.parametrize("mask", [0o022, 0o000, 0o277], ids=["022", "000", "0277"])
@pytest.mark.parametrize("before", [None, 0o644, 0o666], ids=["new", "0644", "0666"])
def test_the_key_file_is_0600_whatever_its_mode_before_and_the_umask(
    logged_out_client: Client, key_dir: Path, mask: int, before: int | None
):
    target = key_dir / DEFAULT_NAME
    if before is not None:
        write_file(target, file_of(OTHER_API_KEY, OTHER_PRIVATE_KEY))
        target.chmod(before)
    logged_out_client.set_crypto_api_keys(FAKE_API_KEY, FAKE_PRIVATE_KEY)

    with umask(mask):
        logged_out_client.save_crypto_api_keys()

    assert mode(target) == 0o600
    assert saved(target) == file_of(FAKE_API_KEY, FAKE_PRIVATE_KEY)


@posix_modes
@pytest.mark.parametrize("mask", [0o022, 0o277], ids=["022", "0277"])
def test_created_directories_are_0700_and_the_existing_one_is_kept(
    logged_out_client: Client, tmp_path: Path, mask: int
):
    tmp_path.chmod(0o751)
    target = tmp_path / "one" / "two" / "keys.json"
    logged_out_client.set_crypto_api_keys(FAKE_API_KEY, FAKE_PRIVATE_KEY)

    with umask(mask):
        logged_out_client.save_crypto_api_keys(path=target)

    assert mode(tmp_path / "one") == 0o700
    assert mode(tmp_path / "one" / "two") == 0o700
    assert mode(tmp_path) == 0o751
    assert mode(target) == 0o600


@posix_modes
def test_an_existing_0755_directory_keeps_its_mode(logged_out_client: Client, key_dir: Path):
    key_dir.mkdir()
    key_dir.chmod(0o755)
    logged_out_client.set_crypto_api_keys(FAKE_API_KEY, FAKE_PRIVATE_KEY)

    logged_out_client.save_crypto_api_keys()

    assert mode(key_dir) == 0o755


def test_a_failed_write_leaves_the_old_file_whole_and_no_other(
    logged_out_client: Client, key_dir: Path, monkeypatch: pytest.MonkeyPatch
):
    target = key_dir / DEFAULT_NAME
    write_file(target, file_of(OTHER_API_KEY, OTHER_PRIVATE_KEY))
    logged_out_client.set_crypto_api_keys(FAKE_API_KEY, FAKE_PRIVATE_KEY)

    def refuse(*_: object, **__: object) -> None:
        raise OSError("synthetic replace failure")

    monkeypatch.setattr(os, "replace", refuse)

    with pytest.raises(OSError, match="synthetic replace failure"):
        logged_out_client.save_crypto_api_keys()
    assert [p.name for p in key_dir.iterdir()] == [DEFAULT_NAME]
    assert saved(target) == file_of(OTHER_API_KEY, OTHER_PRIVATE_KEY)


# Loading


@pytest.mark.parametrize("before", ["none", "held"])
def test_a_file_saved_by_either_kind_loads_on_the_other(
    logged_out_client: Client, harness_run: HarnessRun, key_dir: Path, before: str
):
    sync_cls, async_cls = clients_in(session_path=str(key_dir))
    other = async_cls() if harness_run.kind == "Client" else sync_cls()
    try:
        finish(other.set_crypto_api_keys(OTHER_API_KEY, OTHER_PRIVATE_KEY))
        finish(other.save_crypto_api_keys())
        if before == "held":
            logged_out_client.set_crypto_api_keys(FAKE_API_KEY, FAKE_PRIVATE_KEY)

        assert logged_out_client.load_crypto_api_keys() is None

        keys = held(harness_run.client)
        assert keys is not None
        assert (keys.api_key, keys.private_key) == (OTHER_API_KEY, OTHER_PRIVATE_KEY)
    finally:
        finish(other.close())


def test_load_reads_the_path_given(
    logged_out_client: Client, harness_run: HarnessRun, tmp_path: Path
):
    target = tmp_path / "keys.json"
    write_file(target, file_of(OTHER_API_KEY, OTHER_PRIVATE_KEY))

    logged_out_client.load_crypto_api_keys(path=str(target))

    keys = held(harness_run.client)
    assert keys is not None
    assert (keys.api_key, keys.private_key) == (OTHER_API_KEY, OTHER_PRIVATE_KEY)


@pytest.mark.parametrize("before", ["none", "held"])
def test_a_missing_file_raises_file_not_found_naming_it_and_keeps_the_keys(
    logged_out_client: Client, harness_run: HarnessRun, key_dir: Path, before: str
):
    if before == "held":
        logged_out_client.set_crypto_api_keys(FAKE_API_KEY, FAKE_PRIVATE_KEY)
    previous = held(harness_run.client)

    with pytest.raises(FileNotFoundError) as excinfo:
        logged_out_client.load_crypto_api_keys()

    assert excinfo.value.filename == str(key_dir / DEFAULT_NAME)
    assert held(harness_run.client) is previous


NOT_OURS: dict[str, bytes] = {
    "not-json": b"this is not json",
    "not-utf-8": b"\xff\xfe{}",
    "utf-8-bom": b"\xef\xbb\xbf" + json.dumps(file_of(FAKE_API_KEY, FAKE_PRIVATE_KEY)).encode(),
    "empty": b"",
    "a-list": b"[]",
    "nested-too-deep": b"[" * 100_000 + b"]" * 100_000,
    "no-marker": json.dumps(
        {"version": 1, "api_key": FAKE_API_KEY, "private_key": FAKE_PRIVATE_KEY}
    ).encode(),
    "other-marker": json.dumps(
        {**file_of(FAKE_API_KEY, FAKE_PRIVATE_KEY), "format": "robin_stocks"}
    ).encode(),
    "no-version": json.dumps(
        {"format": "greenrobin_stocks.crypto_api_keys", "api_key": FAKE_API_KEY}
    ).encode(),
    "version-2": json.dumps({**file_of(FAKE_API_KEY, FAKE_PRIVATE_KEY), "version": 2}).encode(),
    "version-str": json.dumps({**file_of(FAKE_API_KEY, FAKE_PRIVATE_KEY), "version": "1"}).encode(),
    "version-true": json.dumps(
        {**file_of(FAKE_API_KEY, FAKE_PRIVATE_KEY), "version": True}
    ).encode(),
    "version-float": json.dumps(
        {**file_of(FAKE_API_KEY, FAKE_PRIVATE_KEY), "version": 1.0}
    ).encode(),
    "no-api-key": json.dumps(
        {"format": "greenrobin_stocks.crypto_api_keys", "version": 1, "private_key": "x"}
    ).encode(),
    "api-key-not-str": json.dumps(
        {**file_of(FAKE_API_KEY, FAKE_PRIVATE_KEY), "api_key": 7}
    ).encode(),
    "no-private-key": json.dumps(
        {"format": "greenrobin_stocks.crypto_api_keys", "version": 1, "api_key": FAKE_API_KEY}
    ).encode(),
    "private-key-not-str": json.dumps(
        {**file_of(FAKE_API_KEY, FAKE_PRIVATE_KEY), "private_key": [PLANTED_PRIVATE_KEY]}
    ).encode(),
}

UNUSABLE: dict[str, tuple[dict[str, object], str, str]] = {
    "api-key": (
        file_of(FAKE_API_KEY + " ", FAKE_PRIVATE_KEY),
        "api_key",
        "it must be the key Robinhood shows, non-empty visible ASCII characters",
    ),
    "empty-api-key": (
        file_of("", FAKE_PRIVATE_KEY),
        "api_key",
        "it must be the key Robinhood shows, non-empty visible ASCII characters",
    ),
    "private-key": (
        file_of(FAKE_API_KEY, PLANTED_PRIVATE_KEY),
        "private_key",
        "it must be the standard base64 text of a 32-byte Ed25519 private key",
    ),
}


@pytest.mark.parametrize("data", NOT_OURS.values(), ids=NOT_OURS.keys())
@pytest.mark.parametrize("before", ["none", "held"])
def test_a_file_this_library_didnt_write_raises_value_error_and_keeps_the_keys(
    logged_out_client: Client, harness_run: HarnessRun, key_dir: Path, data: bytes, before: str
):
    target = key_dir / DEFAULT_NAME
    key_dir.mkdir()
    target.write_bytes(data)
    if before == "held":
        logged_out_client.set_crypto_api_keys(OTHER_API_KEY, OTHER_PRIVATE_KEY)
    previous = held(harness_run.client)

    message = f"{target} is not a Crypto Trading API key file this library wrote"
    with pytest.raises(ValueError, match=f"^{re.escape(message)}$") as excinfo:
        logged_out_client.load_crypto_api_keys()

    assert excinfo.value.args == (message,)
    assert excinfo.value.__cause__ is None
    assert excinfo.value.__context__ is None
    assert held(harness_run.client) is previous


@pytest.mark.parametrize("case", UNUSABLE.values(), ids=UNUSABLE.keys())
@pytest.mark.parametrize("before", ["none", "held"])
def test_a_file_with_an_unusable_key_raises_value_error_naming_file_and_field(
    logged_out_client: Client,
    harness_run: HarnessRun,
    key_dir: Path,
    case: tuple[dict[str, object], str, str],
    before: str,
):
    content, field, reason = case
    target = key_dir / DEFAULT_NAME
    write_file(target, content)
    if before == "held":
        logged_out_client.set_crypto_api_keys(OTHER_API_KEY, OTHER_PRIVATE_KEY)
    previous = held(harness_run.client)

    with pytest.raises(ValueError, match=f"^{re.escape(str(target))} holds an unusable") as excinfo:
        logged_out_client.load_crypto_api_keys()

    assert excinfo.value.args == (f"{target} holds an unusable {field}: {reason}",)
    assert excinfo.value.__cause__ is None
    assert excinfo.value.__context__ is None
    assert held(harness_run.client) is previous


def test_the_key_file_name_is_the_session_files_with_its_suffix_replaced(
    logged_out_client: Client, harness_run: HarnessRun, key_dir: Path
):
    assert keyfile.key_file_path(harness_run.client._state, None) == key_dir / DEFAULT_NAME


# Loading a key file that isn't private warns once and still loads (A-8)


@posix_modes
@pytest.mark.parametrize(
    ("file_mode", "foreign", "applies"),
    [
        pytest.param(0o644, False, ["readable by group or others"], id="0644"),
        pytest.param(0o640, False, ["readable by group or others"], id="0640"),
        pytest.param(0o600, True, ["not owned by the effective user"], id="0600-other-owner"),
    ],
)
def test_a_key_file_that_isnt_private_warns_once_and_loads(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    logged_out_client: Client,
    harness_run: HarnessRun,
    key_dir: Path,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
    file_mode: int,
    foreign: bool,
    applies: list[str],
):
    caplog.set_level(logging.WARNING)
    target = key_dir / DEFAULT_NAME
    write_file(target, file_of(OTHER_API_KEY, OTHER_PRIVATE_KEY))
    target.chmod(file_mode)
    if foreign:
        run_as_another_user(monkeypatch)

    logged_out_client.load_crypto_api_keys()

    keys = held(harness_run.client)
    assert keys is not None
    assert (keys.api_key, keys.private_key) == (OTHER_API_KEY, OTHER_PRIVATE_KEY)
    [warning] = privacy_warnings(caplog)
    assert str(target) in warning
    assert "chmod 600" in warning
    assert all(case in warning for case in applies)
    assert OTHER_PRIVATE_KEY not in caplog.text


@posix_modes
@pytest.mark.parametrize("owner", ["user", "root"])
def test_a_private_key_file_of_the_user_logs_no_warning(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    logged_out_client: Client,
    harness_run: HarnessRun,
    key_dir: Path,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
    owner: str,
):
    caplog.set_level(logging.WARNING)
    target = key_dir / DEFAULT_NAME
    write_file(target, file_of(OTHER_API_KEY, OTHER_PRIVATE_KEY))
    target.chmod(0o600)
    if owner == "root":
        run_as_root_owning(monkeypatch, target)

    logged_out_client.load_crypto_api_keys()

    assert held(harness_run.client) is not None
    assert privacy_warnings(caplog) == []


def test_without_posix_modes_a_loose_key_file_logs_no_warning(
    logged_out_client: Client,
    harness_run: HarnessRun,
    key_dir: Path,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
):
    caplog.set_level(logging.WARNING)
    monkeypatch.setattr(files, "_HAS_POSIX_MODES", False)
    target = key_dir / DEFAULT_NAME
    write_file(target, file_of(OTHER_API_KEY, OTHER_PRIVATE_KEY))
    target.chmod(0o644)
    run_as_another_user(monkeypatch)

    logged_out_client.load_crypto_api_keys()

    assert held(harness_run.client) is not None
    assert privacy_warnings(caplog) == []
