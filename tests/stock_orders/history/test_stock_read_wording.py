"""``read_stock_orders`` is a read, so its docstring says nothing about what isn't sent.

Only methods that act say "nothing is sent"; this is an absence check, not a phrase pin.
"""

import inspect

import pytest

from greenrobin_stocks._stock_orders._history import vocabulary

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("phrase", ["nothing is sent", "sends nothing"])
def test_the_read_docstring_holds_no_sending_phrase(phrase: str) -> None:
    docstring = " ".join((inspect.getdoc(vocabulary.read_stock_orders) or "").split())

    assert docstring
    assert phrase not in docstring
