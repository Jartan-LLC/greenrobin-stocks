"""The futures orders' public surface (CAP-003 ST-002, #84): the cancel, its exception, its entries.

The merged finding shows a futures ``cancel one`` and ``account``, so ``cancel_futures_order``
is built. Cancel-all isn't: the reads give no ``open_only`` flag (operator ruling R-69 item
3) and the futures orders entry's ``States:`` names no cancellable state, so no open set
can be read (LD-2, PD-4). Event contracts show no cancel, and ST-001 built no order.

Every assertion names this story's own method, exception, entries and changelog line, or is
a subset check (R-37 item 3). The whole-surface test (``tests/client/test_surface.py``)
checks them against the convention and the two clients' parity with no edit.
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
from greenrobin_stocks._futures._reads import futures_routines
from tests.integration import registry
from tests.integration.cases import futures as futures_cases
from tests.integration.registry import Kind, NeverCall

pytestmark = pytest.mark.unit

CHANGELOG = Path(__file__).parents[2] / "CHANGELOG.md"

CANCELS = ("cancel_futures_order",)
EXPORTS = ("NoContractAccountError",)
# LD-2 names of rows not built: cancel-all (no open set), the event-contract cancels (no
# ``cancel one`` shown) and, from ST-001, every order and its data exception.
ABSENT_METHODS = (
    "cancel_all_futures_orders",
    "cancel_event_contract_order",
    "cancel_all_event_contract_orders",
    "order_buy_futures_market",
    "order_sell_futures_market",
    "order_buy_futures_limit",
    "order_sell_futures_limit",
    "order_buy_futures_stop_loss",
    "order_sell_futures_stop_loss",
    "order_buy_event_contract_limit",
    "order_sell_event_contract_limit",
)
ABSENT_EXPORTS = ("UnusableContractDataError",)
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


# AC-002-5: the same name and parameters on both clients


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


# LD-2, AC-002-10: the names of rows not built are absent


@pytest.mark.parametrize("cls", CLIENTS)
def test_the_names_of_rows_not_built_are_absent(cls: type):
    assert [name for name in ABSENT_METHODS if hasattr(cls, name)] == []
    assert set(ABSENT_EXPORTS).isdisjoint(greenrobin_stocks.__all__)


def test_the_reads_give_cancel_all_no_open_set():
    parameters = inspect.signature(futures_routines.read_futures_orders).parameters

    assert "open_only" not in parameters


# LI-004: the exception, exported and on the base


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
def test_the_no_account_message_names_the_product(product: str, message: str):
    error = NoContractAccountError(product=product)

    assert error.product == product
    assert error.args == (message,)


# R-35 item 3: no module-level name under the orders is a 3.4.16 inventory name


def test_no_module_level_name_under_orders_is_a_removed_name():
    defined = {name for module in _orders_modules() for name in vars(module)}

    assert defined & set(REMOVED_NAMES) == set()
    assert {*CANCELS, *EXPORTS} & set(REMOVED_NAMES) == set()


# AC-002-8: never called live, as an order, and none uncovered


def test_the_cancel_is_never_called_as_an_order_and_not_uncovered():
    entries = set(futures_cases.NEVER_CALL)

    assert {NeverCall(name, Kind.ORDER) for name in CANCELS} <= entries
    assert set(CANCELS).isdisjoint(registry.uncovered(Client, registry.collect()))


# AC-002-6, LD-6: what the docstring says


@pytest.mark.parametrize("cls", CLIENTS)
def test_the_cancel_docstring_says_what_ld6_asks(cls: type):
    doc = _doc(cls, "cancel_futures_order")

    assert "The cancel acts on a real order: there is no sandbox." in doc
    assert "sent once and never resent, even after a timeout" in doc
    assert "read the orders with ``get_all_futures_orders`` before cancelling again" in doc
    for raised in (
        "LoginRequiredError",
        "NoContractAccountError",
        "TypeError",
        "ValueError",
        "RequestFailedError",
    ):
        assert f"{raised}:" in doc


# AC-002-9: the changelog's [Unreleased] names the cancel, its product and #84


def _unreleased_items() -> list[str]:
    text = CHANGELOG.read_text(encoding="utf-8")
    section = text.split("## [Unreleased]", 1)[1].split("\n## [", 1)[0]
    return [
        " ".join(item.split()) for item in re.split(r"\n(?=- )", section) if item.startswith("- ")
    ]


@pytest.mark.parametrize("name", [*CANCELS, *EXPORTS])
def test_the_changelog_names_the_cancel_its_product_and_84(name: str):
    items = [item for item in _unreleased_items() if f"`{name}" in item and "(#84)" in item]

    assert any("futures" in item.lower() for item in items), name
