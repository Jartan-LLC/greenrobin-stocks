"""The seven activity reads' surface, their models' exports and the sub-package's shape.

AC-001-7 to 9 and AC-002-6 to 9: logged-out calls send nothing, the reads take no
parameter and declare a list of their model, the docstrings say what the stories ask, the
eleven models are exported, and ``get_latest_notification`` is gone. The shape cases pin
this sub-package's own names only.
"""

import ast
import inspect
import sys
import typing
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

import greenrobin_stocks
from greenrobin_stocks import AsyncClient, Client
from greenrobin_stocks._banking import _activity
from greenrobin_stocks._banking._activity import models, reads
from greenrobin_stocks._core import (
    REMOVED_NAMES,
    AsyncCore,
    LoginRequiredError,
    RemovedNameError,
    SyncCore,
)
from tests.banking.activity.support import READ_NAMES, READS, call
from tests.client.test_core_imports import imported, within
from tests.conftest import HttpMock
from tests.convention import assert_follows_convention

pytestmark = pytest.mark.unit

CLASSES = [Client, AsyncClient]
MIXINS = [_activity.SyncMethods, _activity.AsyncMethods]
MODELS = [
    "CardTransaction",
    "StockLoanPayment",
    "InterestPaymentAmount",
    "InterestPayment",
    "MarginInterestCharge",
    "SubscriptionFeeRefund",
    "SubscriptionFee",
    "ReferralRewardStock",
    "ReferralReward",
    "Referral",
    "NotificationDevice",
]
EVERY_READ_PHRASES = [
    "every page",
    "``[]``",
    "LoginRequiredError",
    "RequestFailedError",
    "UnreadableFieldError",
]
READ_PHRASES = {
    "get_card_transactions": ["debit card's transactions", "no filter"],
    "get_stock_loan_payments": ["reachable through ``raw``"],
    "get_margin_interest": ["reachable through ``raw``"],
    "get_subscription_fees": ["names its account (``account_number``)"],
    "get_notifications": ["devices registered for push notifications, not notifications"],
}
ALLOWED_IMPORTS = (
    "greenrobin_stocks._core",
    "greenrobin_stocks._request",
    "greenrobin_stocks._models.base",
    "greenrobin_stocks._banking._activity",
)


def flat_doc(obj: object) -> str:
    """An object's docstring with every run of whitespace made one space."""
    return " ".join((inspect.getdoc(obj) or "").split())


def defined_names(module: ModuleType) -> set[str]:
    """Every name a module binds at its top level by assignment or definition."""
    tree = ast.parse(Path(inspect.getfile(module)).read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            names.update(t.id for t in node.targets if isinstance(t, ast.Name))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
    return names


# AC-001-7, AC-002-6: the login guard runs first


@pytest.mark.parametrize("name", READ_NAMES)
def test_a_read_on_a_client_not_logged_in_sends_nothing(
    logged_out_client: Client, http: HttpMock, name: str
):
    with pytest.raises(LoginRequiredError):
        call(logged_out_client, name)

    assert http.calls == []


# AC-001-8, AC-002-7: signatures and return annotations


@pytest.mark.parametrize(("name", "url", "model"), READS, ids=READ_NAMES)
@pytest.mark.parametrize("cls", CLASSES, ids=lambda c: c.__name__)
def test_each_read_takes_no_parameter_and_declares_a_list_of_its_model(
    cls: type, name: str, url: str, model: type
):
    method = getattr(cls, name)

    assert list(inspect.signature(method).parameters) == ["self"]
    assert typing.get_type_hints(method) == {"return": list[model]}
    assert inspect.iscoroutinefunction(method) is (cls is AsyncClient)
    assert_follows_convention(method)


@pytest.mark.parametrize("name", READ_NAMES)
def test_info_is_refused_before_anything_is_sent(client: Client, http: HttpMock, name: str):
    method: Any = getattr(client, name)

    with pytest.raises(TypeError, match="info"):
        method(info="state")

    assert http.calls == []


@pytest.mark.parametrize("name", MODELS)
def test_each_model_is_exported_from_the_package(name: str):
    assert name in greenrobin_stocks.__all__
    assert getattr(greenrobin_stocks, name) is getattr(_activity, name)


# AC-001-9, AC-002-8: what the docstrings say


@pytest.mark.parametrize("phrase", EVERY_READ_PHRASES)
@pytest.mark.parametrize("name", READ_NAMES)
@pytest.mark.parametrize("cls", CLASSES, ids=lambda c: c.__name__)
def test_each_read_docstring_states_every_page_empty_and_its_failures(
    cls: type, name: str, phrase: str
):
    assert phrase in flat_doc(getattr(cls, name))


@pytest.mark.parametrize(
    ("name", "phrase"),
    [(name, phrase) for name, phrases in READ_PHRASES.items() for phrase in phrases],
)
@pytest.mark.parametrize("cls", CLASSES, ids=lambda c: c.__name__)
def test_the_read_docstrings_say_what_the_stories_ask(cls: type, name: str, phrase: str):
    assert phrase in flat_doc(getattr(cls, name))


@pytest.mark.parametrize("name", READ_NAMES)
def test_the_two_mixins_document_each_read_the_same_way_with_no_example(name: str):
    sync_doc = inspect.getdoc(getattr(_activity.SyncMethods, name))
    async_doc = inspect.getdoc(getattr(_activity.AsyncMethods, name))

    assert sync_doc
    assert sync_doc == async_doc
    assert ">>>" not in sync_doc


# AC-002-9: the latest-notification read is removed


def test_get_latest_notification_is_on_neither_client(client: Client):
    for owner in (Client, AsyncClient, client):
        assert not hasattr(owner, "get_latest_notification")


def test_get_latest_notification_raises_the_removed_name_error_from_the_package():
    with pytest.raises(RemovedNameError, match="get_latest_notification"):
        getattr(greenrobin_stocks, "get_latest_notification")  # noqa: B009 -- the lookup is the case


# The sub-package's shape


def test_the_sub_package_exports_the_eleven_models_in_definition_order():
    assert _activity.__all__ == MODELS
    for name in MODELS:
        assert vars(_activity)[name] is getattr(models, name)


def test_the_sub_package_has_no_docstring_section_and_no_construction_hook():
    assert _activity.CLIENT_DOC == ""
    assert not hasattr(_activity, "construct")


def test_the_mixins_derive_from_the_core_bases():
    assert _activity.SyncMethods.__bases__ == (SyncCore,)
    assert _activity.AsyncMethods.__bases__ == (AsyncCore,)


@pytest.mark.parametrize("mixin", MIXINS, ids=lambda m: m.__name__)
def test_each_mixin_defines_exactly_the_seven_reads(mixin: type):
    own = sorted(name for name in vars(mixin) if not name.startswith("_"))

    assert own == sorted(READ_NAMES)


# R-35 item 3: no 3.4.16 inventory name at module level


@pytest.mark.parametrize("module", [_activity, models, reads], ids=lambda m: m.__name__)
def test_no_module_level_name_is_a_removed_name(module: ModuleType):
    assert defined_names(module) & REMOVED_NAMES == set()


# Import direction: no sibling, no slot, no interim code


@pytest.mark.parametrize("module", [_activity, models, reads], ids=lambda m: m.__name__)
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
