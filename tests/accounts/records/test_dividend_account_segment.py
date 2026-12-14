"""A dividend whose ``account`` URL segment fails the account-number rule raises naming the field.

The segment is read as sent, so ``12%33`` isn't read as ``123``: like ``123;x``, it isn't ASCII
letters and digits, and the dividend can't be told to be of any account. Every case runs on
``Client`` and ``AsyncClient`` and on both dividend reads, with the default account and a given
number.
"""

import pytest

from greenrobin_stocks import Client, UnreadableFieldError
from tests.accounts.records.support import (
    DIVIDENDS,
    FIRST,
    accounts,
    answer_listing,
    answer_pages,
    dividends,
)
from tests.conftest import HttpMock
from tests.support import edited

pytestmark = pytest.mark.unit

API = "https://api.robinhood.com"
READS = ["get_dividends", "get_total_dividends"]


def encoded_last(number: str) -> str:
    """``number`` with its last character percent-encoded: the same number once decoded."""
    return f"{number[:-1]}%{ord(number[-1]):02X}"


@pytest.mark.parametrize("read", READS)
@pytest.mark.parametrize("given", [None, FIRST], ids=["default", "given"])
@pytest.mark.parametrize(
    "segment",
    [
        pytest.param(encoded_last(FIRST), id="percent-encoded-asked-number"),
        pytest.param("12%33", id="percent-encoded"),
        pytest.param("123;x", id="semicolon"),
    ],
)
def test_a_dividend_whose_account_segment_fails_the_rule_raises(
    client: Client, http: HttpMock, read: str, given: str | None, segment: str
):
    # GIVEN the default account's dividends, one naming its account by a segment that fails the rule
    first, second, third = dividends()
    answer_listing(http, accounts())
    answer_pages(
        http,
        DIVIDENDS,
        [first, edited(second, account=f"{API}/accounts/{segment}/"), third],
        account_numbers=FIRST,
    )

    # WHEN the dividends are read THEN the dividend's account can't be read
    with pytest.raises(UnreadableFieldError) as raised:
        getattr(client, read)(account_number=given)

    assert str(raised.value) == "Dividend.account: expected an account URL"
    assert raised.value.__context__ is None
