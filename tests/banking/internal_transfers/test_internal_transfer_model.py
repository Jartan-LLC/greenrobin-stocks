"""``InternalTransfer``: create's reply read as a model, and its export.

The reply copies the shape of the one recorded create reply (its key names and JSON
types), with synthetic values.
"""

import pytest

import greenrobin_stocks
from greenrobin_stocks import InternalTransfer
from greenrobin_stocks._banking import _internal_transfers
from greenrobin_stocks._models.base import build, declared_fields
from tests.banking.internal_transfers.support import TRANSFER_ID, create_reply
from tests.banking.support import flat_doc

pytestmark = pytest.mark.unit


def test_the_reply_is_read_with_its_transfer_id_and_kept_whole_in_raw():
    reply = create_reply()

    transfer = build(InternalTransfer, reply)

    assert transfer.transfer_id == TRANSFER_ID
    assert transfer.raw == reply


def test_the_model_declares_only_the_transfer_id():
    assert declared_fields(InternalTransfer) == ("transfer_id",)
    assert "transfer_id:" in flat_doc(InternalTransfer)


def test_the_model_is_the_sub_packages_one_export_and_the_packages():
    assert _internal_transfers.__all__ == ["InternalTransfer"]
    assert "InternalTransfer" in greenrobin_stocks.__all__
    assert greenrobin_stocks.InternalTransfer is InternalTransfer
