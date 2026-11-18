"""No key in a log record, an exception or a ``repr`` (AC-002-7), on both clients."""

import json
import re
from pathlib import Path

import pytest

from greenrobin_stocks import Client, CryptoApiKeysMissingError
from greenrobin_stocks._crypto_trading_api.keys import CryptoTradingApiState
from tests.crypto_trading_api.support import (
    FAKE_API_KEY,
    FAKE_PRIVATE_KEY,
    PLANTED_PRIVATE_KEY,
    held,
)
from tests.harness import HarnessRun
from tests.request.leak_check import LeakCheck, leak_check

pytestmark = pytest.mark.unit

KEYS = (FAKE_API_KEY, PLANTED_PRIVATE_KEY)


def inspect_error(check: LeakCheck, error: BaseException) -> None:
    check.inspect(error)
    check.inspect(vars(error))


def test_giving_saving_loading_and_refusing_keys_leaks_neither_key(
    logged_out_client: Client, harness_run: HarnessRun, tmp_path: Path
):
    unusable = tmp_path / "unusable.json"
    unusable.write_text(
        json.dumps(
            {
                "format": "greenrobin_stocks.crypto_api_keys",
                "version": 1,
                "api_key": FAKE_API_KEY,
                "private_key": PLANTED_PRIVATE_KEY,
            }
        ),
        encoding="utf-8",
    )
    foreign = tmp_path / "foreign.json"
    foreign.write_text(f"{FAKE_API_KEY} {FAKE_PRIVATE_KEY}", encoding="utf-8")

    with leak_check(*KEYS) as check:
        with pytest.raises(CryptoApiKeysMissingError) as missing:
            logged_out_client.save_crypto_api_keys()
        inspect_error(check, missing.value)

        logged_out_client.set_crypto_api_keys(FAKE_API_KEY, FAKE_PRIVATE_KEY)
        logged_out_client.save_crypto_api_keys()
        logged_out_client.load_crypto_api_keys()

        for api_key, private_key in [
            (FAKE_API_KEY + " ", FAKE_PRIVATE_KEY),
            (FAKE_API_KEY, PLANTED_PRIVATE_KEY),
            (FAKE_API_KEY, FAKE_PRIVATE_KEY.encode()),
        ]:
            with pytest.raises((TypeError, ValueError)) as refused:
                logged_out_client.set_crypto_api_keys(api_key, private_key)  # pyright: ignore[reportArgumentType]
            inspect_error(check, refused.value)

        for path in (unusable, foreign):
            with pytest.raises(ValueError, match=f"^{re.escape(str(path))} ") as unloaded:
                logged_out_client.load_crypto_api_keys(path=path)
            inspect_error(check, unloaded.value)

        client = harness_run.client
        for obj in (client, client._state, client._state.get(CryptoTradingApiState), held(client)):
            check.inspect(obj)

    assert held(harness_run.client) is not None


def test_no_public_attribute_of_the_client_holds_a_key(
    logged_out_client: Client, harness_run: HarnessRun
):
    logged_out_client.set_crypto_api_keys(FAKE_API_KEY, FAKE_PRIVATE_KEY)
    client = harness_run.client

    with leak_check(*KEYS) as check:
        for name in dir(client):
            if not name.startswith("_"):
                check.inspect(getattr(client, name))
        check.inspect({name: value for name, value in vars(client).items() if name[:1] != "_"})
