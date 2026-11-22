"""The changelog names #86, the key methods and each exception they raise.

The check reads only the items naming #86, so other writers' lines never affect it, and
finds them before and after a release moves them out of ``[Unreleased]``.
"""

from pathlib import Path

import pytest

from tests.crypto_trading_api import support
from tests.crypto_trading_api.support import changelog_item_naming

pytestmark = pytest.mark.unit


def test_one_line_names_the_key_methods_and_the_missing_keys_error():
    item = changelog_item_naming("set_crypto_api_keys")

    for name in ("save_crypto_api_keys", "load_crypto_api_keys", "CryptoApiKeysMissingError"):
        assert f"`{name}`" in item


def test_an_item_names_the_keys_refused_error():
    # The lookup raises when no #86 item names it.
    changelog_item_naming("CryptoApiKeysRefusedError")


def test_the_items_are_found_after_a_release_moves_them_and_later_entries_arrive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    names = (
        "set_crypto_api_keys",
        "CryptoApiKeysRefusedError",
        "order_crypto_api_market",
        "get_all_crypto_api_orders",
        "get_crypto_api_account",
        "get_crypto_api_best_bid_ask",
    )
    unreleased = [changelog_item_naming(name) for name in names]
    released = tmp_path / "CHANGELOG.md"
    # RELEASING.md step 2 puts a version heading above the entries; a later change then
    # adds its own entry to the emptied [Unreleased].
    released.write_text(
        support.CHANGELOG.read_text(encoding="utf-8").replace(
            "## [Unreleased]\n",
            "## [Unreleased]\n\n### Added\n\n- A later change (#999)\n\n## [4.0.0] - 2026-01-01\n",
            1,
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(support, "CHANGELOG", released)

    assert [changelog_item_naming(name) for name in names] == unreleased
