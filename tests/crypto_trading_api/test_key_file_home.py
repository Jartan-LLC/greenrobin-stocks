"""A leading ``~`` or ``~user`` in the key methods' ``path``, on both clients.

The home directory here is a temporary one, never the real one; the working directory is
another, empty one, so a ``~`` taken literally would show there.
"""

import json
from pathlib import Path

import pytest

from greenrobin_stocks import Client
from tests.crypto_trading_api.support import (
    FAKE_API_KEY,
    FAKE_PRIVATE_KEY,
    OTHER_API_KEY,
    OTHER_PRIVATE_KEY,
    held,
)
from tests.harness import HarnessRun
from tests.sessions.support import SYNTHETIC_USER, no_home_lookup, user_home_at
from tests.support import posix_only

pytestmark = pytest.mark.unit

USER_LOOKUP = "~user is looked up in the user database"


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


def key_file(api_key: str, private_key: str) -> dict[str, object]:
    return {
        "format": "greenrobin_stocks.crypto_api_keys",
        "version": 1,
        "api_key": api_key,
        "private_key": private_key,
    }


def write_key_file(path: Path, api_key: str, private_key: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(key_file(api_key, private_key)), encoding="utf-8")


def files_under(directory: Path) -> list[Path]:
    return sorted(p for p in directory.rglob("*") if p.is_file())


def unexpandable(monkeypatch: pytest.MonkeyPatch, unknown: str) -> str:
    """Make ``unknown`` (``"user"`` or ``"home"``) unexpandable; return a path starting with it."""
    if unknown == "user":
        user_home_at(monkeypatch, None)
        return f"~{SYNTHETIC_USER}/k.json"
    no_home_lookup(monkeypatch)
    return "~/k.json"


UNKNOWN = [pytest.param("user", marks=posix_only(USER_LOOKUP)), pytest.param("home")]


# Expanded: save and load use the home directory


def test_save_to_a_tilde_path_writes_under_the_home_directory(
    logged_out_client: Client, home: Path, work: Path
):
    logged_out_client.set_crypto_api_keys(FAKE_API_KEY, FAKE_PRIVATE_KEY)

    logged_out_client.save_crypto_api_keys(path="~/k.json")

    assert json.loads((home / "k.json").read_text(encoding="utf-8")) == key_file(
        FAKE_API_KEY, FAKE_PRIVATE_KEY
    )
    assert list(work.iterdir()) == []


def test_load_from_a_tilde_path_reads_under_the_home_directory(
    logged_out_client: Client, harness_run: HarnessRun, home: Path, work: Path
):
    write_key_file(home / "k.json", OTHER_API_KEY, OTHER_PRIVATE_KEY)

    logged_out_client.load_crypto_api_keys(path="~/k.json")

    keys = held(harness_run.client)
    assert keys is not None
    assert (keys.api_key, keys.private_key) == (OTHER_API_KEY, OTHER_PRIVATE_KEY)


@posix_only(USER_LOOKUP)
def test_save_and_load_a_tilde_user_path_use_that_users_home_directory(
    logged_out_client: Client,
    harness_run: HarnessRun,
    tmp_path: Path,
    work: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    user_home = tmp_path / "users" / SYNTHETIC_USER
    user_home_at(monkeypatch, user_home)
    logged_out_client.set_crypto_api_keys(FAKE_API_KEY, FAKE_PRIVATE_KEY)
    logged_out_client.save_crypto_api_keys(path=f"~{SYNTHETIC_USER}/k.json")
    write_key_file(user_home / "other.json", OTHER_API_KEY, OTHER_PRIVATE_KEY)

    logged_out_client.load_crypto_api_keys(path=f"~{SYNTHETIC_USER}/other.json")

    assert json.loads((user_home / "k.json").read_text(encoding="utf-8")) == key_file(
        FAKE_API_KEY, FAKE_PRIVATE_KEY
    )
    keys = held(harness_run.client)
    assert keys is not None
    assert (keys.api_key, keys.private_key) == (OTHER_API_KEY, OTHER_PRIVATE_KEY)
    assert list(work.iterdir()) == []


# Unexpandable: RuntimeError before anything is read or written


@pytest.mark.parametrize("unknown", UNKNOWN)
def test_save_to_a_tilde_that_cant_be_expanded_raises_and_writes_nothing(
    logged_out_client: Client,
    tmp_path: Path,
    work: Path,
    monkeypatch: pytest.MonkeyPatch,
    unknown: str,
):
    given = unexpandable(monkeypatch, unknown)
    logged_out_client.set_crypto_api_keys(FAKE_API_KEY, FAKE_PRIVATE_KEY)

    with pytest.raises(RuntimeError, match="home directory"):
        logged_out_client.save_crypto_api_keys(path=given)

    assert files_under(tmp_path) == []


@pytest.mark.parametrize("unknown", UNKNOWN)
def test_load_from_a_tilde_that_cant_be_expanded_raises_and_keeps_the_keys(
    logged_out_client: Client,
    harness_run: HarnessRun,
    work: Path,
    monkeypatch: pytest.MonkeyPatch,
    unknown: str,
):
    given = unexpandable(monkeypatch, unknown)
    # Where the path taken literally names a key file, reading it would replace the keys.
    write_key_file(work / given, OTHER_API_KEY, OTHER_PRIVATE_KEY)
    logged_out_client.set_crypto_api_keys(FAKE_API_KEY, FAKE_PRIVATE_KEY)
    previous = held(harness_run.client)

    with pytest.raises(RuntimeError, match="home directory"):
        logged_out_client.load_crypto_api_keys(path=given)

    assert held(harness_run.client) is previous
