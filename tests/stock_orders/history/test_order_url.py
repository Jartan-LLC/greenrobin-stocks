"""An order's URL is built in one place, ``order_url``, which the read and the cancel call (A-98)."""

import ast
import inspect
import textwrap
from collections.abc import Callable
from pathlib import Path

import pytest

from greenrobin_stocks import _stock_orders
from greenrobin_stocks._stock_orders._cancels import routines
from greenrobin_stocks._stock_orders._history import vocabulary
from greenrobin_stocks._stock_orders._history.vocabulary import order_url

pytestmark = pytest.mark.unit

ORDER_URL_FORM = 'f"{ORDERS_URL}'


def test_order_url_is_the_orders_url_then_the_id_and_a_slash() -> None:
    assert order_url("0a1b-2c3d") == "https://api.robinhood.com/orders/0a1b-2c3d/"


def test_the_stock_order_sources_build_an_order_url_once_inside_order_url() -> None:
    package = Path(inspect.getfile(_stock_orders)).parent
    holders = {
        path.relative_to(package).as_posix(): path.read_text(encoding="utf-8").count(ORDER_URL_FORM)
        for path in sorted(package.rglob("*.py"))
    }

    assert {path: count for path, count in holders.items() if count} == {
        "_history/vocabulary.py": 1
    }
    assert ORDER_URL_FORM in inspect.getsource(vocabulary.order_url)


@pytest.mark.parametrize(
    "routine",
    [
        pytest.param(vocabulary.read_stock_order, id="read"),
        pytest.param(routines._cancel_url, id="cancel"),
    ],
)
def test_the_read_and_the_cancel_call_order_url(routine: Callable[..., object]) -> None:
    tree = ast.parse(textwrap.dedent(inspect.getsource(routine)))
    called = {
        node.func.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }

    assert "order_url" in called
