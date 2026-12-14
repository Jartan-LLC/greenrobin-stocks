"""The official API's order code, one module per job: placement, order reads and cancels.

Each job module holds its own mixin pair, which the package composes; the vocabulary module
holds the paths and values they share. The planted case runs the binding check over a built
module, so it shows the check flags what it looks for.
"""

import importlib
import importlib.util
import types

import pytest

from greenrobin_stocks import _crypto_trading_api
from greenrobin_stocks._core import AsyncCore, SyncCore
from greenrobin_stocks._crypto_trading_api import (
    order_cancels,
    order_placement,
    order_reads,
    order_vocabulary,
)

pytestmark = pytest.mark.unit

API = "greenrobin_stocks._crypto_trading_api"
# Each job module and the client methods it alone defines.
JOBS: dict[types.ModuleType, frozenset[str]] = {
    order_placement: frozenset(
        {
            "order_crypto_api_market",
            "order_crypto_api_limit",
            "order_crypto_api_stop_loss",
            "order_crypto_api_stop_limit",
        }
    ),
    order_reads: frozenset(
        {
            "get_all_crypto_api_orders",
            "get_all_open_crypto_api_orders",
            "get_crypto_api_order_info",
        }
    ),
    order_cancels: frozenset({"cancel_crypto_api_order", "cancel_all_crypto_api_orders"}),
}
VOCABULARY = {
    "PLACEMENT_PATH",
    "ORDERS_PATH",
    "SIDES",
    "TIMES_IN_FORCE",
    "ORDER_TYPES",
    "ORDER_STATES",
    "ENDED_STATES",
}
JOB_IDS = [job.__name__.rsplit(".", 1)[1] for job in JOBS]


def own_methods(mixin: type) -> set[str]:
    """Return the names ``mixin`` itself defines, dunders left out."""
    return {name for name in vars(mixin) if not name.startswith("__")}


def other_jobs_bound(module: types.ModuleType) -> list[str]:
    """Return each name in ``module`` bound to another job module or one of its mixins."""
    others = [job for job in JOBS if job.__name__ != module.__name__]
    banned = {id(value) for job in others for value in (job, job.SyncMethods, job.AsyncMethods)}
    return sorted(name for name, value in vars(module).items() if id(value) in banned)


@pytest.mark.parametrize(("job", "methods"), JOBS.items(), ids=JOB_IDS)
def test_each_job_module_defines_its_own_mixin_pair_holding_exactly_its_methods(
    job: types.ModuleType, methods: frozenset[str]
):
    sync, asynchronous = job.SyncMethods, job.AsyncMethods

    assert issubclass(sync, SyncCore)
    assert issubclass(asynchronous, AsyncCore)
    assert sync.__module__ == asynchronous.__module__ == job.__name__
    assert own_methods(sync) == own_methods(asynchronous) == methods


@pytest.mark.parametrize("job", JOBS, ids=JOB_IDS)
def test_the_package_composes_each_job_mixin_and_takes_its_methods(job: types.ModuleType):
    for composed, mixin in (
        (_crypto_trading_api.SyncMethods, job.SyncMethods),
        (_crypto_trading_api.AsyncMethods, job.AsyncMethods),
    ):
        assert mixin in composed.__bases__
        for name in JOBS[job]:
            assert getattr(composed, name) is vars(mixin)[name]


def test_the_package_composes_the_mixins_in_the_layout_order():
    order = ["key_methods", "reads", *JOB_IDS, "raw_requests"]

    for composed in (_crypto_trading_api.SyncMethods, _crypto_trading_api.AsyncMethods):
        assert [base.__module__ for base in composed.__bases__] == [f"{API}.{m}" for m in order]


@pytest.mark.parametrize("job", JOBS, ids=JOB_IDS)
def test_no_job_module_binds_another_job_module_or_its_mixins(job: types.ModuleType):
    assert other_jobs_bound(job) == []


def test_the_binding_check_flags_a_planted_job_module_and_mixin():
    planted = types.ModuleType(order_cancels.__name__)
    planted.order_reads = order_reads  # pyright: ignore[reportAttributeAccessIssue]
    planted.ReadMethods = order_reads.SyncMethods  # pyright: ignore[reportAttributeAccessIssue]
    planted.SyncMethods = order_cancels.SyncMethods  # pyright: ignore[reportAttributeAccessIssue]

    assert other_jobs_bound(planted) == ["ReadMethods", "order_reads"]


def test_the_vocabulary_module_holds_the_shared_names_and_no_mixin():
    defined = {name for name in vars(order_vocabulary) if not name.startswith("__")}

    assert defined == VOCABULARY
    assert not any(isinstance(vars(order_vocabulary)[name], type) for name in defined)


@pytest.mark.parametrize("job", JOBS, ids=JOB_IDS)
def test_each_job_module_takes_the_vocabulary_names_it_uses_from_the_vocabulary(
    job: types.ModuleType,
):
    shared = VOCABULARY & set(vars(job))

    assert shared
    assert all(getattr(job, name) is getattr(order_vocabulary, name) for name in shared)


def test_the_old_order_calls_module_is_gone():
    # Spelled in two parts, so `git grep -w` for the old module's name finds no importer here.
    old = f"{API}.order" + "_calls"

    assert importlib.util.find_spec(old) is None


# I-CRYPTOAPIBASE and the M-6 kept paths: the names other scopes import stay at their paths.
KEPT = [
    ("errors", "CryptoApiKeysMissingError"),
    ("errors", "CryptoApiKeysRefusedError"),
    ("keys", "CryptoApiKeys"),
    ("keys", "CryptoTradingApiState"),
    ("keys", "KeyFault"),
    ("keys", "check_keys"),
    ("routes", "CheckedUrl"),
    ("routes", "checked_path"),
    ("routes", "checked_url"),
    ("routes", "OFFICIAL_HOST"),
    ("reads", "ACCOUNT_PATH"),
]


@pytest.mark.parametrize(("module", "name"), KEPT)
def test_each_kept_name_imports_at_its_path(module: str, name: str):
    assert hasattr(importlib.import_module(f"{API}.{module}"), name)


def test_the_keyfile_submodule_imports_at_its_path():
    assert importlib.import_module(f"{API}.keyfile").__name__ == f"{API}.keyfile"
