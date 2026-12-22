"""The flag check: a ``bool`` passes, anything else is refused with a message naming the
parameter, ``0``, ``1`` and ``"false"`` included.
"""

import pytest

from greenrobin_stocks._inputs.flag_input import check_bool

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("value", [True, False])
def test_a_bool_passes_through(value: bool):
    assert check_bool("store_session", value) is value


@pytest.mark.parametrize(
    ("value", "shown"), [(0, "int"), (1, "int"), ("false", "str"), (None, "NoneType")]
)
def test_anything_else_is_refused(value: object, shown: str):
    with pytest.raises(TypeError, match=rf"^with_dividends must be a bool, not {shown}$"):
        check_bool("with_dividends", value)
