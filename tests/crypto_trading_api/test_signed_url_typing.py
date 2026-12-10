# pyright: reportUnnecessaryTypeIgnoreComment=true
"""Strict type checking refuses a signed send to a URL the path check didn't build.

``_signed_send`` checks nothing itself, so the type of its ``url`` is what holds each caller to
``checked_url``. ``make check`` runs pyright over this file. The rule enabled above makes an
ignore that suppresses nothing an error, so if ``_signed_send`` took a plain ``str`` again,
pyright would fail on the ignore below.
"""

from typing import assert_type

import pytest

from greenrobin_stocks import Client
from greenrobin_stocks._crypto_trading_api.routes import OFFICIAL_HOST, CheckedUrl, checked_url
from greenrobin_stocks._crypto_trading_api.signed import _signed_send

pytestmark = pytest.mark.unit

PATH = "/api/v1/crypto/trading/accounts/"


def test_a_checked_url_is_the_official_host_and_the_checked_path():
    url = assert_type(checked_url(PATH), CheckedUrl)

    assert url == OFFICIAL_HOST + PATH


def test_a_plain_str_url_is_refused_by_the_type_checker(client: Client):
    unchecked = OFFICIAL_HOST + PATH

    routine = _signed_send(
        client._state,
        "GET",
        unchecked,  # pyright: ignore[reportArgumentType] -- the unchecked URL under test
        params=None,
        json=None,
        plain_text_ok=False,
    )

    # Never started, so nothing is read or sent.
    routine.close()
