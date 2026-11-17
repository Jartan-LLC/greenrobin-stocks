"""The four bank reads' surface, ``UnifiedTransfer``'s export and the sub-package's shape.

AC-001-6, 7 and AC-002-4 to 6: logged-out calls send nothing, the signatures and return
annotations are the stories', ``UnifiedTransfer`` is exported and on the reference page,
and ``get_wire_transfers`` is gone. The shape cases pin this sub-package's own names, and
``BankAccount``'s added fields only after Scope 1's five, never its whole field list.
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
from greenrobin_stocks import AsyncClient, BankAccount, BankTransfer, Client, UnifiedTransfer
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
from tests.client.test_core_imports import imported, within
from tests.client.test_reference_page import build_page, sections, words
from tests.conftest import HttpMock
from tests.convention import assert_follows_convention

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
LIST_READS = ["get_linked_bank_accounts", "get_bank_transfers", "get_unified_transfers"]
LIST_PHRASES = ["every page", "``[]``", "LoginRequiredError", "RequestFailedError"]
PHRASES = {
    "get_linked_bank_accounts": ["unlinked ones included", "``Account.url``"],
    "get_bank_account_info": [
        "ASCII letters, digits and hyphens",
        "nothing is sent",
        "an id Robinhood doesn't know",
        "LoginRequiredError",
        "TypeError",
        "ValueError",
        "RequestFailedError",
        "UnreadableFieldError",
    ],
    "get_bank_transfers": [
        "made from Robinhood",
        "Robinhood received",
        "``ach_relationship``",
        "nothing is sent",
    ],
    "get_unified_transfers": ["both sides' account ids and types"],
}
SCOPE_1_FIELDS = ["id", "url", "account", "state", "unlinked_at"]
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


def flat_doc(obj: object) -> str:
    """An object's docstring with every run of whitespace made one space."""
    return " ".join((inspect.getdoc(obj) or "").split())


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


# AC-001-6, AC-002-4: the login guard runs first


@pytest.mark.parametrize(("name", "kwargs"), READS, ids=READ_NAMES)
def test_a_read_on_a_client_not_logged_in_sends_nothing(
    logged_out_client: Client, http: HttpMock, name: str, kwargs: dict[str, Any]
):
    with pytest.raises(LoginRequiredError):
        call(logged_out_client, name, **kwargs)

    assert http.calls == []


# AC-001-7, AC-002-5: signatures and return annotations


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
def test_the_transfer_read_takes_direction_by_keyword_defaulting_to_none(cls: type):
    parameters = parameters_of(cls, "get_bank_transfers")

    assert list(parameters) == ["self", "direction"]
    assert parameters["direction"].kind is inspect.Parameter.KEYWORD_ONLY
    assert parameters["direction"].default is None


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


# AC-002-5b: the export and the reference page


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
def test_the_page_lists_the_four_reads_on_each_client(page: dict[str, str], client_name: str):
    section = page[f"greenrobin_stocks.{client_name}"]

    for name in READ_NAMES:
        assert f"{name}(" in section, name


@SPHINX
def test_the_page_documents_bank_accounts_added_fields(page: dict[str, str]):
    section = words(page["greenrobin_stocks.BankAccount"])

    for name in ADDED_FIELDS:
        assert name in section, name


# AC-002-6: the wire-transfer read is removed


def test_get_wire_transfers_is_on_neither_client(client: Client):
    for owner in (Client, AsyncClient, client):
        assert not hasattr(owner, "get_wire_transfers")


def test_get_wire_transfers_raises_the_removed_name_error_from_the_package():
    with pytest.raises(RemovedNameError, match="get_wire_transfers"):
        getattr(greenrobin_stocks, "get_wire_transfers")  # noqa: B009 -- the lookup is the case


# What the docstrings say


@pytest.mark.parametrize("phrase", LIST_PHRASES)
@pytest.mark.parametrize("name", LIST_READS)
@pytest.mark.parametrize("cls", CLASSES, ids=lambda c: c.__name__)
def test_each_list_read_docstring_states_every_page_empty_and_its_failures(
    cls: type, name: str, phrase: str
):
    assert phrase in flat_doc(getattr(cls, name))


@pytest.mark.parametrize(
    ("name", "phrase"),
    [(name, phrase) for name, phrases in PHRASES.items() for phrase in phrases],
)
@pytest.mark.parametrize("cls", CLASSES, ids=lambda c: c.__name__)
def test_the_read_docstrings_say_what_the_stories_ask(cls: type, name: str, phrase: str):
    assert phrase in flat_doc(getattr(cls, name))


@pytest.mark.parametrize("name", READ_NAMES)
def test_the_two_mixins_document_each_read_the_same_way_with_no_example(name: str):
    sync_doc = inspect.getdoc(getattr(_bank_reads.SyncMethods, name))
    async_doc = inspect.getdoc(getattr(_bank_reads.AsyncMethods, name))

    assert sync_doc
    assert sync_doc == async_doc
    assert ">>>" not in sync_doc


def test_unified_transfers_docstring_lists_its_fields_and_the_open_account_match():
    doc = flat_doc(UnifiedTransfer)

    for name in field_names(UnifiedTransfer):
        assert f"{name}:" in doc, name
    assert "``Account.account_number``" in doc
    assert "``raw``" in doc
    assert ">>>" not in doc


def test_bank_accounts_docstring_lists_the_added_fields_and_keeps_numbers_as_text():
    doc = flat_doc(BankAccount)

    for name in ADDED_FIELDS:
        assert f"{name}:" in doc, name
    assert "leading zero" in doc
    assert "add fields" not in doc


# The sub-package's shape


def test_the_mixins_derive_from_the_core_bases():
    assert _bank_reads.SyncMethods.__bases__ == (SyncCore,)
    assert _bank_reads.AsyncMethods.__bases__ == (AsyncCore,)


@pytest.mark.parametrize("mixin", MIXINS, ids=lambda m: m.__name__)
def test_each_mixin_defines_exactly_the_four_reads(mixin: type):
    assert _members(mixin) == set(READ_NAMES)


def test_the_sub_package_has_no_docstring_section_and_no_construction_hook():
    assert _bank_reads.CLIENT_DOC == ""
    assert not hasattr(_bank_reads, "construct")


# Scope 1's BankAccount fields first, this scope's after them


def test_bank_account_keeps_scope_1s_fields_first_and_adds_the_thirteen_after_them():
    names = field_names(BankAccount)

    assert names[: len(SCOPE_1_FIELDS)] == SCOPE_1_FIELDS
    added = [name for name in names[len(SCOPE_1_FIELDS) :] if name in ADDED_FIELDS]
    assert added == ADDED_FIELDS


# R-35 item 3: no 3.4.16 inventory name at module level


@pytest.mark.parametrize("module", MODULES, ids=lambda m: m.__name__)
def test_no_module_level_name_is_a_removed_name(module: ModuleType):
    assert defined_names(module) & REMOVED_NAMES == set()


# Import direction: the shared records, no sibling, no slot, no interim code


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
