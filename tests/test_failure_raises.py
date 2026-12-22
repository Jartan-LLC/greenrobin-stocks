"""R-6 and R-9 in every public method's ``Raises:`` section, on both clients.

Every public method is named once, in one of three classes this module holds:
``SENDS_NOTHING``, ``SENDS`` (sends a request and acts on nothing R-9 names) and ``ACTS`` (R-9's
methods). A public method in no class, or in two, fails the check, so a new method can't pass
unclassified.

- R-6 (a failure raises): a method that sends a request names a ``RequestFailedError`` kind in
  its ``Raises:`` section, the class or a subclass, which ``except RequestFailedError`` catches.
- R-9 (the reply to a POST that may have acted is read apart): an acting method's entry for
  such a kind, or its ``CryptoApiOrderSentError`` entry (raised as the failed request's kind
  without subclassing it), says the order, the cancel, the transfer or the unlinking may have
  happened, in one of R-9's phrases. The phrase is pinned on purpose: it is a safety warning.

Two tests back the declared classes: each ``SENDS_NOTHING`` method sends nothing, and ``ACTS``
is R-9's set of methods spelled as names. A failure names every break at once, method by
method.
"""

import re
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path

import pytest

from greenrobin_stocks import AsyncClient, Client
from tests.client.surface import handed_over, package_owned
from tests.conftest import INSTRUMENT_URL, HttpMock
from tests.crypto_trading_api.support import (
    FAKE_API_KEY,
    FAKE_PRIVATE_KEY,
    KNOWN_PATH,
    clients_in,
)
from tests.docstring_raises import entries, failure_entries, has_section
from tests.sessions.support import PLANTED_ACCESS_TOKEN, PLANTED_REFRESH_TOKEN

pytestmark = pytest.mark.unit

SENDS_NOTHING = frozenset(
    {
        "close",
        "get_dividends_by_instrument",
        "get_login_state",
        "load_crypto_api_keys",
        "login_with_tokens",
        "logout",
        "save_crypto_api_keys",
        "set_crypto_api_keys",
        "sign_crypto_api_request",
    }
)
SENDS = frozenset(
    {
        "build_account_summary",
        "build_all_holdings",
        "build_holdings",
        "create_watchlist",
        "delete_symbols_from_watchlist",
        "delete_watchlist",
        "download_all_documents",
        "download_document",
        "export_completed_crypto_orders",
        "export_completed_option_orders",
        "export_completed_stock_orders",
        "find_instrument_data",
        "find_options_by_expiration",
        "find_options_by_expiration_and_strike",
        "find_options_by_specific_profitability",
        "find_options_by_strike",
        "find_stock_orders",
        "find_tradable_options",
        "get_aggregate_open_positions",
        "get_aggregate_positions",
        "get_all_accounts",
        "get_all_crypto_api_orders",
        "get_all_crypto_orders",
        "get_all_event_contract_orders",
        "get_all_event_contract_positions",
        "get_all_futures_orders",
        "get_all_futures_positions",
        "get_all_open_crypto_api_orders",
        "get_all_open_crypto_orders",
        "get_all_open_option_orders",
        "get_all_open_stock_orders",
        "get_all_option_orders",
        "get_all_option_positions",
        "get_all_positions",
        "get_all_stock_orders",
        "get_all_watchlists",
        "get_bank_account_info",
        "get_bank_transfers",
        "get_card_transactions",
        "get_chains",
        "get_closed_tax_lots",
        "get_crypto_api_account",
        "get_crypto_api_best_bid_ask",
        "get_crypto_api_estimated_price",
        "get_crypto_api_holdings",
        "get_crypto_api_order_info",
        "get_crypto_api_raw",
        "get_crypto_api_trading_pairs",
        "get_crypto_api_trading_pairs_by_symbols",
        "get_crypto_currency_pairs",
        "get_crypto_historicals",
        "get_crypto_id",
        "get_crypto_info",
        "get_crypto_info_by_id",
        "get_crypto_order_info",
        "get_crypto_positions",
        "get_crypto_quote",
        "get_crypto_quote_by_id",
        "get_day_trades",
        "get_dividends",
        "get_documents",
        "get_earnings",
        "get_event_contract_quote_by_id",
        "get_event_contract_quotes_by_id",
        "get_events",
        "get_fundamentals",
        "get_futures_contract",
        "get_futures_contract_by_id",
        "get_futures_contracts",
        "get_futures_pnl",
        "get_futures_quote",
        "get_futures_quote_by_id",
        "get_futures_quotes_by_id",
        "get_historical_portfolio",
        "get_instrument_by_url",
        "get_instruments_by_symbols",
        "get_interest_payments",
        "get_latest_price",
        "get_linked_bank_accounts",
        "get_margin_calls",
        "get_margin_interest",
        "get_market_hours",
        "get_market_next_open_hours",
        "get_market_next_open_hours_after_date",
        "get_market_today_hours",
        "get_markets",
        "get_name_by_symbol",
        "get_name_by_url",
        "get_news",
        "get_notification_devices",
        "get_open_crypto_positions",
        "get_open_option_positions",
        "get_open_stock_positions",
        "get_option_historicals",
        "get_option_instrument_data",
        "get_option_instrument_data_by_id",
        "get_option_market_data",
        "get_option_market_data_by_id",
        "get_option_order_info",
        "get_option_watchlist_by_name",
        "get_pricebook_by_id",
        "get_pricebook_by_symbol",
        "get_quotes",
        "get_ratings",
        "get_referrals",
        "get_selected_tax_lots",
        "get_splits",
        "get_stock_historicals",
        "get_stock_loan_payments",
        "get_stock_order_info",
        "get_stock_quote_by_id",
        "get_stock_quote_by_symbol",
        "get_subscription_fees",
        "get_symbol_by_url",
        "get_tax_lots",
        "get_top_movers_sp500",
        "get_total_dividends",
        "get_unified_transfers",
        "get_watchlist_by_name",
        "load_account_profile",
        "load_basic_profile",
        "load_crypto_profile",
        "load_event_contract_profile",
        "load_futures_profile",
        "load_investment_profile",
        "load_portfolio_profile",
        "load_security_profile",
        "load_unified_account",
        "load_user_profile",
        "login",
        "post_symbols_to_watchlist",
        "refresh_token",
        "rename_watchlist",
        "stream_quotes",
    }
)
ACTS = frozenset(
    {
        "cancel_all_crypto_api_orders",
        "cancel_all_crypto_orders",
        "cancel_all_option_orders",
        "cancel_all_stock_orders",
        "cancel_crypto_api_order",
        "cancel_crypto_order",
        "cancel_futures_order",
        "cancel_option_order",
        "cancel_stock_order",
        "deposit_funds_to_robinhood_account",
        "order",
        "order_buy_crypto_by_price",
        "order_buy_crypto_by_quantity",
        "order_buy_crypto_limit",
        "order_buy_crypto_limit_by_price",
        "order_buy_fractional_by_price",
        "order_buy_fractional_by_quantity",
        "order_buy_limit",
        "order_buy_market",
        "order_buy_option_limit",
        "order_buy_option_limit_by_id",
        "order_buy_option_market",
        "order_buy_option_market_by_id",
        "order_buy_option_stop_limit",
        "order_buy_option_stop_limit_by_id",
        "order_buy_stop_limit",
        "order_buy_stop_loss",
        "order_buy_trailing_stop",
        "order_crypto",
        "order_crypto_api_limit",
        "order_crypto_api_market",
        "order_crypto_api_stop_limit",
        "order_crypto_api_stop_loss",
        "order_option_credit_spread",
        "order_option_debit_spread",
        "order_option_spread",
        "order_sell_crypto_by_price",
        "order_sell_crypto_by_quantity",
        "order_sell_crypto_limit",
        "order_sell_crypto_limit_by_price",
        "order_sell_fractional_by_price",
        "order_sell_fractional_by_quantity",
        "order_sell_limit",
        "order_sell_market",
        "order_sell_option_limit",
        "order_sell_option_limit_by_id",
        "order_sell_option_market",
        "order_sell_option_market_by_id",
        "order_sell_option_stop_limit",
        "order_sell_option_stop_limit_by_id",
        "order_sell_stop_limit",
        "order_sell_stop_loss",
        "order_sell_tax_lot",
        "order_sell_trailing_stop",
        "order_trailing_stop",
        "post_crypto_api_raw",
        "transfer_funds_between_accounts",
        "unlink_bank_account",
        "withdraw_funds_to_bank_account",
    }
)
CLASSES = {"SENDS_NOTHING": SENDS_NOTHING, "SENDS": SENDS, "ACTS": ACTS}

# R-9's note, as its text and the docstrings word it.
R9_PHRASE = re.compile(r"may have (?:been (?:placed|accepted|made|unlinked)|acted)")
# Raised as the failed request's kind, through a subclass of both, so its entry is the
# failure entry of an official-API order's POST.
SENT_ERROR = "CryptoApiOrderSentError"


def public_methods(cls: type) -> list[str]:
    """``cls``'s public method names, as the surface and twin checks read them."""
    return [name for name in handed_over(cls, owned=package_owned) if name != "__init__"]


def classification_breaks(
    methods: Iterable[str], classes: Mapping[str, frozenset[str]]
) -> list[str]:
    """One line per public method in no class or in two, and per class name no method has."""
    methods = set(methods)
    breaks: list[str] = []
    for name in sorted(methods):
        holding = [label for label, names in classes.items() if name in names]
        if not holding:
            breaks.append(f"{name}: in no class; add it to SENDS_NOTHING, SENDS or ACTS")
        elif len(holding) > 1:
            breaks.append(f"{name}: in {' and '.join(holding)}; keep it in one")
    breaks.extend(
        f"{name}: in {label}, but no public method has this name"
        for label, names in classes.items()
        for name in sorted(names - methods)
    )
    return breaks


def raises_breaks(cls: type, sends: Iterable[str], acts: Iterable[str]) -> list[str]:
    """One line per break of R-6 by a sending or acting method, and of R-9 by an acting one."""
    acting = set(acts)
    breaks: list[str] = []
    for name in sorted(set(sends) | acting):
        method = getattr(cls, name)
        failures = failure_entries(method)
        if not failures:
            breaks.append(
                f"{cls.__name__}.{name}: R-6: it sends a request, but its Raises section "
                "names no RequestFailedError kind"
            )
        if name not in acting:
            continue
        listed = entries(method) if has_section(method) else {}
        noted = [text for entry, text in listed.items() if entry in failures or entry == SENT_ERROR]
        if not any(R9_PHRASE.search(text) for text in noted):
            breaks.append(
                f"{cls.__name__}.{name}: R-9: it acts, but none of its RequestFailedError-kind "
                f"or {SENT_ERROR} entries says it may have been placed, accepted, made or "
                "unlinked, or may have acted"
            )
    return breaks


# The live check, on both clients


@pytest.mark.parametrize("cls", [Client, AsyncClient], ids=lambda cls: cls.__name__)
def test_every_public_method_is_in_exactly_one_class(cls: type) -> None:
    breaks = classification_breaks(public_methods(cls), CLASSES)

    assert not breaks, "\n".join(breaks)


@pytest.mark.parametrize("cls", [Client, AsyncClient], ids=lambda cls: cls.__name__)
def test_each_sending_method_names_a_request_failure_r6(cls: type) -> None:
    breaks = [line for line in raises_breaks(cls, SENDS, ACTS) if ": R-6: " in line]

    assert not breaks, "\n".join(breaks)


@pytest.mark.parametrize("cls", [Client, AsyncClient], ids=lambda cls: cls.__name__)
def test_each_acting_method_says_it_may_have_acted_r9(cls: type) -> None:
    breaks = [line for line in raises_breaks(cls, SENDS, ACTS) if ": R-9: " in line]

    assert not breaks, "\n".join(breaks)


# Planted methods: the check fails each break and passes each allowed form


class Planted:
    """Sample methods, each docstring written for one case of the check."""

    def reads_bare(self) -> None:
        """Send a GET.

        Raises:
            ValueError: An argument is refused; nothing is sent.
        """

    def reads_through_a_subclass(self) -> None:
        """Send a GET.

        Raises:
            RequestTimeoutError: No answer came in time.
        """

    def places_without_the_note(self) -> None:
        """Send an order's POST.

        Raises:
            RequestFailedError: A request failed.
        """

    def places_with_the_note_in_a_subclass(self) -> None:
        """Send an order's POST.

        Raises:
            ValueError: An argument is refused; nothing is sent.
            RequestRefusedError: Robinhood answered a 5xx, and the order may have been placed.
        """

    def places_with_the_note_outside_a_failure_entry(self) -> None:
        """Send an order's POST.

        Raises:
            ValueError: An argument is refused; the order may have been placed elsewhere.
            RequestFailedError: A request failed.
        """

    def places_with_the_note_in_the_sent_error(self) -> None:
        """Send an official-API order's POST.

        Raises:
            RequestFailedError: The pair read failed; no order is sent.
            CryptoApiOrderSentError: The POST was sent or tried, then failed; the order may
                have been placed.
        """


def test_a_planted_sending_method_without_a_request_failure_fails_r6() -> None:
    breaks = raises_breaks(Planted, {"reads_bare"}, set())

    assert breaks == [
        "Planted.reads_bare: R-6: it sends a request, but its Raises section names no "
        "RequestFailedError kind"
    ]


def test_a_planted_sending_method_naming_a_subclass_passes_r6() -> None:
    assert raises_breaks(Planted, {"reads_through_a_subclass"}, set()) == []


def test_a_planted_acting_method_without_the_note_fails_r9() -> None:
    breaks = raises_breaks(Planted, set(), {"places_without_the_note"})

    assert len(breaks) == 1
    assert breaks[0].startswith("Planted.places_without_the_note: R-9: it acts, but none")


def test_the_note_outside_a_request_failure_entry_fails_r9() -> None:
    breaks = raises_breaks(Planted, set(), {"places_with_the_note_outside_a_failure_entry"})

    assert len(breaks) == 1
    assert ": R-9: " in breaks[0]


@pytest.mark.parametrize(
    "name", ["places_with_the_note_in_a_subclass", "places_with_the_note_in_the_sent_error"]
)
def test_the_note_in_a_subclass_or_the_sent_error_entry_passes_r9(name: str) -> None:
    assert raises_breaks(Planted, set(), {name}) == []


def test_a_planted_method_with_no_raises_section_fails_r6_and_r9() -> None:
    class NoSection:
        def place(self) -> None:
            """Send an order's POST."""

    breaks = raises_breaks(NoSection, set(), {"place"})

    assert [line.split(": ")[1] for line in breaks] == ["R-6", "R-9"]


def test_a_planted_unclassified_method_fails() -> None:
    breaks = classification_breaks(["reads", "places"], {"SENDS": frozenset({"reads"})})

    assert breaks == ["places: in no class; add it to SENDS_NOTHING, SENDS or ACTS"]


def test_a_planted_method_in_two_classes_fails() -> None:
    classes = {"SENDS": frozenset({"places"}), "ACTS": frozenset({"places"})}

    assert classification_breaks(["places"], classes) == [
        "places: in SENDS and ACTS; keep it in one"
    ]


def test_a_classified_name_no_method_has_fails() -> None:
    classes = {"SENDS": frozenset({"reads", "gone"})}

    assert classification_breaks(["reads"], classes) == [
        "gone: in SENDS, but no public method has this name"
    ]


# Backing for the declared classes


def test_acts_is_r9s_set_of_methods() -> None:
    # R-9's Applies to: placing or cancelling an order, a deposit, a withdrawal, a transfer
    # between accounts, unlinking a bank account, and post_crypto_api_raw.
    expected = {name for name in public_methods(Client) if name.startswith(("order", "cancel"))} | {
        "deposit_funds_to_robinhood_account",
        "withdraw_funds_to_bank_account",
        "transfer_funds_between_accounts",
        "unlink_bank_account",
        "post_crypto_api_raw",
    }

    assert expected == ACTS


@pytest.mark.parametrize("name", sorted(SENDS_NOTHING))
def test_a_method_that_sends_nothing_names_no_request_failure(name: str) -> None:
    assert failure_entries(getattr(Client, name)) == {}


@pytest.fixture
def harness_clients(tmp_path: Path) -> tuple[type[Client], type[AsyncClient]]:
    # A login with tokens and a logout touch the session file, kept in the test's directory.
    return clients_in(session_dir=tmp_path)


def _keyed(client: Client) -> None:
    client.set_crypto_api_keys(FAKE_API_KEY, FAKE_PRIVATE_KEY)


def _load_saved(client: Client, path: Path) -> None:
    _keyed(client)
    client.save_crypto_api_keys(path=path)
    client.load_crypto_api_keys(path=path)


# Each SENDS_NOTHING method called with what it needs; a key file is written to the test's
# directory.
CALLS: dict[str, Callable[[Client, Path], object]] = {
    "close": lambda client, _: client.close(),
    "get_dividends_by_instrument": lambda client, _: client.get_dividends_by_instrument(
        INSTRUMENT_URL, []
    ),
    "get_login_state": lambda client, _: client.get_login_state(),
    "load_crypto_api_keys": lambda client, tmp: _load_saved(client, tmp / "keys.json"),
    "login_with_tokens": lambda client, _: client.login_with_tokens(
        access_token=PLANTED_ACCESS_TOKEN, refresh_token=PLANTED_REFRESH_TOKEN
    ),
    "logout": lambda client, _: client.logout(),
    "save_crypto_api_keys": lambda client, tmp: (
        _keyed(client),
        client.save_crypto_api_keys(path=tmp / "keys.json"),
    ),
    "set_crypto_api_keys": lambda client, _: _keyed(client),
    "sign_crypto_api_request": lambda client, _: (
        _keyed(client),
        client.sign_crypto_api_request("GET", KNOWN_PATH),
    ),
}


def test_every_method_that_sends_nothing_has_a_call() -> None:
    assert set(CALLS) == SENDS_NOTHING


@pytest.mark.parametrize("name", sorted(CALLS))
def test_a_method_that_sends_nothing_sends_no_request(
    name: str, client: Client, http: HttpMock, tmp_path: Path
) -> None:
    # GIVEN a client on a mock with no route registered
    # WHEN the method runs
    CALLS[name](client, tmp_path)

    # THEN no request reached the mock
    assert [f"{call.request.method} {call.request.url}" for call in http.calls] == []
