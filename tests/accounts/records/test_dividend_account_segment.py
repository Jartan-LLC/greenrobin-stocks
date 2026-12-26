"""A dividend whose ``account`` URL segment fails the account-number rule is an unusable answer.

The segment is read as sent, so ``12%33`` isn't read as ``123``: like ``123;x``, it isn't ASCII
letters and digits, and the dividend can't be told to be of any account, so the read raises
``UnexpectedResponseError`` with the dividend as its body. Every case runs on
``Client`` and ``AsyncClient`` and on both dividend reads, with the default account and a given
number.
"""

import pytest

from greenrobin_stocks import Client, UnexpectedResponseError
from tests.accounts.records.support import (
    API,
    DIVIDENDS,
    FIRST,
    accounts,
    answer_listing,
    answer_pages,
    dividends,
)
from tests.conftest import HttpMock
from tests.support import ANSWER_CLAUSE, edited, encoded_last

pytestmark = pytest.mark.unit

READS = ["get_dividends", "get_total_dividends"]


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
    stray = edited(second, account=f"{API}/accounts/{segment}/")
    answer_listing(http, accounts())
    answer_pages(http, DIVIDENDS, [first, stray, third], account_numbers=FIRST)

    # WHEN the dividends are read THEN the dividend can't be told to be of an account
    with pytest.raises(UnexpectedResponseError) as raised:
        getattr(client, read)(account_number=given)

    assert str(raised.value) == (
        "unexpected answer: GET https://api.robinhood.com/dividends/: a dividend's account isn't "
        f"an account URL; {ANSWER_CLAUSE}"
    )
    assert raised.value.body == stray
    assert raised.value.__context__ is None
