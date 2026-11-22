"""The changelog's ``[Unreleased]`` names #86, the key methods and each exception they raise.

The check reads only the items naming #86, so other writers' lines never affect it.
"""

import pytest

from tests.crypto_trading_api.support import changelog_item_naming

pytestmark = pytest.mark.unit


def test_one_line_gives_saves_and_loads_keys_on_both_clients():
    item = changelog_item_naming("set_crypto_api_keys")

    assert "both clients" in item
    assert "`save_crypto_api_keys`" in item
    assert "`load_crypto_api_keys`" in item
    assert "private key file (0600) beside the session file" in item
    assert "`CryptoApiKeysMissingError` when none are held" in item


def test_one_line_says_requests_are_signed_and_need_no_app_login():
    item = changelog_item_naming("CryptoApiKeysRefusedError")

    assert "requests are signed with those keys and need no app login" in item
    assert "when Robinhood refuses the keys or the signature" in item
