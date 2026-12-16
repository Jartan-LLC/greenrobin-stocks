"""The option history's internal names: one checking routine name, no unused parameters.

Stock's checking order-list routine is ``read_stock_orders``; the option one is
``read_option_orders``, so a maintainer moving between the twin areas reads one name for one
meaning. ``check_order_accounts`` takes only what its callers pass.
"""

import inspect
from collections.abc import Generator

import pytest

from greenrobin_stocks import Client, OptionOrder
from greenrobin_stocks._option_orders._history import methods, vocabulary
from greenrobin_stocks._option_orders._history.vocabulary import check_order_accounts

pytestmark = pytest.mark.unit


def test_get_all_option_orders_runs_read_option_orders(
    client: Client, monkeypatch: pytest.MonkeyPatch
):
    # GIVEN read_option_orders replaced by a routine that records its arguments
    calls: list[dict[str, object]] = []
    result: list[OptionOrder] = []

    def recorded(_state: object, **arguments: object) -> Generator[None, None, list[OptionOrder]]:
        calls.append(arguments)
        return result
        yield

    monkeypatch.setattr(methods, "read_option_orders", recorded)

    # WHEN the client reads its option orders
    orders = client.get_all_option_orders(account_number="5QR10000", start_date="2026-03-04")

    # THEN the method ran read_option_orders with its arguments and returned its result
    assert calls == [{"account_number": "5QR10000", "start_date": "2026-03-04"}]
    assert orders is result


def test_the_vocabulary_has_no_list_option_orders():
    assert not hasattr(vocabulary, "list_option_orders")


def test_check_order_accounts_takes_only_the_orders_and_the_accounts():
    assert list(inspect.signature(check_order_accounts).parameters) == ["orders", "accounts"]
