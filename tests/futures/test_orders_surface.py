"""The futures orders' public surface (#84): the cancel, its exception, its entries.

Every assertion names the orders' own method, exception and entries, or is a subset check.
The whole-surface test (``tests/client/test_surface.py``) checks them against the convention
and the two clients' parity with no edit.
"""

import importlib
import inspect
import pkgutil
from types import ModuleType

import pytest

import greenrobin_stocks
from greenrobin_stocks import (
    AsyncClient,
    Client,
    GreenrobinStocksError,
    IncompleteResponseError,
    LoginRequiredError,
    MultipleProductAccountsError,
    NoContractAccountError,
    RequestFailedError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from greenrobin_stocks._core import REMOVED_NAMES
from greenrobin_stocks._futures import _orders
from greenrobin_stocks._futures._reads.errors import Product
from tests.docstring_raises import entries
from tests.futures.support import check_raises_exactly
from tests.integration import registry
from tests.integration.cases import futures as futures_cases
from tests.integration.registry import Kind, NeverCall

pytestmark = pytest.mark.unit

CANCELS = ("cancel_futures_order",)
EXPORTS = ("NoContractAccountError",)
CLIENTS = [pytest.param(Client, id="Client"), pytest.param(AsyncClient, id="AsyncClient")]
# The cancel's Raises entries for a failure before the cancel is sent, by how each must end.
REFUSED_BEFORE_SENDING = {
    "LoginRequiredError": "nothing is sent.",
    "NoContractAccountError": "no cancel is sent.",
    "MultipleProductAccountsError": "no cancel is sent.",
    "TypeError": "nothing is sent.",
    "ValueError": "nothing is sent.",
    "UnreadableFieldError": "no cancel is sent.",
    "IncompleteResponseError": "no cancel is sent.",
}
# The cancel's warning, in its UnexpectedResponseError entry, that the cancel may have been accepted.
MAY_HAVE_BEEN_ACCEPTED = "The cancel may have been accepted;"
# The cancel's warning, before its sections, that it acts on a real order.
REAL_ORDER = "acts on a real order: there is no sandbox."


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


# What the docstring names and warns of


@pytest.mark.parametrize("cls", CLIENTS)
def test_the_cancel_docstring_names_what_it_raises(cls: type[Client] | type[AsyncClient]):
    check_raises_exactly(
        cls.cancel_futures_order,
        {
            LoginRequiredError,
            NoContractAccountError,
            MultipleProductAccountsError,
            TypeError,
            ValueError,
            UnreadableFieldError,
            IncompleteResponseError,
            UnexpectedResponseError,
            RequestFailedError,
        },
    )


@pytest.mark.parametrize("cls", CLIENTS)
def test_the_cancel_docstring_keeps_its_safety_sentences(cls: type[Client] | type[AsyncClient]):
    found = entries(cls.cancel_futures_order)

    for name, ending in REFUSED_BEFORE_SENDING.items():
        assert found[name].endswith(ending), name
    assert MAY_HAVE_BEEN_ACCEPTED in found["UnexpectedResponseError"]


@pytest.mark.parametrize("cls", CLIENTS)
def test_the_cancel_says_which_unexpected_answers_come_before_the_cancel_is_sent(
    cls: type[Client] | type[AsyncClient],
):
    entry = entries(cls.cancel_futures_order)["UnexpectedResponseError"]
    before, sent, after = entry.partition("; no cancel is sent.")

    assert sent
    assert "An account entry isn't an object" in before
    assert "a page of the accounts list isn't a page of results" in before
    assert "links off Robinhood's hosts" in before
    assert MAY_HAVE_BEEN_ACCEPTED in after
    assert MAY_HAVE_BEEN_ACCEPTED not in before


@pytest.mark.parametrize("cls", CLIENTS)
def test_the_cancel_docstring_warns_of_a_real_order(cls: type[Client] | type[AsyncClient]):
    assert REAL_ORDER in _doc(cls, "cancel_futures_order")
