"""``list_option_orders`` is a read, so its docstring says nothing about what isn't sent (A-138).

R-165 keeps "nothing is sent" only on methods that act; this is an absence check, not a phrase
pin.
"""

import inspect

import pytest

from greenrobin_stocks._option_orders._history import vocabulary

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("phrase", ["nothing is sent", "sends nothing"])
def test_the_read_docstring_holds_no_sending_phrase(phrase: str) -> None:
    docstring = " ".join((inspect.getdoc(vocabulary.list_option_orders) or "").split())

    assert docstring
    assert phrase not in docstring
