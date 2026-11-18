"""The changelog's ``[Unreleased]`` names #86, the key methods and each exception they raise.

The check reads only the items naming #86, so other writers' lines never affect it.
"""

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

CHANGELOG = Path(__file__).parents[2] / "CHANGELOG.md"


def _items_naming_86() -> list[str]:
    text = CHANGELOG.read_text(encoding="utf-8")
    section = text.split("## [Unreleased]", 1)[1].split("\n## [", 1)[0]
    # Each top-level list item, its wrapped lines joined.
    items = [
        " ".join(item.split()) for item in re.split(r"\n(?=- )", section) if item.startswith("- ")
    ]
    return [item for item in items if "(#86)" in item]


def _item_naming(name: str) -> str:
    (item,) = [item for item in _items_naming_86() if f"`{name}`" in item]
    return item


def test_one_line_gives_saves_and_loads_keys_on_both_clients():
    item = _item_naming("set_crypto_api_keys")

    assert "both clients" in item
    assert "`save_crypto_api_keys`" in item
    assert "`load_crypto_api_keys`" in item
    assert "private key file (0600) beside the session file" in item
    assert "`CryptoApiKeysMissingError` when none are held" in item


def test_one_line_says_requests_are_signed_and_need_no_app_login():
    item = _item_naming("CryptoApiKeysRefusedError")

    assert "requests are signed with those keys and need no app login" in item
    assert "when Robinhood refuses the keys or the signature" in item
