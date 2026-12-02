"""``MultipleProductAccountsError``: the product, the count, one message, no account named.

Each case is pure: none sends a request.
"""

import pytest

import greenrobin_stocks
from greenrobin_stocks import (
    DefaultAccountError,
    GreenrobinStocksError,
    MultipleProductAccountsError,
    RequestFailedError,
)
from greenrobin_stocks._accounts._selection.errors import AccountProduct

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("product", "message"),
    [
        (
            "crypto",
            "No single crypto account: Robinhood lists 2 crypto accounts for this login, and no "
            "argument chooses one",
        ),
        (
            "futures",
            "No single futures account: Robinhood lists 3 futures accounts for this login, and "
            "no argument chooses one",
        ),
        (
            "event contracts",
            "No single event-contract account: Robinhood lists 2 event-contract accounts for "
            "this login, and no argument chooses one",
        ),
    ],
)
def test_the_exception_carries_the_product_and_the_count_and_one_message(
    product: AccountProduct, message: str
):
    listed = 3 if product == "futures" else 2

    error = MultipleProductAccountsError(product=product, listed=listed)

    assert (error.product, error.listed) == (product, listed)
    assert error.args == (message,)


def test_it_derives_from_the_base_alone_beside_the_default_account_error():
    assert MultipleProductAccountsError.__bases__ == (GreenrobinStocksError,)
    assert not issubclass(
        MultipleProductAccountsError, (ValueError, RequestFailedError, DefaultAccountError)
    )


def test_the_exception_takes_its_arguments_by_keyword_only():
    with pytest.raises(TypeError):
        MultipleProductAccountsError("crypto", 2)  # pyright: ignore[reportCallIssue]


def test_it_is_exported_from_the_package():
    assert "MultipleProductAccountsError" in greenrobin_stocks.__all__
    assert greenrobin_stocks.MultipleProductAccountsError is MultipleProductAccountsError
