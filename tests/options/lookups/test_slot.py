"""The options package's lookup exports and the names its root offers other slots.

Each check goes through ``greenrobin_stocks``, the clients and the ``_options`` root, so a
private module of the package can move or be renamed without failing one.
"""

import inspect

import pytest

import greenrobin_stocks
from greenrobin_stocks import AsyncClient, Client, _options

pytestmark = pytest.mark.unit

EXPORTS = (
    "OptionChain",
    "OptionChainUnderlying",
    "OptionTickSchedule",
    "OptionInstrument",
    "NoTradableChainError",
    "OptionNotFoundError",
    "AmbiguousOptionError",
    "InactiveOptionError",
)
METHODS = (
    "get_chains",
    "find_tradable_options",
    "get_option_instrument_data",
    "get_option_instrument_data_by_id",
)
# The names the root re-imports for other slots: the option operations, and the contract
# check and search core the option orders build on.
OPERATIONS = (
    "chain_for_symbol",
    "tradable_options",
    "option_for_contract",
    "option_for_order_by_id",
    "FoundOption",
    "is_active",
    "CheckedContract",
    "check_contract",
    "find_contract",
)
# The lookup vocabulary, which the root doesn't re-import.
VOCABULARY = (
    "check_filters",
    "ChainRef",
    "pick_chain",
    "fits",
    "was_asked",
    "OPTION_INSTRUMENTS",
    "OPTION_CHAINS",
    "option_instrument_url",
    "option_for_id",
    "OptionFilters",
)


def test_the_exports_are_listed_in_order():
    positions = [greenrobin_stocks.__all__.index(name) for name in EXPORTS]

    assert positions == sorted(positions)


@pytest.mark.parametrize("name", EXPORTS)
def test_each_export_is_a_documented_class_resolving_from_the_root_and_the_slot(name: str):
    exported = getattr(greenrobin_stocks, name)

    assert isinstance(exported, type)
    assert inspect.getdoc(exported)
    assert getattr(_options, name) is exported
    assert name in _options.__all__


@pytest.mark.parametrize("name", METHODS)
def test_each_method_is_on_both_clients_a_coroutine_on_async_client(name: str):
    assert not inspect.iscoroutinefunction(getattr(Client, name))
    assert inspect.iscoroutinefunction(getattr(AsyncClient, name))


@pytest.mark.parametrize("name", OPERATIONS)
def test_each_operation_is_on_the_slot_root_and_never_exported(name: str):
    assert hasattr(_options, name)
    for namespace in (_options, greenrobin_stocks):
        assert name not in namespace.__all__


@pytest.mark.parametrize("name", VOCABULARY)
def test_no_vocabulary_name_is_on_the_slot_root_or_exported(name: str):
    assert not hasattr(_options, name)
    for namespace in (_options, greenrobin_stocks):
        assert name not in namespace.__all__
