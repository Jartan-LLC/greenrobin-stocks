"""ST-001: IRAs in the listing never change which account is the default.

These pin the default rule as it stands, whatever the listed accounts' types and order.
Every case runs on ``Client`` and ``AsyncClient`` through the harness and asserts that the
listing's request is the only one sent.
"""

from typing import Any

import pytest

from greenrobin_stocks import Client, DefaultAccountError
from tests.accounts.ira.support import (
    ABSENT,
    INDIVIDUAL,
    LISTING_REQUEST,
    ROTH,
    answer_listing,
    entries,
    individual_alone,
    iras_first,
    marked,
    sent,
)
from tests.conftest import HttpMock

pytestmark = pytest.mark.unit


# AC-001-2: the marked individual account, with the IRAs listed after, before or absent


@pytest.mark.parametrize(
    "listed",
    [
        pytest.param(entries(), id="iras-after"),
        pytest.param(iras_first(), id="iras-before"),
        pytest.param(individual_alone(), id="iras-absent"),
    ],
)
def test_the_marked_individual_account_is_the_default_wherever_the_iras_are(
    client: Client, http: HttpMock, listed: list[dict[str, Any]]
):
    answer_listing(http, listed)

    account = client.load_account_profile()

    assert account.account_number == INDIVIDUAL
    assert account.is_ira is False
    assert sent(http) == [LISTING_REQUEST]


# AC-001-2b, AC-001-2c: none or two marked raise; no fallback to the account that isn't an IRA


@pytest.mark.parametrize(
    ("listed", "count_marked"),
    [
        pytest.param(marked(False, False, False), 0, id="none-false"),
        pytest.param(marked(ABSENT, ABSENT, ABSENT), 0, id="none-absent"),
        pytest.param(marked(True, True, False), 2, id="individual-and-roth"),
    ],
)
def test_no_single_marked_account_raises_whatever_the_types(
    client: Client, http: HttpMock, listed: list[dict[str, Any]], count_marked: int
):
    answer_listing(http, listed)

    with pytest.raises(DefaultAccountError) as raised:
        client.load_account_profile()

    assert (raised.value.listed, raised.value.marked) == (3, count_marked)
    assert sent(http) == [LISTING_REQUEST]


# AC-001-2d: a marked IRA is the default


def test_a_marked_ira_is_the_default(client: Client, http: HttpMock):
    answer_listing(http, marked(False, True, False))

    account = client.load_account_profile()

    assert account.account_number == ROTH
    assert account.brokerage_account_type == "ira_roth"
    assert account.is_ira is True
    assert sent(http) == [LISTING_REQUEST]
