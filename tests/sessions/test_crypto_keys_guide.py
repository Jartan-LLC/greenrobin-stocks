"""The authentication guide's key-creation snippet, run as a reader runs it, offline.

The snippet makes a key pair, prints the public key, asks for the API key, saves both and
makes a first read. Here its ``input`` is answered with a key wrapped in spaces, its client
reads through a mocked transport, and the home directory is a temporary one, so the key file
lands there. The sdist ships no ``docs/``, so the module is skipped there.
"""

import base64
import json
import re
import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx2
import nacl.signing
import pytest

import greenrobin_stocks
from greenrobin_stocks._crypto_trading_api.reads import ACCOUNT_PATH
from greenrobin_stocks._crypto_trading_api.routes import OFFICIAL_HOST
from tests.sessions.guide_support import SKIP_WITHOUT_PAGE, page_text, python_blocks

pytestmark = [pytest.mark.unit, SKIP_WITHOUT_PAGE]

API_KEY = "rh-api-guide-0000-0000-0000-000000000001"
PLANTED_ACCOUNT_NUMBER = "planted-api-account-q8z"
KEY_FILE = Path(".tokens") / "robinhood.crypto-api-keys.json"


def snippet() -> str:
    """The python block of "Creating the keys" that makes the key pair."""
    text = page_text()
    start = text.index("\n### Creating the keys\n")
    end = text.index("\n### ", start + 1)
    (block,) = [block for block in python_blocks(text[start:end]) if "SigningKey.generate" in block]
    return block


def answer_account(request: httpx2.Request) -> httpx2.Response:
    assert str(request.url) == OFFICIAL_HOST + ACCOUNT_PATH
    assert request.headers["x-api-key"] == API_KEY
    return httpx2.Response(
        200,
        json={
            "account_number": PLANTED_ACCOUNT_NUMBER,
            "status": "active",
            "buying_power": "12.34",
            "buying_power_currency": "USD",
        },
    )


@dataclass
class RefusingFirst:
    """Refuses the first read with a 401, as with the machine's clock off, then answers."""

    reads: list[httpx2.Request] = field(default_factory=list[httpx2.Request])
    """The account reads answered so far."""

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.reads.append(request)
        if len(self.reads) == 1:
            return httpx2.Response(401, json={"type": "client_error", "errors": []})
        return answer_account(request)


@pytest.fixture
def built() -> Iterator[list[httpx2.Client]]:
    """The HTTP clients the guide's clients are given, each closed at the end of the test.

    A client handed an HTTP client leaves it open, so the test closes each it built.
    """
    clients: list[httpx2.Client] = []
    yield clients
    for http in clients:
        http.close()


def run_snippet(
    home: Path,
    monkeypatch: pytest.MonkeyPatch,
    built: list[httpx2.Client],
    answer: Callable[[httpx2.Request], httpx2.Response] = answer_account,
) -> None:
    """Run the snippet in ``home``, a temporary home directory, its input answered and reads mocked.

    The snippet writes the default key file under the home directory, so it never runs
    without pointing that at ``home``: the owner's own key file stays untouched. Each client
    made afterwards in the test reads through ``answer`` too.
    """
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    real_client = greenrobin_stocks.Client

    def mocked_client(**kwargs: Any) -> greenrobin_stocks.Client:
        http = httpx2.Client(transport=httpx2.MockTransport(answer))
        built.append(http)
        return real_client(http_client=http, **kwargs)

    monkeypatch.setattr(greenrobin_stocks, "Client", mocked_client)
    monkeypatch.setattr("builtins.input", lambda prompt="": f"  {API_KEY}  ")
    exec(compile(snippet(), "authentication.md", "exec"), {"__name__": "__guide__"})  # noqa: S102 -- the page's own snippet


def test_the_snippet_writes_its_key_file_under_the_home_it_is_given_whatever_home_was(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, built: list[httpx2.Client]
) -> None:
    # GIVEN HOME naming another directory, as the owner's own home would
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.setenv("HOME", str(elsewhere))
    monkeypatch.setenv("USERPROFILE", str(elsewhere))
    home = tmp_path / "home"
    home.mkdir()

    run_snippet(home, monkeypatch, built)

    assert (home / KEY_FILE).is_file()
    assert not (elsewhere / KEY_FILE).exists()


def test_the_snippet_saves_both_keys_and_prints_neither_the_private_key_nor_the_account(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    built: list[httpx2.Client],
) -> None:
    run_snippet(tmp_path, monkeypatch, built)

    printed = capsys.readouterr().out
    saved = json.loads((tmp_path / KEY_FILE).read_text(encoding="utf-8"))
    assert saved["api_key"] == API_KEY
    assert saved["private_key"] not in printed
    assert saved["private_key"].rstrip("=") not in printed
    assert PLANTED_ACCOUNT_NUMBER not in printed
    assert printed.splitlines()[-1] == "Keys accepted."
    # The one key printed is the public key of the saved private key
    (public,) = re.findall(r"^Public key: (\S+)$", printed, re.MULTILINE)
    seed = base64.b64decode(saved["private_key"])
    assert base64.b64decode(public) == bytes(nacl.signing.SigningKey(seed).verify_key)


def test_the_saved_keys_load_back_and_the_file_is_private(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, built: list[httpx2.Client]
) -> None:
    run_snippet(tmp_path, monkeypatch, built)

    client = greenrobin_stocks.Client()
    try:
        client.load_crypto_api_keys()
    finally:
        client.close()
    if sys.platform != "win32":
        assert (tmp_path / KEY_FILE).stat().st_mode & 0o777 == 0o600


def test_the_read_made_again_from_the_saved_keys_reads_the_account(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, built: list[httpx2.Client]
) -> None:
    # GIVEN the keys the snippet saved
    run_snippet(tmp_path, monkeypatch, built)

    # WHEN a new client loads them and reads the account, as the refusal recovery says
    client = greenrobin_stocks.Client()
    try:
        client.load_crypto_api_keys()
        account = client.get_crypto_api_account()
    finally:
        client.close()

    # THEN the read, signed with the saved API key, gives the account
    assert account.account_number == PLANTED_ACCOUNT_NUMBER


def test_a_refused_first_read_leaves_the_keys_saved_for_the_read_made_again(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    built: list[httpx2.Client],
) -> None:
    # GIVEN the snippet's first read refused, as with the machine's clock off
    refusing_first = RefusingFirst()
    with pytest.raises(greenrobin_stocks.CryptoApiKeysRefusedError):
        run_snippet(tmp_path, monkeypatch, built, refusing_first)

    # THEN the keys were saved before the read, so the private key isn't lost
    printed = capsys.readouterr().out.splitlines()
    assert "Keys saved." in printed
    assert "Keys accepted." not in printed
    saved = json.loads((tmp_path / KEY_FILE).read_text(encoding="utf-8"))
    assert saved["api_key"] == API_KEY
    assert saved["private_key"]

    # WHEN the read is made once more from the saved keys, on a new client, as the refusal
    # recovery says once the clock is right
    client = greenrobin_stocks.Client()
    try:
        client.load_crypto_api_keys()
        account = client.get_crypto_api_account()
    finally:
        client.close()

    assert account.account_number == PLANTED_ACCOUNT_NUMBER
    assert len(refusing_first.reads) == 2
