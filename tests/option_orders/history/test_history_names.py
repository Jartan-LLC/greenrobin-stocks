"""The option history's internal names: one checking routine name, no unused parameters.

Stock's checking order-list routine is ``read_stock_orders``; the option one is
``read_option_orders``, so a maintainer moving between the twin areas reads one name for one
meaning. ``check_order_accounts`` takes only what its callers pass.
"""

import inspect
import re
from collections.abc import Generator
from pathlib import Path

import pytest

import greenrobin_stocks
from greenrobin_stocks import Client, OptionOrder
from greenrobin_stocks._option_orders._history import methods, vocabulary
from greenrobin_stocks._option_orders._history.vocabulary import check_order_accounts

pytestmark = pytest.mark.unit

SRC = Path(greenrobin_stocks.__file__).parent
OLD_NAME = re.compile(r"\blist_option_orders\b")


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


def test_no_source_names_list_option_orders():
    naming = [
        path.relative_to(SRC)
        for path in sorted(SRC.rglob("*.py"))
        if OLD_NAME.search(path.read_text(encoding="utf-8"))
    ]

    assert naming == []
    assert not hasattr(vocabulary, "list_option_orders")


def test_check_order_accounts_takes_only_the_orders_and_the_accounts():
    assert list(inspect.signature(check_order_accounts).parameters) == ["orders", "accounts"]
