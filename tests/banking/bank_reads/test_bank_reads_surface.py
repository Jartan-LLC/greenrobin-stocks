"""The bank reads' surface, ``UnifiedTransfer``'s export and the sub-package's shape.

Logged-out calls send nothing, the signatures and return annotations are pinned,
``UnifiedTransfer`` is exported and on the reference page, and ``get_wire_transfers`` is
gone. The shape cases pin this sub-package's own names, and ``BankAccount``'s added fields
only after its first five, never its whole field list.
"""

import ast
import dataclasses
import importlib.util
import inspect
import sys
import typing
from collections.abc import Mapping
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

import greenrobin_stocks
from greenrobin_stocks import (
    AsyncClient,
    BankAccount,
    BankTransfer,
    Client,
    RequestFailedError,
    RequestRefusedError,
    UnifiedTransfer,
    UnreadableFieldError,
)
from greenrobin_stocks._banking import _bank_reads
from greenrobin_stocks._banking._bank_reads import models, reads
from greenrobin_stocks._core import (
    REMOVED_NAMES,
    AsyncCore,
    LoginRequiredError,
    RemovedNameError,
    SyncCore,
)
from greenrobin_stocks._core.seam import _members
from tests.banking.bank_reads.support import READ_NAMES, READS, call
from tests.banking.support import flat_doc
from tests.client.test_core_imports import imported, within
from tests.client.test_reference_page import build_page, sections, words
from tests.conftest import HttpMock
from tests.convention import assert_follows_convention
from tests.docstring_raises import raised

pytestmark = pytest.mark.unit

CLASSES = [Client, AsyncClient]
MIXINS = [_bank_reads.SyncMethods, _bank_reads.AsyncMethods]
MODULES = [_bank_reads, models, reads]
RETURNS = {
    "get_linked_bank_accounts": list[BankAccount],
    "get_bank_account_info": BankAccount,
    "get_bank_transfers": list[BankTransfer],
    "get_unified_transfers": list[UnifiedTransfer],
}
# The exceptions each read's Raises section names.
READ_RAISES: set[type[BaseException]] = {
    LoginRequiredError,
    RequestFailedError,
    UnreadableFieldError,
}
RAISES: dict[str, set[type[BaseException]]] = {
    "get_linked_bank_accounts": READ_RAISES,
    "get_bank_account_info": {*READ_RAISES, TypeError, ValueError, RequestRefusedError},
    "get_bank_transfers": {*READ_RAISES, ValueError},
    "get_unified_transfers": READ_RAISES,
}
FIRST_FIELDS = ["id", "url", "account", "state", "unlinked_at"]
ADDED_FIELDS = [
    "unlink",
    "verification_method",
    "bank_account_nickname",
    "bank_account_number",
    "bank_account_type",
    "bank_account_holder_name",
    "bank_routing_number",
    "source_type",
    "verified",
    "has_outgoing_wire_details",
    "initial_deposit",
    "created_at",
    "first_created_at",
]
ALLOWED_IMPORTS = (
    "greenrobin_stocks._core",
    "greenrobin_stocks._request",
    "greenrobin_stocks._models.base",
    "greenrobin_stocks._banking._bank_records",
    "greenrobin_stocks._banking._bank_reads",
)
SPHINX = pytest.mark.skipif(
    importlib.util.find_spec("sphinx") is None,
    reason="Sphinx is in the docs dependency group (uv sync --group docs)",
)


def field_names(model: Any) -> list[str]:
    """The names of a model's declared fields, in declaration order."""
    return [field.name for field in dataclasses.fields(model)]


def parameters_of(cls: type, name: str) -> Mapping[str, inspect.Parameter]:
    """The parameters of the method ``name`` of ``cls``."""
    return inspect.signature(getattr(cls, name)).parameters


def defined_names(module: ModuleType) -> set[str]:
    """Every name a module binds at its top level by assignment, definition or import."""
    tree = ast.parse(Path(inspect.getfile(module)).read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            names.update(t.id for t in node.targets if isinstance(t, ast.Name))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
        elif isinstance(node, ast.ImportFrom):
            names.update(alias.asname or alias.name for alias in node.names)
    return names


@pytest.mark.parametrize(("name", "kwargs"), READS, ids=READ_NAMES)
def test_a_read_on_a_client_not_logged_in_sends_nothing(
    logged_out_client: Client, http: HttpMock, name: str, kwargs: dict[str, Any]
):
    with pytest.raises(LoginRequiredError):
        call(logged_out_client, name, **kwargs)

    assert http.calls == []


# Signatures and return annotations


@pytest.mark.parametrize("cls", CLASSES, ids=lambda c: c.__name__)
def test_the_listing_and_unified_reads_take_no_parameter(cls: type):
    for name in ("get_linked_bank_accounts", "get_unified_transfers"):
        assert list(inspect.signature(getattr(cls, name)).parameters) == ["self"], name


@pytest.mark.parametrize("cls", CLASSES, ids=lambda c: c.__name__)
def test_the_details_read_takes_bank_id_by_position(cls: type):
    parameters = parameters_of(cls, "get_bank_account_info")

    assert list(parameters) == ["self", "bank_id"]
    assert parameters["bank_id"].kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
    assert parameters["bank_id"].default is inspect.Parameter.empty


@pytest.mark.parametrize("cls", CLASSES, ids=lambda c: c.__name__)
def test_the_transfer_read_takes_received_or_none_by_keyword_defaulting_to_none(cls: type):
    parameters = parameters_of(cls, "get_bank_transfers")

    assert list(parameters) == ["self", "direction"]
    assert parameters["direction"].kind is inspect.Parameter.KEYWORD_ONLY
    assert parameters["direction"].default is None
    assert parameters["direction"].annotation == typing.Literal["received"] | None


@pytest.mark.parametrize("name", READ_NAMES)
@pytest.mark.parametrize("cls", CLASSES, ids=lambda c: c.__name__)
def test_each_read_declares_its_model_and_follows_the_convention(cls: type, name: str):
    method = getattr(cls, name)

    assert typing.get_type_hints(method)["return"] == RETURNS[name]
    assert inspect.iscoroutinefunction(method) is (cls is AsyncClient)
    assert_follows_convention(method)


@pytest.mark.parametrize(("name", "kwargs"), READS, ids=READ_NAMES)
def test_info_is_refused_before_anything_is_sent(
    client: Client, http: HttpMock, name: str, kwargs: dict[str, Any]
):
    with pytest.raises(TypeError, match="info"):
        call(client, name, info="state", **kwargs)

    assert http.calls == []


# The export and the reference page


def test_unified_transfer_is_exported_from_the_package():
    assert _bank_reads.__all__ == ["UnifiedTransfer"]
    assert "UnifiedTransfer" in greenrobin_stocks.__all__
    assert greenrobin_stocks.UnifiedTransfer is models.UnifiedTransfer
    assert vars(_bank_reads)["UnifiedTransfer"] is models.UnifiedTransfer


@pytest.fixture(scope="module")
def page(tmp_path_factory: pytest.TempPathFactory) -> dict[str, str]:
    return sections(build_page(tmp_path_factory.mktemp("bank_reads"), "greenrobin_stocks"))


@SPHINX
def test_the_page_documents_unified_transfer_and_its_fields(page: dict[str, str]):
    section = words(page["greenrobin_stocks.UnifiedTransfer"])

    for name in field_names(UnifiedTransfer):
        assert name in section, name


@SPHINX
@pytest.mark.parametrize("client_name", ["Client", "AsyncClient"])
def test_the_page_lists_the_bank_reads_on_each_client(page: dict[str, str], client_name: str):
    section = page[f"greenrobin_stocks.{client_name}"]

    for name in READ_NAMES:
        assert f"{name}(" in section, name


@SPHINX
def test_the_page_documents_bank_accounts_added_fields(page: dict[str, str]):
    section = words(page["greenrobin_stocks.BankAccount"])

    for name in ADDED_FIELDS:
        assert name in section, name


def test_get_wire_transfers_is_on_neither_client(client: Client):
    for owner in (Client, AsyncClient, client):
        assert not hasattr(owner, "get_wire_transfers")


def test_get_wire_transfers_raises_the_removed_name_error_from_the_package():
    with pytest.raises(RemovedNameError, match="get_wire_transfers"):
        getattr(greenrobin_stocks, "get_wire_transfers")  # noqa: B009 -- the lookup is the case


# What the docstrings say


@pytest.mark.parametrize("name", READ_NAMES)
@pytest.mark.parametrize("cls", CLASSES, ids=lambda c: c.__name__)
def test_each_read_docstring_names_the_exceptions_it_raises(cls: type, name: str):
    assert raised(getattr(cls, name)) == RAISES[name]


@pytest.mark.parametrize("name", READ_NAMES)
def test_the_two_mixins_document_each_read_the_same_way_with_no_example(name: str):
    sync_doc = inspect.getdoc(getattr(_bank_reads.SyncMethods, name))
    async_doc = inspect.getdoc(getattr(_bank_reads.AsyncMethods, name))

    assert sync_doc
    assert sync_doc == async_doc
    assert ">>>" not in sync_doc


def test_unified_transfers_docstring_lists_its_fields():
    doc = flat_doc(UnifiedTransfer)

    for name in field_names(UnifiedTransfer):
        assert f"{name}:" in doc, name
    assert ">>>" not in doc


def test_bank_accounts_docstring_lists_the_added_fields():
    doc = flat_doc(BankAccount)

    for name in ADDED_FIELDS:
        assert f"{name}:" in doc, name


# The sub-package's shape


def test_the_mixins_derive_from_the_core_bases():
    assert _bank_reads.SyncMethods.__bases__ == (SyncCore,)
    assert _bank_reads.AsyncMethods.__bases__ == (AsyncCore,)


@pytest.mark.parametrize("mixin", MIXINS, ids=lambda m: m.__name__)
def test_each_mixin_defines_exactly_the_bank_reads(mixin: type):
    assert _members(mixin) == set(READ_NAMES)


def test_the_sub_package_has_no_docstring_section_and_no_construction_hook():
    assert _bank_reads.CLIENT_DOC == ""
    assert not hasattr(_bank_reads, "construct")


def test_bank_account_keeps_its_first_fields_first_and_adds_the_bank_reads_fields_after_them():
    names = field_names(BankAccount)

    assert names[: len(FIRST_FIELDS)] == FIRST_FIELDS
    added = [name for name in names[len(FIRST_FIELDS) :] if name in ADDED_FIELDS]
    assert added == ADDED_FIELDS


@pytest.mark.parametrize("module", MODULES, ids=lambda m: m.__name__)
def test_no_module_level_name_is_a_removed_name(module: ModuleType):
    assert defined_names(module) & REMOVED_NAMES == set()


# Import direction: the shared records, no sibling, no slot


@pytest.mark.parametrize("module", MODULES, ids=lambda m: m.__name__)
def test_each_module_imports_only_the_stdlib_and_the_allowed_providers(module: ModuleType):
    path = Path(inspect.getfile(module))

    refused = [
        name
        for name in imported(path)
        if not (
            name.split(".", maxsplit=1)[0] in sys.stdlib_module_names
            or any(within(name, allowed) for allowed in ALLOWED_IMPORTS)
        )
    ]

    assert refused == []
