"""The futures orders' public surface (#84): the cancel, its exception, its entries.

Every assertion names the orders' own method, exception, entries and changelog line, or is
a subset check. The whole-surface test (``tests/client/test_surface.py``) checks them
against the convention and the two clients' parity with no edit.
"""

import importlib
import inspect
import pkgutil
import re
from pathlib import Path
from types import ModuleType

import pytest

import greenrobin_stocks
from greenrobin_stocks import (
    AsyncClient,
    Client,
    GreenrobinStocksError,
    NoContractAccountError,
    RequestFailedError,
)
from greenrobin_stocks._core import REMOVED_NAMES
from greenrobin_stocks._futures import _orders
from greenrobin_stocks._futures._reads.errors import Product
from tests.integration import registry
from tests.integration.cases import futures as futures_cases
from tests.integration.registry import Kind, NeverCall

pytestmark = pytest.mark.unit

CHANGELOG = Path(__file__).parents[2] / "CHANGELOG.md"

CANCELS = ("cancel_futures_order",)
EXPORTS = ("NoContractAccountError",)
CLIENTS = [pytest.param(Client, id="Client"), pytest.param(AsyncClient, id="AsyncClient")]


def _doc(cls: type, name: str) -> str:
    """The method's docstring with its line breaks and indents collapsed to single spaces."""
    return " ".join((inspect.getdoc(getattr(cls, name)) or "").split())


def _orders_modules() -> list[ModuleType]:
    """``_futures._orders`` and every module under it."""
    return [_orders] + [
        importlib.import_module(f"{_orders.__name__}.{info.name}")
        for info in pkgutil.iter_modules(_orders.__path__)
    ]


# The same name and parameters on both clients


@pytest.mark.parametrize("name", CANCELS)
def test_each_cancel_is_on_both_clients_with_the_same_parameters(name: str):
    sync, coroutine = getattr(Client, name), getattr(AsyncClient, name)

    assert not inspect.iscoroutinefunction(sync)
    assert inspect.iscoroutinefunction(coroutine)
    assert inspect.signature(sync).parameters == inspect.signature(coroutine).parameters


@pytest.mark.parametrize("cls", CLIENTS)
def test_the_cancel_takes_order_id_and_no_account_number(
    cls: type[Client] | type[AsyncClient],
):
    signature = inspect.signature(cls.cancel_futures_order)
    parameters = list(signature.parameters.values())[1:]

    assert [(p.name, p.kind, p.default) for p in parameters] == [
        ("order_id", inspect.Parameter.POSITIONAL_OR_KEYWORD, inspect.Parameter.empty)
    ]


# The exception, exported and on the base


@pytest.mark.parametrize("name", EXPORTS)
def test_the_exception_is_exported_on_the_base_and_no_request_failure(name: str):
    exported = getattr(greenrobin_stocks, name)

    assert name in greenrobin_stocks.__all__
    assert name in _orders.__all__
    assert issubclass(exported, GreenrobinStocksError)
    assert not issubclass(exported, (ValueError, RequestFailedError))


@pytest.mark.parametrize(
    ("product", "message"),
    [
        (
            "futures",
            "this login has no futures account: open one in Robinhood before trading futures",
        ),
        (
            "event contracts",
            "this login has no event-contract account: open one in Robinhood before "
            "trading event contracts",
        ),
    ],
)
def test_the_no_account_message_names_the_product(product: Product, message: str):
    error = NoContractAccountError(product=product)

    assert error.product == product
    assert error.args == (message,)


# No module-level name under the orders is a name 3.4.16 exported


def test_no_module_level_name_under_orders_is_a_removed_name():
    defined = {name for module in _orders_modules() for name in vars(module)}

    assert defined & set(REMOVED_NAMES) == set()
    assert {*CANCELS, *EXPORTS} & set(REMOVED_NAMES) == set()


# Never called live, as an order, and none uncovered


def test_the_cancel_is_never_called_as_an_order_and_not_uncovered():
    entries = set(futures_cases.NEVER_CALL)

    assert {NeverCall(name, Kind.ORDER) for name in CANCELS} <= entries
    assert set(CANCELS).isdisjoint(registry.uncovered(Client, registry.collect()))


# What the docstring says


@pytest.mark.parametrize("cls", CLIENTS)
def test_the_cancel_docstring_warns_it_acts_on_a_real_order(cls: type):
    doc = _doc(cls, "cancel_futures_order")

    assert "real order" in doc
    assert "after a 401" in doc
    assert "``get_all_futures_orders``" in doc
    for raised in (
        "LoginRequiredError",
        "NoContractAccountError",
        "TypeError",
        "ValueError",
        "RequestFailedError",
    ):
        assert f"{raised}:" in doc


# The changelog's [Unreleased] names the cancel and its exception under #84


def _unreleased_items() -> list[str]:
    text = CHANGELOG.read_text(encoding="utf-8")
    section = text.split("## [Unreleased]", 1)[1].split("\n## [", 1)[0]
    return [
        " ".join(item.split()) for item in re.split(r"\n(?=- )", section) if item.startswith("- ")
    ]


@pytest.mark.parametrize("name", [*CANCELS, *EXPORTS])
def test_the_changelog_names_the_cancel_and_its_exception_under_84(name: str):
    assert any(f"`{name}" in item and "(#84)" in item for item in _unreleased_items()), name
