"""The unified account read's surface: exports, composition, signature, docs and login guard."""

import inspect

import pytest

import greenrobin_stocks
from greenrobin_stocks import (
    AsyncClient,
    Client,
    LoginRequiredError,
    UnifiedAccount,
)
from greenrobin_stocks._accounts import _records
from greenrobin_stocks._accounts._records import unified_account
from greenrobin_stocks._core import REMOVED_NAMES, RemovedNameError
from greenrobin_stocks._core.seam import defined_in
from tests.conftest import HttpMock
from tests.convention import assert_follows_convention
from tests.docstring_raises import entries, raised

pytestmark = pytest.mark.unit

EXPORTS = [
    "UnifiedAccount",
    "UnifiedAccountEquities",
    "UnifiedAccountCrypto",
    "UnifiedAccountMarginHealth",
]
RAISES = {
    "TypeError",
    "ValueError",
    "DefaultAccountError",
    "UnexpectedResponseError",
    "UnreadableFieldError",
    "RequestFailedError",
    "LoginRequiredError",
}


# Exports and composition


def test_the_models_are_exported_adjacent_in_order_from_both_namespaces():
    for names in (greenrobin_stocks.__all__, _records.__all__):
        start = names.index(EXPORTS[0])
        assert names[start : start + len(EXPORTS)] == EXPORTS
    for name in EXPORTS:
        model = getattr(greenrobin_stocks, name)
        assert model is getattr(_records, name), name
        assert defined_in(model) == unified_account.__name__, name
        assert model.__module__ == greenrobin_stocks.__name__, name


@pytest.mark.parametrize(("cls", "mixin"), [(Client, "SyncMethods"), (AsyncClient, "AsyncMethods")])
def test_the_method_is_defined_by_the_topic_composed_last(cls: type, mixin: str):
    owner = next(base for base in cls.__mro__ if "load_unified_account" in vars(base))

    assert owner is getattr(unified_account, mixin)
    assert getattr(_records, mixin).__bases__[-1] is owner


# Convention and signature


@pytest.mark.parametrize("cls", [Client, AsyncClient])
def test_the_method_follows_the_convention(cls: type[Client | AsyncClient]):
    assert_follows_convention(cls.load_unified_account)


@pytest.mark.parametrize("cls", [Client, AsyncClient])
def test_the_account_number_is_keyword_only_one_number_defaulting_to_none(
    cls: type[Client | AsyncClient],
):
    signature = inspect.signature(cls.load_unified_account, eval_str=True)
    parameters = signature.parameters

    assert list(parameters) == ["self", "account_number"]
    assert parameters["account_number"].kind is inspect.Parameter.KEYWORD_ONLY
    assert parameters["account_number"].default is None
    assert parameters["account_number"].annotation == str | None
    assert signature.return_annotation is UnifiedAccount


def test_the_twins_share_one_signature_and_are_sync_and_coroutine():
    sync, coroutine = Client.load_unified_account, AsyncClient.load_unified_account

    assert inspect.signature(sync) == inspect.signature(coroutine)
    assert not inspect.iscoroutinefunction(sync)
    assert inspect.iscoroutinefunction(coroutine)


def test_a_positional_argument_raises_type_error(client: Client):
    with pytest.raises(TypeError):
        client.load_unified_account("800000001")  # pyright: ignore[reportCallIssue]


# Docstrings


@pytest.mark.parametrize("cls", [Client, AsyncClient])
def test_the_docstring_names_the_exceptions_it_raises(cls: type[Client | AsyncClient]):
    assert {exception.__name__ for exception in raised(cls.load_unified_account)} == RAISES


@pytest.mark.parametrize("cls", [Client, AsyncClient])
def test_the_docstring_has_an_args_entry_per_parameter(cls: type[Client | AsyncClient]):
    assert list(entries(cls.load_unified_account, "Args")) == ["account_number"]


# A logged-out client sends nothing


def test_a_logged_out_client_raises_and_sends_nothing(logged_out_client: Client, http: HttpMock):
    with pytest.raises(LoginRequiredError):
        logged_out_client.load_unified_account()

    assert http.calls == []


# The 3.4.16 names: removed at the package level, on neither client


def test_the_package_level_name_still_raises_removed_name_error():
    assert "load_phoenix_account" in REMOVED_NAMES
    with pytest.raises(RemovedNameError):
        getattr(greenrobin_stocks, "load_phoenix_account")  # noqa: B009 -- a removed name's access is the test


@pytest.mark.parametrize("cls", [Client, AsyncClient])
@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("get_notifications", "get_notification_devices"),
        ("load_phoenix_account", "load_unified_account"),
        ("build_user_profile", "build_account_summary"),
    ],
)
def test_the_3_4_16_names_are_on_neither_client(cls: type, old: str, new: str):
    assert callable(getattr(cls, new, None))
    assert not hasattr(cls, old)
