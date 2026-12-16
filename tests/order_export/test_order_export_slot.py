"""The completed-orders export is its own slot, and the checks it shares live in ``_inputs``.

The export slot sits right after the documents slot, and its mixin right after the watchlists'
mixin in each client's method resolution order. Neither slot imports the other: the text checks
and the path checks they share are in ``greenrobin_stocks._inputs``.
"""

import ast
from pathlib import Path

import pytest

from greenrobin_stocks import AsyncClient, Client, _clients, _documents, _futures, _order_export
from greenrobin_stocks._core.seam import defined_in
from greenrobin_stocks._documents import _account_documents, _watchlists
from greenrobin_stocks._inputs import path_input, text_input
from tests import slots_support

pytestmark = pytest.mark.unit

SLOT = "greenrobin_stocks._order_export"
SLOT_DIR = Path(_order_export.__file__).parent
DOCUMENTS = "_documents"

EXPORT_METHODS = [
    "export_completed_stock_orders",
    "export_completed_option_orders",
    "export_completed_crypto_orders",
]
CLIENTS = [pytest.param(Client, id="Client"), pytest.param(AsyncClient, id="AsyncClient")]
# Each client's mixins of the documents slot, its two sub-packages, the export and the slot
# after it.
MIXINS = [
    pytest.param(
        Client,
        _documents.SyncMethods,
        (_account_documents.SyncMethods, _watchlists.SyncMethods),
        _order_export.SyncMethods,
        _futures.SyncMethods,
        id="Client",
    ),
    pytest.param(
        AsyncClient,
        _documents.AsyncMethods,
        (_account_documents.AsyncMethods, _watchlists.AsyncMethods),
        _order_export.AsyncMethods,
        _futures.AsyncMethods,
        id="AsyncClient",
    ),
]


def imported_modules(path: Path) -> list[str]:
    """Every module an ``import`` or ``from`` statement in ``path`` names."""
    names: list[str] = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, f"{path.name} uses a relative import"
            assert node.module is not None
            names.append(node.module)
    return names


def sources(directory: Path) -> list[Path]:
    return sorted(directory.rglob("*.py"))


# The slot's place in the composition


def test_the_slot_is_right_after_the_documents_slot() -> None:
    slots = list(_clients.SLOTS)

    assert slots[slots.index(_documents) + 1] is _order_export


def test_the_test_slot_list_has_it_right_after_the_documents_slot() -> None:
    slots = slots_support.SLOTS

    assert slots[slots.index("_documents") + 1] == "_order_export"


@pytest.mark.parametrize(("client", "documents", "subpackages", "export", "after"), MIXINS)
def test_the_documents_slot_composes_only_its_two_sub_packages(
    client: type, documents: type, subpackages: tuple[type, ...], export: type, after: type
) -> None:
    assert documents.__mro__[1:3] == subpackages
    assert export not in documents.__mro__


@pytest.mark.parametrize(("client", "documents", "subpackages", "export", "after"), MIXINS)
def test_the_export_mixin_resolves_right_after_the_watchlists_mixin(
    client: type, documents: type, subpackages: tuple[type, ...], export: type, after: type
) -> None:
    mro = client.__mro__

    assert mro.index(documents) < mro.index(subpackages[-1])
    assert mro[mro.index(subpackages[-1]) + 1] is export
    assert mro[mro.index(export) + 1] is after


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", EXPORT_METHODS)
def test_each_export_method_is_defined_in_the_slot(cls: type, name: str) -> None:
    module = defined_in(getattr(cls, name))

    assert module == SLOT or module.startswith(f"{SLOT}.")


def test_the_slot_fills_the_seam_names_with_nothing_to_add() -> None:
    assert _order_export.__all__ == []
    assert _order_export.CLIENT_DOC == ""
    with Client() as client:
        assert _order_export.construct(client._state) is None


# The shared checks, and no import of the documents slot


@pytest.mark.parametrize("name", ["check_text", "check_optional_text"])
def test_the_text_checks_are_defined_in_the_text_module(name: str) -> None:
    assert getattr(text_input, name).__module__ == text_input.__name__
    assert not hasattr(path_input, name)


def test_no_module_of_the_slot_imports_the_documents_slot() -> None:
    documents = f"greenrobin_stocks.{DOCUMENTS}"
    found = {
        (path.name, module)
        for path in sources(SLOT_DIR)
        for module in imported_modules(path)
        if module == documents or module.startswith(f"{documents}.")
    }

    assert found == set()


def test_no_file_of_the_slot_names_the_documents_slot() -> None:
    found = [
        path.name for path in sources(SLOT_DIR) if DOCUMENTS in path.read_text(encoding="utf-8")
    ]

    assert found == []
