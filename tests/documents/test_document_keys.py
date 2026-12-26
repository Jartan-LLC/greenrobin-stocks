"""The field read the filters and the name match decide on, before a record is built."""

import pytest

from greenrobin_stocks._documents._keys import read_keys
from greenrobin_stocks._models.base import UnreadableFieldError
from greenrobin_stocks._request import JSONValue
from greenrobin_stocks._stock_orders import StockOrder

pytestmark = pytest.mark.unit


def test_only_the_named_keys_are_read_and_returned_as_values():
    record: JSONValue = {"state": "filled", "cancel": "", "quantity": "not a number"}

    assert read_keys(StockOrder, record, "state", "cancel") == {"state": "filled", "cancel": None}


def test_a_named_key_the_field_cant_read_raises():
    with pytest.raises(UnreadableFieldError, match=r"^StockOrder\.state: expected a string"):
        read_keys(StockOrder, {"state": 5}, "state")


def test_a_record_that_isnt_an_object_raises():
    with pytest.raises(UnreadableFieldError, match=r"^StockOrder: expected a JSON object"):
        read_keys(StockOrder, ["filled"], "state")


def test_a_key_naming_a_field_that_isnt_text_raises():
    with pytest.raises(TypeError) as raised:
        read_keys(StockOrder, {"quantity": "1"}, "quantity")

    assert str(raised.value) == (
        "StockOrder.quantity isn't a text field; this is a bug in greenrobin-stocks: report it at "
        "https://github.com/Jartan-LLC/greenrobin-stocks/issues"
    )
