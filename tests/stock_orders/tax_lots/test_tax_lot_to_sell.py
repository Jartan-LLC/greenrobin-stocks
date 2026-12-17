# pyright: reportUnnecessaryTypeIgnoreComment=true
"""``order_sell_tax_lot`` types its lots as ``TaxLotToSell`` and claims only what it checks.

``make check`` runs pyright over this file. The rule enabled above makes an ignore that
suppresses nothing an error, so if pyright stopped refusing the misspelled key below, it
would fail on that ignore.
"""

import typing
from collections.abc import Sequence
from decimal import Decimal

import pytest

import greenrobin_stocks
from greenrobin_stocks import AsyncClient, Client, TaxLotToSell
from greenrobin_stocks._stock_orders import _tax_lots
from tests.conftest import HttpMock

pytestmark = pytest.mark.unit

NAME = "order_sell_tax_lot"
CLIENTS = [pytest.param(Client, id="Client"), pytest.param(AsyncClient, id="AsyncClient")]


@pytest.mark.parametrize("cls", CLIENTS)
def test_lots_is_a_sequence_of_tax_lots_to_sell(cls: type):
    assert typing.get_type_hints(getattr(cls, NAME))["lots"] == Sequence[TaxLotToSell]


def test_both_keys_are_required_with_their_types():
    assert TaxLotToSell.__required_keys__ == {"open_lot_id", "quantity"}
    assert TaxLotToSell.__optional_keys__ == frozenset()
    assert typing.get_type_hints(TaxLotToSell) == {
        "open_lot_id": str,
        "quantity": Decimal | str | int,
    }


def test_the_type_is_exported_from_the_package():
    assert greenrobin_stocks.TaxLotToSell is _tax_lots.TaxLotToSell
    assert "TaxLotToSell" in greenrobin_stocks.__all__
    assert "TaxLotToSell" in _tax_lots.__all__
    assert TaxLotToSell.__module__ == "greenrobin_stocks"


@pytest.mark.parametrize("cls", CLIENTS)
def test_the_docstring_claims_no_refusal_and_names_the_reads_that_confirm_the_sale(cls: type):
    doc = getattr(cls, NAME).__doc__

    assert "RequestRefusedError" not in doc
    assert "get_stock_order_info" in doc
    assert "get_selected_tax_lots" in doc


def test_a_misspelled_key_is_refused_by_the_type_checker_and_at_run_time(
    client: Client, http: HttpMock
):
    with pytest.raises(ValueError, match=r"lots\[0\] must have exactly the keys"):
        client.order_sell_tax_lot(
            "AAPL",
            [{"lot_id": "lot-1", "quantity": "1"}],  # pyright: ignore[reportArgumentType]
        )

    assert http.calls == []
