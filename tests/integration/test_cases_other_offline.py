"""In-process checks of the banking, crypto, documents, sessions and client case modules.

Each case runs against a ``create_autospec`` stand-in for ``Client``, which records the
calls and checks their arguments against the real signatures. Sources are models built
from synthetic payloads, so every expected argument below is a value planted here.
"""

from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any
from unittest.mock import call, create_autospec

import pytest

from greenrobin_stocks import Client
from greenrobin_stocks._banking._bank_records import BankAccount
from greenrobin_stocks._crypto.models import CryptoCurrencyPair, CryptoOrder
from greenrobin_stocks._documents._account_documents.models import Document
from greenrobin_stocks._documents._watchlists.models import Watchlist
from greenrobin_stocks._models.model import build
from tests.integration.cases import banking, client, crypto, documents, sessions
from tests.integration.registry import CaseContext, Kind, NeverCall, ReadCase

pytestmark = pytest.mark.unit

MODULES = (banking, crypto, documents, sessions, client)

_BANK_1 = "0e6f6f4a-0000-4000-8000-000000000001"
_BANK_2 = "0e6f6f4a-0000-4000-8000-000000000002"
_PAIR = "0e6f6f4a-0000-4000-8000-000000000003"
_ORDER_1 = "0e6f6f4a-0000-4000-8000-000000000004"
_ORDER_2 = "0e6f6f4a-0000-4000-8000-000000000005"
_DOC_1 = "https://api.robinhood.com/documents/planted-1/download/"
_DOC_2 = "https://api.robinhood.com/documents/planted-2/download/"
_DOC_3 = "https://api.robinhood.com/documents/planted-3/download/"

_BANK_ACCOUNTS = [build(BankAccount, {"id": _BANK_1}), build(BankAccount, {"id": _BANK_2})]
_PAIR_MODEL = build(CryptoCurrencyPair, {"id": _PAIR, "symbol": "BTC-USD"})
_CRYPTO_ORDERS = [build(CryptoOrder, {"id": _ORDER_1}), build(CryptoOrder, {"id": _ORDER_2})]
# account_statement twice, trade_confirm once, one document without a type: the least
# frequent type among those that aren't None is trade_confirm.
_DOCUMENTS = [
    build(Document, {"type": "account_statement", "download_url": _DOC_1}),
    build(Document, {"type": "trade_confirm", "download_url": _DOC_2}),
    build(Document, {"type": "account_statement", "download_url": _DOC_3}),
    build(Document, {"download_url": _DOC_3}),
]
# An options watchlist first, so the stock-list case must pass over it, and a stock list
# between the two options watchlists, so the options case must take the first.
_OPTIONS = {"allowed_object_types": ["option_strategy"]}
_WATCHLISTS = [
    build(Watchlist, {"display_name": "Planted options", **_OPTIONS}),
    build(Watchlist, {"display_name": "Planted list", "allowed_object_types": ["instrument"]}),
    build(Watchlist, {"display_name": "Second options", **_OPTIONS}),
    build(Watchlist, {"display_name": "Second list"}),
]

# method -> (source value, expected call given the run's tmp_dir). Written out by hand,
# so no expectation is derived from the module under test.
Expected = tuple[object, Callable[[Path], Any]]
EXPECTED: dict[str, Expected] = {
    **{
        name: (None, lambda _, name=name: getattr(call, name)())
        for name in (
            "get_linked_bank_accounts",
            "get_bank_transfers",
            "get_unified_transfers",
            "get_card_transactions",
            "get_interest_payments",
            "get_margin_interest",
            "get_notification_devices",
            "get_referrals",
            "get_stock_loan_payments",
            "get_subscription_fees",
            "load_crypto_profile",
            "get_crypto_currency_pairs",
            "get_crypto_positions",
            "get_open_crypto_positions",
            "get_all_crypto_orders",
            "get_all_open_crypto_orders",
            "get_documents",
            "get_all_watchlists",
            "get_login_state",
        )
    },
    "get_bank_account_info": (_BANK_ACCOUNTS, lambda _: call.get_bank_account_info(_BANK_1)),
    "get_crypto_info": (None, lambda _: call.get_crypto_info("BTC")),
    "get_crypto_id": (None, lambda _: call.get_crypto_id("BTC")),
    "get_crypto_quote": (None, lambda _: call.get_crypto_quote("BTC")),
    "get_crypto_historicals": (None, lambda _: call.get_crypto_historicals("BTC")),
    "get_crypto_info_by_id": (_PAIR_MODEL, lambda _: call.get_crypto_info_by_id(_PAIR)),
    "get_crypto_quote_by_id": (_PAIR_MODEL, lambda _: call.get_crypto_quote_by_id(_PAIR)),
    "get_crypto_order_info": (_CRYPTO_ORDERS, lambda _: call.get_crypto_order_info(_ORDER_1)),
    "download_document": (_DOCUMENTS, lambda d: call.download_document(_DOC_1, dir_path=d)),
    "download_all_documents": (
        _DOCUMENTS,
        lambda d: call.download_all_documents(doctype="trade_confirm", dir_path=d),
    ),
    "export_completed_stock_orders": (None, call.export_completed_stock_orders),
    "export_completed_option_orders": (None, call.export_completed_option_orders),
    "export_completed_crypto_orders": (None, call.export_completed_crypto_orders),
    "get_watchlist_by_name": (_WATCHLISTS, lambda _: call.get_watchlist_by_name("Planted list")),
    "get_option_watchlist_by_name": (
        _WATCHLISTS,
        lambda _: call.get_option_watchlist_by_name("Planted options"),
    ),
}

SOURCES = {
    "get_bank_account_info": "get_linked_bank_accounts",
    "get_crypto_info_by_id": "get_crypto_info",
    "get_crypto_quote_by_id": "get_crypto_info",
    "get_crypto_order_info": "get_all_crypto_orders",
    "download_document": "get_documents",
    "download_all_documents": "get_documents",
    "get_watchlist_by_name": "get_all_watchlists",
    "get_option_watchlist_by_name": "get_all_watchlists",
}

FILE_SAVING = (
    "download_document",
    "download_all_documents",
    "export_completed_stock_orders",
    "export_completed_option_orders",
    "export_completed_crypto_orders",
)

_MONEY = {
    "deposit_funds_to_robinhood_account",
    "withdraw_funds_to_bank_account",
    "transfer_funds_between_accounts",
}
_ACCOUNT_EDIT = {
    "unlink_bank_account",
    "create_watchlist",
    "rename_watchlist",
    "delete_watchlist",
    "post_symbols_to_watchlist",
    "delete_symbols_from_watchlist",
}
_SESSION = {"login", "login_with_tokens", "logout", "refresh_token", "close"}


def _kind_by_name(method: str) -> Kind | None:
    """The kind ``method``'s name gives it, or ``None`` for a read."""
    if method.startswith(("order", "cancel_")):
        return Kind.ORDER
    if method in _MONEY:
        return Kind.MONEY
    if method in _ACCOUNT_EDIT:
        return Kind.ACCOUNT_EDIT
    if method in _SESSION:
        return Kind.SESSION
    return None


OWN_CASES = [(m, c) for m in MODULES for c in m.CASES]
OWN_ENTRIES = [(m, e) for m in MODULES for e in m.NEVER_CALL]


def _case_id(item: tuple[ModuleType, ReadCase]) -> str:
    return item[1].method


def _entry_id(item: tuple[ModuleType, NeverCall]) -> str:
    return item[1].method


def _write_one_file(*args: object, **kwargs: object) -> Path:
    """Stand in for a file-saving method: write one file into the directory it was given."""
    directory = kwargs.get("dir_path", args[0] if args else None)
    assert isinstance(directory, Path)
    saved = directory / "saved.file"
    saved.write_bytes(b"")
    return saved


def _stand_in() -> Any:
    stand_in = create_autospec(Client, instance=True)
    for method in FILE_SAVING:
        getattr(stand_in, method).side_effect = _write_one_file
    return stand_in


@pytest.mark.parametrize("item", OWN_CASES, ids=_case_id)
def test_case_calls_exactly_its_method_once_with_the_planned_arguments(
    item: tuple[ModuleType, ReadCase], tmp_path: Path
) -> None:
    # GIVEN the case's planned source value and a recording stand-in
    _, case = item
    source_value, expected = EXPECTED[case.method]
    stand_in = _stand_in()

    value = case.call(CaseContext(stand_in, source_value, tmp_path))

    # THEN one call, to its own method, with the planned arguments
    assert stand_in.method_calls == [expected(tmp_path)]
    if case.method not in FILE_SAVING:
        assert value is getattr(stand_in, case.method).return_value


@pytest.mark.parametrize("method", FILE_SAVING)
def test_file_saving_case_returns_the_files_saved_in_the_run_directory(
    method: str, tmp_path: Path
) -> None:
    case = documents.CASES[[c.method for c in documents.CASES].index(method)]
    source_value, _ = EXPECTED[method]

    value = case.call(CaseContext(_stand_in(), source_value, tmp_path))

    assert value == [tmp_path / "saved.file"]


def test_every_planned_case_is_declared() -> None:
    declared = {c.method for _, c in OWN_CASES}
    assert set(EXPECTED) <= declared


def test_download_all_documents_breaks_a_frequency_tie_by_type_name(tmp_path: Path) -> None:
    # GIVEN two types seen once each
    case = documents.CASES[[c.method for c in documents.CASES].index("download_all_documents")]
    source = [
        build(Document, {"type": "tax_document", "download_url": _DOC_1}),
        build(Document, {"type": "account_statement", "download_url": _DOC_2}),
    ]
    stand_in = _stand_in()

    case.call(CaseContext(stand_in, source, tmp_path))

    assert stand_in.method_calls == [
        call.download_all_documents(doctype="account_statement", dir_path=tmp_path)
    ]


def test_download_all_documents_skips_on_a_source_with_no_typed_document(tmp_path: Path) -> None:
    case = documents.CASES[[c.method for c in documents.CASES].index("download_all_documents")]
    stand_in = _stand_in()

    assert case.skip_on == (documents.NoTypedDocument,)
    with pytest.raises(documents.NoTypedDocument, match="no document has a type"):
        case.call(CaseContext(stand_in, [build(Document, {"download_url": _DOC_1})], tmp_path))
    assert stand_in.method_calls == []


def _watchlist_case(method: str) -> ReadCase:
    return documents.CASES[[c.method for c in documents.CASES].index(method)]


def test_get_watchlist_by_name_skips_when_every_list_is_an_options_watchlist(
    tmp_path: Path,
) -> None:
    # GIVEN only options watchlists
    case = _watchlist_case("get_watchlist_by_name")
    stand_in = _stand_in()
    source = [w for w in _WATCHLISTS if w.raw.get("allowed_object_types") == ["option_strategy"]]

    # THEN the case skips on its own exception, calling nothing
    assert case.skip_on == (documents.OnlyOptionWatchlists,)
    with pytest.raises(documents.OnlyOptionWatchlists):
        case.call(CaseContext(stand_in, source, tmp_path))
    assert stand_in.method_calls == []


def test_get_option_watchlist_by_name_fails_when_no_list_is_an_options_watchlist(
    tmp_path: Path,
) -> None:
    # GIVEN no options watchlist
    case = _watchlist_case("get_option_watchlist_by_name")
    stand_in = _stand_in()
    source = [w for w in _WATCHLISTS if w.raw.get("allowed_object_types") != ["option_strategy"]]

    # THEN the case fails, calling nothing: it has no skip
    assert case.skip_on == ()
    with pytest.raises(TypeError, match=r"^the source holds no options watchlist$"):
        case.call(CaseContext(stand_in, source, tmp_path))
    assert stand_in.method_calls == []


@pytest.mark.parametrize("item", [i for i in OWN_CASES if i[1].source], ids=_case_id)
def test_sourced_case_refuses_a_source_of_another_shape(
    item: tuple[ModuleType, ReadCase], tmp_path: Path
) -> None:
    # GIVEN a source value holding no model
    _, case = item
    stand_in = _stand_in()

    with pytest.raises(TypeError, match="the source holds no"):
        case.call(CaseContext(stand_in, ["planted"], tmp_path))
    assert stand_in.method_calls == []


@pytest.mark.parametrize("item", OWN_CASES, ids=_case_id)
def test_case_names_a_public_read_method_and_a_source_in_its_module(
    item: tuple[ModuleType, ReadCase],
) -> None:
    module, case = item
    assert not case.method.startswith("_")
    assert callable(getattr(Client, case.method, None))
    assert _kind_by_name(case.method) is None
    assert case.source == SOURCES.get(case.method)
    if case.source is not None:
        assert case.source in {c.method for c in module.CASES}


@pytest.mark.parametrize("item", OWN_ENTRIES, ids=_entry_id)
def test_never_call_entry_names_a_public_method_with_the_kind_its_name_gives(
    item: tuple[ModuleType, NeverCall],
) -> None:
    _, entry = item
    assert not entry.method.startswith("_")
    assert callable(getattr(Client, entry.method, None))
    assert entry.kind is _kind_by_name(entry.method)
