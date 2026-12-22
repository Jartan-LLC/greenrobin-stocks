"""Each final-gate safeguard, weakened, fails the tests named to hold it.

The money-path matrix and the final gate's other tests hold the tool's safeguards. This
module checks that they can fail. Each row of :data:`MUTATIONS` weakens one guard by changing
one piece of text in one function of the tool, and runs in-process the tests named to kill it:
each must fail on an assertion, a ``pytest.fail`` or a ``pytest.raises`` that saw no error, not
on an error the weakened text raised. The same tests, run unweakened, must pass, so a row can't
pass on a test that fails anyway. A row whose text no longer appears exactly once in its
function fails, so a guard rewritten since can't leave its row silently stale.

A weakened function replaces the original wherever a loaded module of the tests holds it: its
class or module, and every tool or test module that imported it by name. A row fails when a
module of the tool still reaches the original, or the function it wraps, once it is replaced:
through a default argument, a closure, a container, a wrapper, a nested class, an instance, a
bound method or a weak reference, along any chain of references the garbage collector tracks;
``held_out_of_reach`` lists what that leaves out. The tests' own code stays as it is. The
replacement and the check are in ``final_gate_reach.py``.

Safeguard inventory
-------------------
:data:`INVENTORY` lists the functions of the money modules (:data:`MONEY_MODULES`) that hold a
guard of their own: a branch that skips, stops or refuses, a call to a check, a mark on the
run's lists, or a figure a check takes. Each has at least one row, and a test holds the list
equal to the functions the rows weaken. Every other function of those modules is on
:data:`EXEMPT` with a reason that holds for it, and every other module of the tool is on
:data:`OTHER_MODULES` with its reason. Tests walk the tool's source to hold every function to
one list or the other.

Each inventory function has at least one row, not one per guard. A branch that only keeps a
value a read or a call left out from reaching code that needs it has none: weakened, that code
raises, and the run's handler stops with its lists written.

Left unpinned on purpose
------------------------
Weakening each of these leaves the tests passing and nothing unsafe:

- the internal transfer read-back's exact compare of the record's account ids: compared without
  case, they still name the same accounts;
- its exact compare of the state word: ``COMPLETED`` without case is still completed;
- the internal transfer window's approval limit (``approvals`` in ``run_internal_transfer``):
  with one more, each further distinct request would still need its own typed approval;
- each step's own terminal check: the confirmation runs the run's one terminal check first, so
  a later call can't refuse;
- the XSP orders' wait for no order open (``orders:OrderDesk.check_none_open``, whose wait for
  no round trip unfinished has its row): every failure that leaves an order open stops the run
  before them, and the one thing listed still open that a run goes on past, a watchlist left by
  an accepted duplicate, moves no money;
- the official API send's branch for a request the window never let out: without it the step
  reaches the same "order not sent" skip;
- the desk's still-open mark on a failure that may have been taken: the approval already
  listed the order.
"""

import ast
import importlib
import inspect
import re
import sys
import textwrap
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any, Final, cast

import pytest

from tests.integration import final_gate_reach
from tests.integration.final_gate_reach import (
    Replacements,
    drop_unloaded_submodules,
    held_out_of_reach,
)

pytestmark = pytest.mark.unit

PACKAGE = "tests.integration.final_gate"
# The run's module imports every module of the tool, so each module that holds a mutation's
# target is loaded before it is weakened, and keeps no weakened copy after.
importlib.import_module(f"{PACKAGE}.run")
HERE = Path(__file__).parent
MATRIX = "test_final_gate_money_paths.py"
CELL = f"{MATRIX}::test_a_money_request_keeps_every_rule_whatever_fails"
COST = f"{MATRIX}::test_a_buy_shows_and_checks_the_cash_for_the_most_a_re_price_may_cost"
SEND_CAP = f"{MATRIX}::test_a_buys_send_cap_lets_its_cost_at_the_cap_go_and_skips_it_just_over"
NO_MONEY = f"{MATRIX}::test_a_step_reviewed_as_moving_no_money_sends_no_money_request"
NEAR = f"{MATRIX}::test_a_resting_order_priced_near_the_market_is_skipped_before_its_screen"
API_MASK = (
    "test_final_gate_crypto_trading_api.py::"
    "test_the_raw_v2_limit_buy_masks_an_account_number_its_query_encodes_on_screen_and_reason"
)
PRODUCT_NEAR = (
    "test_final_gate_products.py::"
    "test_a_product_order_priced_near_the_market_is_skipped_before_its_screen"
)
GATE = "test_final_gate_gate.py"
INTERNAL = "test_final_gate_internal_transfer.py"
PICKS = "test_final_gate_picks.py"
HOLDS = "test_final_gate_holds.py"
CENT_MORE = ' + Decimal("0.01")'
CENT_LESS = ' - Decimal("0.01")'


@dataclass(frozen=True)
class Mutation:
    """One safeguard weakened, and the tests that must fail on it.

    Attributes:
        safeguard: What the weakened text guards.
        function: The function or method changed, as ``module:qualname`` under the tool's
            package.
        old: The text weakened, found exactly once in the function's source.
        new: The text it becomes.
        killers: The tests that must fail, as pytest IDs relative to this directory.
        posix_only: Whether the killers need a pseudo-terminal, which Windows lacks: there the
            row and its killers' unweakened run are skipped.
    """

    safeguard: str
    function: str
    old: str
    new: str
    killers: tuple[str, ...]
    posix_only: bool = False


def cell(target: str, fault: str) -> str:
    """The matrix cell of ``target`` under ``fault``, by its pytest ID."""
    return f"{CELL}[{target} | {fault}]"


MUTATIONS: tuple[Mutation, ...] = (
    Mutation(
        "the typed approval word",
        "gate:Gate.ask",
        ".strip() == APPROVAL_WORD",
        " is not None",
        (cell("limit buy limit buy", "declined"), cell("$1 internal transfer create", "declined")),
    ),
    Mutation(
        "a window's limit on approvals",
        "gate:Gate._check_armed",
        "if len(window.given) >= window.approvals:",
        "if False:",
        (
            f"{GATE}::test_a_window_of_two_approvals_asks_on_each_distinct_request_and_refuses_a_third",
            f"{GATE}::test_a_second_order_in_an_approved_step_is_refused",
        ),
    ),
    Mutation(
        "no resend after a 401",
        "sending:send_once",
        "resend=False",
        "resend=True",
        (
            cell("limit buy limit buy", "401"),
            f"{INTERNAL}::test_a_401_at_create_sends_no_second_create",
        ),
    ),
    Mutation(
        "the restamp guard",
        "gate:Gate._check_armed",
        "if _sent(request) != shown:",
        "if False:",
        (
            f"{GATE}::test_a_restamp_that_changes_more_than_headers_is_refused_and_lets_nothing_out[method]",
            f"{GATE}::test_a_restamp_that_changes_more_than_headers_is_refused_and_lets_nothing_out[url]",
            f"{GATE}::test_a_restamp_that_changes_more_than_headers_is_refused_and_lets_nothing_out[body]",
        ),
    ),
    Mutation(
        "a 408 may have been taken",
        "refusals:is_refusal",
        "{HTTPStatus.REQUEST_TIMEOUT, HTTPStatus.CONFLICT}",
        "{HTTPStatus.CONFLICT}",
        (cell("limit buy limit buy", "408"), cell("$1 deposit (default account) deposit", "408")),
    ),
    Mutation(
        "a 409 may have been taken",
        "refusals:is_refusal",
        "{HTTPStatus.REQUEST_TIMEOUT, HTTPStatus.CONFLICT}",
        "{HTTPStatus.REQUEST_TIMEOUT}",
        (cell("limit buy limit buy", "409"), cell("$1 deposit (default account) deposit", "409")),
    ),
    Mutation(
        "a 401 never answers a step",
        "refusals:refuses_the_request",
        "{HTTPStatus.UNAUTHORIZED, HTTPStatus.TOO_MANY_REQUESTS}",
        "{HTTPStatus.TOO_MANY_REQUESTS}",
        (cell("crypto API stop-loss buy gtc stop gtc", "401"),),
    ),
    Mutation(
        "a 429 never answers a step",
        "refusals:refuses_the_request",
        "{HTTPStatus.UNAUTHORIZED, HTTPStatus.TOO_MANY_REQUESTS}",
        "{HTTPStatus.UNAUTHORIZED}",
        (
            cell("XSP buy limit XSP buy limit", "429"),
            cell("crypto API stop-loss buy gtc stop gtc", "429"),
        ),
    ),
    Mutation(
        "an order may have been taken after an approval",
        "sending:NotSent.may_have_been_taken",
        "return not sent_nothing(self.error)",
        "return False",
        (cell("limit buy limit buy", "500"),),
    ),
    Mutation(
        "only a send that never connected sent nothing",
        "refusals:sent_nothing",
        "(isinstance(exc, RequestFailedError) and unsent(exc))",
        "isinstance(exc, RequestFailedError)",
        (cell("limit buy limit buy", "timeout"),),
    ),
    Mutation(
        "a transfer may have moved money after an approval",
        "transfer_result:failed_send",
        "if isinstance(exc, RequestFailedError) and unsent(exc):",
        "if isinstance(exc, RequestFailedError):",
        (
            cell("$1 deposit (default account) deposit", "timeout"),
            cell("$1 internal transfer create", "timeout"),
        ),
    ),
    Mutation(
        "an order is listed still open from its approval",
        "orders:OrderDesk.send",
        "on_approve=lambda: self.ledger.still_open.add(step.name)",
        "on_approve=lambda: None",
        (
            cell("limit buy limit buy", "ctrl-c-at-post"),
            cell("limit buy limit buy", "lost-session"),
        ),
    ),
    Mutation(
        "a transfer possibly made is listed moved",
        "transfer_section:TransferSection._mark_moved",
        "self._desk.ledger.moved.add(step.name)",
        "pass",
        (
            cell("$1 deposit (default account) deposit", "ctrl-c-at-post"),
            cell("$1 withdrawal (default account) withdraw", "ctrl-c-at-post"),
        ),
    ),
    Mutation(
        "a bank transfer possibly made sends the owner to the history",
        "bank_link:transfer_error",
        "; {CHECK_HISTORY}",
        "",
        (cell("$1 deposit (default account) deposit", "500"),),
    ),
    Mutation(
        "an internal transfer possibly made sends the owner to the history",
        "internal_transfer:_failed",
        "; {CHECK_HISTORY}",
        "",
        (cell("$1 internal transfer create", "500"),),
    ),
    Mutation(
        "a stock limit buy's cost",
        "stock_section:StockSection._buy_figures",
        "most_limit(price, _ONE)",
        f"most_limit(price, _ONE){CENT_LESS}",
        (f"{COST}[limit buy]", f"{COST}[limit buy with trailing zeros]"),
    ),
    Mutation(
        "a stop-limit buy's cost",
        "stock_section:StockSection._buy_figures",
        "most_limit(price, _ONE)",
        f"most_limit(price, _ONE){CENT_LESS}",
        (f"{COST}[stop-limit buy]",),
    ),
    Mutation(
        "an option buy's cost",
        "option_section:OptionSection._option_figures",
        "most_option(price, _ONE, instrument.trade_value_multiplier)",
        f"most_option(price, _ONE, instrument.trade_value_multiplier){CENT_LESS}",
        (f"{COST}[equity option limit buy]", f"{COST}[XSP buy limit]"),
    ),
    Mutation(
        "an option's multiplier",
        "safeguards:most_option",
        "OPTION_MULTIPLIER if multiplier is None else multiplier",
        "OPTION_MULTIPLIER",
        (f"{SEND_CAP}[equity option limit buy over]",),
    ),
    Mutation(
        "the penny round trip buy's cost",
        "stock_section:StockSection._penny_cost",
        "most_market_buy(quote.ask, _ONE, tick)",
        f"most_market_buy(quote.ask, _ONE, tick){CENT_LESS}",
        (f"{COST}[penny round trip buy]",),
    ),
    Mutation(
        "the fractional round trip buy's cost",
        "stock_section:StockSection._fractional_cost",
        "most_by_dollar(_ONE, STOCK_QUANTITY_STEP, quote.ask)",
        "_ONE",
        (f"{COST}[fractional round trip buy]",),
    ),
    Mutation(
        "the crypto limit buy's cost",
        "crypto:CryptoSection._limit_figures",
        "most_limit(price, terms.smallest)",
        f"most_limit(price, terms.smallest){CENT_LESS}",
        (f"{COST}[crypto limit buy]",),
    ),
    Mutation(
        "the crypto round trip buy's cost",
        "crypto:CryptoSection._round_trip_cost",
        "most_crypto_by_dollar(_ONE, terms.quantity_step, quote.ask, terms.price_increment)",
        "_ONE",
        (f"{COST}[crypto round trip buy]",),
    ),
    Mutation(
        "a spread's re-price",
        "spread_prices:most_spread",
        "most_option(held,",
        "most_option(price,",
        (f"{COST}[SPX debit spread at $3.05]",),
    ),
    Mutation(
        "a fixed spread price is sent only while its re-price is at most half the bid",
        "spread_prices:_fixed_spread_price",
        "highest >= held",
        "highest >= price",
        (
            "test_final_gate_spreads.py::test_the_off_tick_steps_price_is_3_03_off_every_tick_while_3_10_is_far_enough[a-cent-short-of-the-re-price]",
            "test_final_gate_order_answers.py::test_the_schedule_price_is_three_oh_five_re_priced_at_most_half_the_spreads_bid[half-the-bid-under-the-re-priced-price]",
        ),
    ),
    Mutation(
        "the official API limit buy's cost",
        "crypto_trading_api:CryptoTradingApiSection._limit_figures",
        "most = most_limit(price, smallest)",
        f"most = most_limit(price, smallest){CENT_LESS}",
        (f"{COST}[limit 1]",),
    ),
    Mutation(
        "the official API stop-loss buy's cost at its stop",
        "crypto_trading_api:CryptoTradingApiSection._stop_figures",
        "most_limit(stop, smallest)",
        f"most_limit(stop, smallest){CENT_LESS}",
        (f"{COST}[stop gtc]",),
    ),
    Mutation(
        "a resting order is far from the market",
        "orders:OrderDesk.check_far",
        "if refusal is not None:",
        "if False:",
        (
            f"{NEAR}[limit buy]",
            f"{NEAR}[equity option limit buy]",
            f"{NEAR}[XSP debit spread]",
            f"{NEAR}[crypto limit buy]",
            PRODUCT_NEAR,
        ),
    ),
    Mutation(
        "a stock order checks its distance from the market",
        "stock_section:StockSection._far_price",
        "self._desk.check_far(side, price, quote)",
        "None",
        (f"{NEAR}[limit buy]", f"{NEAR}[limit sell]"),
    ),
    Mutation(
        "an option order checks its distance from the market",
        "option_section:OptionSection._option_figures",
        "self._desk.check_far(side, price, quote)",
        "None",
        (f"{NEAR}[equity option limit buy]", f"{NEAR}[XSP buy limit]"),
    ),
    Mutation(
        "a spread checks its distance from the market",
        "spread_section:SpreadSection._figures",
        "self._desk.check_far(PriceSide.BELOW, price, quote)",
        "None",
        (
            f"{NEAR}[XSP debit spread]",
            f"{NEAR}[SPX debit spread at $3.05]",
        ),
    ),
    Mutation(
        "a crypto order checks its distance from the market",
        "crypto:CryptoSection._far_price",
        "self._desk.check_far(PriceSide.BELOW, price, quote)",
        "None",
        (f"{NEAR}[crypto limit buy]",),
    ),
    Mutation(
        "a product order checks its distance from the market",
        "product_section:ProductSection._figures",
        "self._desk.check_far(PriceSide.BELOW, price, quote)",
        "None",
        (PRODUCT_NEAR,),
    ),
    Mutation(
        "an official API order is far from the market",
        "crypto_trading_api:CryptoTradingApiSection._far",
        "refusal = far_enough(side, price, quote)",
        "refusal = None",
        (f"{NEAR}[limit 1]", f"{NEAR}[stop gtc]", f"{NEAR}[raw v2 limit]"),
    ),
    Mutation(
        "settled cash covers a buy",
        "safeguards:covers",
        "most <= settled",
        f"most <= settled{CENT_MORE}",
        (
            f"{COST}[limit buy]",
            f"{INTERNAL}::test_the_settled_dollar_check_holds_at_its_boundary[a-cent-short]",
        ),
    ),
    Mutation(
        "the official API's buying power covers a buy",
        "crypto_trading_api:CryptoTradingApiSection._read_and_mask_account_covering",
        "covers(most, account.buying_power)",
        f"covers(most{CENT_LESS}, account.buying_power)",
        (f"{COST}[limit 1]", f"{COST}[stop gtc]", f"{COST}[raw v2 limit]"),
    ),
    Mutation(
        "a withdrawal's settled cash",
        "withdrawal:withdrawable",
        "settled >= WITHDRAWAL_AMOUNT",
        f"settled >= WITHDRAWAL_AMOUNT{CENT_LESS}",
        (
            "test_final_gate_withdrawal.py::test_withdrawable_needs_both_cash_figures_to_cover_a_dollar",
        ),
    ),
    Mutation(
        "the internal transfer's settled dollar",
        "internal_transfer:run_internal_transfer",
        "context.cash_short(AMOUNT)",
        f"context.cash_short(AMOUNT{CENT_LESS})",
        (f"{INTERNAL}::test_the_settled_dollar_check_holds_at_its_boundary[a-cent-short]",),
    ),
    Mutation(
        "the far call's cap at its pick",
        "picks:far_call",
        "trade_value_multiplier) <= COST_CAP",
        f"trade_value_multiplier) <= COST_CAP{CENT_MORE}",
        (
            f"{PICKS}::test_far_call_allows_only_an_out_of_the_money_call_within_the_bid_floor_and_cost_cap[cost-a-cent-over-the-cap]",
        ),
    ),
    Mutation(
        "the on-tick control's cap at its pick",
        "picks:off_tick_pair",
        "cost <= COST_CAP",
        f"cost <= COST_CAP{CENT_MORE}",
        (f"{PICKS}::test_the_off_tick_pair_holds_its_cost_cap_to_the_cent[a-cent-over]",),
    ),
    Mutation(
        "the $3.05 and off-tick spreads' cap at their pick",
        "picks:schedule_price",
        "most <= SCHEDULE_COST_CAP",
        f"most <= SCHEDULE_COST_CAP{CENT_MORE}",
        (f"{PICKS}::test_the_schedule_price_is_refused_over_its_cost_cap[under-a-cent-over]",),
    ),
    Mutation(
        "an option buy's cap at its send",
        "option_section:OptionSection._option_figures",
        "if most > COST_CAP:",
        f"if most > COST_CAP{CENT_MORE}:",
        (f"{SEND_CAP}[equity option limit buy over]", f"{SEND_CAP}[XSP buy limit over]"),
    ),
    Mutation(
        "a spread's cap at its send",
        "spread_section:SpreadSection._figures",
        "if most > rule.cap:",
        f"if most > rule.cap{CENT_MORE}:",
        (
            f"{SEND_CAP}[XSP debit spread over]",
            f"{SEND_CAP}[SPX debit spread on the tick over]",
            f"{SEND_CAP}[SPX debit spread at $3.05 over]",
        ),
    ),
    Mutation(
        "a product order's cap at its send",
        "product_section:ProductSection._figures",
        "if most > COST_CAP:",
        # A cent, from the cap's own Decimal: the module imports no Decimal of its own
        "if most > COST_CAP + COST_CAP / 10000:",
        (
            "test_final_gate_products.py::test_a_product_order_is_capped_at_100_dollars_at_its_send[a-cent-over]",
        ),
    ),
    Mutation(
        "the internal transfer leaves only an individual gate account",
        "internal_transfer:second_account",
        "if gate is None or gate.brokerage_account_type != INDIVIDUAL:",
        "if gate is None:",
        (f"{INTERNAL}::test_a_gate_account_not_shown_individual_sends_to_no_account[joint]",),
    ),
    Mutation(
        "the internal transfer goes only to a single default",
        "internal_transfer:second_account",
        "defaults[0] if len(defaults) == 1 else None",
        "defaults[0] if defaults else None",
        (f"{INTERNAL}::test_without_a_single_default_no_account_receives_it[two]",),
    ),
    Mutation(
        "the internal transfer never goes to the gate account",
        "internal_transfer:second_account",
        "if number == gate_number:",
        "if False:",
        (
            f"{INTERNAL}::test_a_default_that_doesnt_qualify_sends_to_no_other_account[the-default-is-the-gate]",
        ),
    ),
    Mutation(
        "the internal transfer goes only to an individual default",
        "internal_transfer:second_account",
        "if default.brokerage_account_type != INDIVIDUAL:",
        "if False:",
        (f"{INTERNAL}::test_a_default_that_doesnt_qualify_sends_to_no_other_account[joint]",),
    ),
    Mutation(
        "the internal transfer never goes to a deactivated default",
        "internal_transfer:second_account",
        "if default.deactivated is True:",
        "if False:",
        (f"{INTERNAL}::test_a_default_that_doesnt_qualify_sends_to_no_other_account[deactivated]",),
    ),
    Mutation(
        "the internal transfer's record names its two accounts",
        "internal_transfer:_mismatch",
        "if record.originating_account_id != sender or record.receiving_account_id != receiver:",
        "if False:",
        (
            f"{INTERNAL}::test_a_record_not_naming_the_gate_then_the_second_account_stops_the_run[another-receiver]",
            f"{INTERNAL}::test_a_record_not_naming_the_gate_then_the_second_account_stops_the_run[another-sender]",
            f"{INTERNAL}::test_a_record_not_naming_the_gate_then_the_second_account_stops_the_run[another-receiver-and-another-amount]",
            f"{INTERNAL}::test_a_record_not_naming_the_gate_then_the_second_account_stops_the_run[swapped]",
            f"{INTERNAL}::test_a_record_not_naming_the_gate_then_the_second_account_stops_the_run[a-receiver-whose-number-extends-the-seconds]",
            f"{INTERNAL}::test_a_record_not_naming_the_gate_then_the_second_account_stops_the_run[no-account-ids]",
        ),
    ),
    Mutation(
        "the internal transfer's record shows its dollar",
        "internal_transfer:_mismatch",
        "if record.amount != AMOUNT:",
        "if False:",
        (
            f"{INTERNAL}::test_a_record_whose_amount_isnt_the_dollar_sent_stops_the_run[more]",
            f"{INTERNAL}::test_a_record_whose_amount_isnt_the_dollar_sent_stops_the_run[less]",
            f"{INTERNAL}::test_a_record_whose_amount_isnt_the_dollar_sent_stops_the_run[absent]",
        ),
    ),
    Mutation(
        "the no crypto account check sends nothing",
        "crypto:CryptoSection._no_crypto_account_check",
        "with self._gate.refusing():",
        "with self._gate.armed(screen):",
        (
            "test_final_gate_crypto.py::test_a_90_check_that_sends_or_raises_anything_else_stops_with_nothing_sent[sends-its-post]",
        ),
    ),
    Mutation(
        "the off-tick spread sends nothing",
        "spread_section:SpreadSection._refused",
        "with self._gate.refusing():",
        "with self._gate.armed(screen):",
        (
            "test_final_gate_spreads.py::test_an_off_tick_spread_the_library_doesnt_refuse_on_its_tick_stops_with_nothing_sent[the-library-sends-it]",
        ),
    ),
    Mutation(
        "only the library's ValueError naming the multi-leg tick is its refusal",
        "spreads:library_refused",
        "type(exc) is ValueError",
        "isinstance(exc, ValueError)",
        (
            "test_final_gate_spreads.py::test_only_the_librarys_value_error_naming_the_multi_leg_tick_is_its_refusal[a-subclass]",
        ),
    ),
    Mutation(
        "the library's refusal names the multi-leg tick",
        "spreads:library_refused",
        "and MULTILEG_REASON in str(exc)",
        "",
        (
            "test_final_gate_spreads.py::test_only_the_librarys_value_error_naming_the_multi_leg_tick_is_its_refusal[another-value]",
            "test_final_gate_spreads.py::test_an_off_tick_spread_the_library_doesnt_refuse_on_its_tick_stops_with_nothing_sent[another-refusal]",
        ),
    ),
    Mutation(
        "a watchlist rename writes once",
        "watchlists:WatchlistSection._rename",
        "lambda: self._client.rename_watchlist(self._name, self._renamed)",
        "lambda: [self._client.rename_watchlist(self._name, self._renamed) for _ in 'ab'][-1]",
        (f"{NO_MONEY}[watchlist rename]",),
    ),
    Mutation(
        "a price is far enough from the market",
        "safeguards:far_enough",
        "return None if far else TOO_NEAR",
        "return None",
        (f"{NEAR}[limit buy]", f"{NEAR}[stop-loss sell]"),
    ),
    Mutation(
        "the far bound below the market is half the bid",
        "safeguards:far_bound",
        "product(quote.bid, _HALF)",
        "quote.bid",
        (
            f"{NEAR}[limit buy]",
            f"{NEAR}[equity option limit buy]",
            f"{NEAR}[crypto limit buy]",
            PRODUCT_NEAR,
        ),
    ),
    Mutation(
        "the far bound above the market is one and a half times the ask",
        "safeguards:far_bound",
        "product(quote.ask, _ONE_AND_A_HALF)",
        "quote.ask",
        (
            f"{NEAR}[limit sell]",
            f"{NEAR}[stop-limit buy]",
            f"{NEAR}[XSP stop-limit buy]",
            f"{NEAR}[stop gtc]",
        ),
    ),
    Mutation(
        "settled cash leaves out unsettled funds",
        "safeguards:settled_cash",
        "return account.cash - account.unsettled_funds",
        "return account.cash",
        (
            "test_final_gate_safeguards.py::test_settled_cash_is_cash_less_unsettled_funds",
            "test_final_gate_run.py::test_a_buy_settled_cash_doesnt_cover_is_skipped_and_its_round_trip_sell_with_it[short-once-unsettled]",
        ),
    ),
    Mutation(
        "the day trades count both kinds",
        "safeguards:day_trade_count",
        "return len(history.equity_day_trades) + len(history.option_day_trades)",
        "return len(history.equity_day_trades)",
        (
            "test_final_gate_run.py::test_the_day_trade_plan_holds_the_later_round_trip_first_on_margin_only[margin-2]",
        ),
    ),
    Mutation(
        "a margin account's round trips leave its day trades room",
        "safeguards:stock_round_trips_allowed",
        "_MARGIN_DAY_TRADE_LIMIT - count",
        "_MARGIN_DAY_TRADE_LIMIT",
        (
            "test_final_gate_outcomes.py::test_a_held_round_trip_counts_as_skipped",
            "test_final_gate_run.py::test_the_day_trade_plan_holds_the_later_round_trip_first_on_margin_only[margin-2]",
        ),
    ),
    Mutation(
        "a session is open only between its hours",
        "safeguards:session_open",
        "return opens <= datetime.datetime.fromtimestamp(now, datetime.UTC) < closes",
        "return True",
        (
            "test_final_gate_run.py::test_a_step_outside_its_session_is_skipped_with_its_round_trip_sell[after-hours]",
        ),
    ),
    Mutation(
        "a market closed today opens no session",
        "safeguards:session_open",
        "if hours is None or hours.is_open is not True:",
        "if hours is None:",
        (
            "test_final_gate_run.py::test_a_step_outside_its_session_is_skipped_with_its_round_trip_sell[closed-today]",
        ),
    ),
    Mutation(
        "a sell takes no halted position",
        "safeguards:fitting_positions",
        "and held.instrument_is_halted is not True",
        "",
        (
            "test_final_gate_run.py::test_each_sell_passes_over_a_first_position_it_doesnt_keep_and_sells_the_next[halted]",
        ),
    ),
    Mutation(
        "a sell takes a whole available share",
        "safeguards:fitting_positions",
        "available >= 1",
        "available > 0",
        (
            "test_final_gate_run.py::test_no_held_position_that_fits_skips_each_resting_sell_and_the_tax_lot_sell[fractional-only]",
        ),
    ),
    Mutation(
        "a sell takes only a tradable stock",
        "safeguards:tradable_stock",
        " and found.tradability == TRADABLE",
        "",
        (
            "test_final_gate_run.py::test_each_sell_passes_over_a_first_position_it_doesnt_keep_and_sells_the_next[untradable]",
        ),
    ),
    Mutation(
        "a tax lot fits the shares available",
        "safeguards:fitting_lot",
        "0 < quantity <= available",
        "0 < quantity",
        (
            "test_final_gate_run.py::test_the_tax_lot_sell_without_an_open_lot_that_fits_is_skipped_with_nothing_sent[lot-above-the-shares-available]",
        ),
    ),
    Mutation(
        "a tax lot's quantity available is whole",
        "safeguards:fitting_lot",
        "and quantity == quantity.to_integral_value()",
        "",
        (
            "test_final_gate_run.py::test_the_tax_lot_sell_without_an_open_lot_that_fits_is_skipped_with_nothing_sent[lot-fractional]",
        ),
    ),
    Mutation(
        "a tax lot is selectable",
        "safeguards:fitting_lot",
        "candidate.is_selectable is True",
        "True",
        (
            "test_final_gate_run.py::test_the_tax_lot_sell_without_an_open_lot_that_fits_is_skipped_with_nothing_sent[lot-not-selectable]",
        ),
    ),
    Mutation(
        "a partial fill reads as filled",
        "safeguards:order_state",
        "if filled_quantity is not None and filled_quantity > 0:",
        "if False:",
        (
            "test_final_gate_outcomes.py::test_a_resting_order_is_reread_before_its_cancel_and_a_fill_is_an_unfinished_round_trip[partly-filled]",
        ),
    ),
    Mutation(
        "an order id the run checked is present",
        "safeguards:required_id",
        "if not value:",
        "if False:",
        ("test_final_gate_safeguards.py::test_an_order_id_the_run_checked_must_be_there[None]",),
    ),
    Mutation(
        "a window counts as approved only once approved",
        "gate:window_approved",
        "window is not None and window.approved is not None",
        "window is not None",
        (
            "test_final_gate_deposit.py::test_a_deposit_that_fails_before_its_approval_reads_not_sent",
            "test_final_gate_crypto_trading_api.py::test_a_restamp_that_fails_sends_nothing_and_lists_nothing_open",
        ),
    ),
    Mutation(
        "a token request other than the refresh is refused",
        "gate:Gate.check",
        "if _is_token_request(request):",
        "if False:",
        (
            f"{GATE}::test_a_token_request_that_is_not_a_refresh_is_refused_unshown_in_every_window[armed-password]",
        ),
    ),
    Mutation(
        "only the refresh grant passes the gate unasked",
        "gate:_is_refresh",
        '.get("grant_type") == "refresh_token"',
        " is not None",
        (f"{GATE}::test_a_token_request_that_is_not_a_refresh_is_refused_disarmed[password]",),
    ),
    Mutation(
        "a cancel passes only for the order this run placed",
        "gate:_is_cancel_of",
        'request.url.path.endswith(f"/{order_id}/cancel/")',
        'request.url.path.endswith("/cancel/")',
        (
            f"{GATE}::test_cancelling_refuses_any_other_orders_cancel[another-id]",
            "test_final_gate_products.py::test_a_stray_cancel_of_another_order_is_refused_and_stops_with_the_order_open",
        ),
    ),
    Mutation(
        "a cancel window needs an order id",
        "gate:Gate.cancelling",
        "if not order_id:",
        "if False:",
        (f"{GATE}::test_a_cancel_window_for_an_empty_id_does_not_open",),
    ),
    Mutation(
        "a gate window opens only when none is open",
        "gate:Gate._open",
        "if self._window is not None:",
        "if False:",
        (f"{GATE}::test_a_window_inside_another_raises[armed]",),
    ),
    Mutation(
        "a bank link is verified",
        "bank_link:usable_link",
        " and link.verified is True",
        "",
        (
            "test_final_gate_deposit.py::test_without_a_single_usable_link_the_deposit_is_skipped_with_nothing_sent[unverified]",
        ),
    ),
    Mutation(
        "a bank transfer needs a single usable link",
        "bank_link:usable_link",
        "if len(usable) == 1",
        "if usable",
        (
            "test_final_gate_deposit.py::test_without_a_single_usable_link_the_deposit_is_skipped_with_nothing_sent[two-usable]",
        ),
    ),
    Mutation(
        "spreads need a margin account",
        "spread_section:spreads_allowed",
        'account_type == "margin" and ',
        "",
        (
            "test_final_gate_spreads.py::test_below_margin_level_3_no_spread_is_sent_and_each_keeps_the_tag[cash-level-3]",
        ),
    ),
    Mutation(
        "spreads need options level 3",
        "spread_section:spreads_allowed",
        " and level == OPTION_LEVEL_3",
        "",
        (
            "test_final_gate_spreads.py::test_below_margin_level_3_no_spread_is_sent_and_each_keeps_the_tag[margin-level-2]",
            "test_final_gate_spreads.py::test_below_margin_level_3_no_spread_is_sent_and_each_keeps_the_tag[margin-no-level]",
            "test_final_gate_spreads.py::test_below_margin_level_3_no_spread_is_sent_and_each_keeps_the_tag[margin-misspelled]",
        ),
    ),
    Mutation(
        "only the token URL takes a refresh grant unasked",
        "gate:_is_refresh",
        'if request.method != "POST" or str(request.url) != TOKEN_URL:',
        'if request.method != "POST":',
        (
            "test_final_gate_gate.py::test_a_refresh_grant_sent_anywhere_but_the_token_url_is_refused_disarmed[an-order]",
            "test_final_gate_gate.py::test_a_refresh_grant_sent_anywhere_but_the_token_url_is_refused_disarmed[a-transfer]",
        ),
    ),
    Mutation(
        "a 3xx answer may have been taken",
        "refusals:is_refusal",
        "HTTPStatus.BAD_REQUEST <= status",
        "0 <= status",
        (
            "test_final_gate_safeguards.py::test_only_a_4xx_but_408_and_409_shows_a_write_changed_nothing[a-redirect-left-unfollowed]",
        ),
    ),
    Mutation(
        "the run's input is a terminal",
        "orders:OrderDesk.check_terminal",
        "if not self._stdin.isatty():",
        "if False:",
        (
            "test_final_gate_deposit.py::test_input_that_isnt_a_terminal_stops_before_the_deposits_screen",
            "test_final_gate_crypto.py::test_input_that_isnt_a_terminal_stops_before_90s_screen",
        ),
    ),
    Mutation(
        "a filled round trip buy is listed unfinished",
        "orders:OrderDesk.round_trip",
        "self.ledger.unfinished.add(step.name)",
        "pass",
        (
            f"{MATRIX}::test_a_buy_filled_with_no_quantity_stops_with_its_round_trip_unfinished[penny round trip]",
        ),
    ),
    Mutation(
        "an order waits for its market session",
        "orders:OrderDesk.check_session",
        "if not session_open(hours, step.session, self._clock.now()):",
        "if False:",
        (
            "test_final_gate_run.py::test_a_step_outside_its_session_is_skipped_with_its_round_trip_sell[after-hours]",
        ),
    ),
    Mutation(
        "a buy skips when settled cash is short",
        "orders:OrderDesk.check_cash",
        "if short is not None:",
        "if False:",
        (f"{COST}[limit buy]",),
    ),
    Mutation(
        "settled cash is read before a buy",
        "orders:cash_short_of",
        "return None if covers(most, settled) else CASH_SHORT",
        "return None",
        (
            f"{INTERNAL}::test_the_settled_dollar_check_holds_at_its_boundary[a-cent-short]",
            "test_final_gate_crypto.py::test_a_90_check_refused_by_a_safeguard_is_skipped_unscreened_and_parks_the_orders[cash-short]",
        ),
    ),
    Mutation(
        "the internal transfer's settled-cash read is checked",
        "orders:OrderDesk.cash_short",
        "return cash_short_of(most, attempt(self._gate_account, lambda _exc: None))",
        "return None",
        (f"{INTERNAL}::test_the_settled_dollar_check_holds_at_its_boundary[a-cent-short]",),
    ),
    Mutation(
        "a buy waits only while held cash is above its record",
        "orders:held_back",
        "return held is not None and held > before",
        "return held is not None",
        (f"{HOLDS}::test_no_record_means_no_extra_read_and_no_line[none-held]",),
    ),
    Mutation(
        "a buy's cash check clears the held-cash record once the account is read",
        "orders:OrderDesk.check_cash",
        "before, self._held_before = self._held_before, None",
        "before = self._held_before",
        (f"{HOLDS}::test_the_record_is_cleared_after_release",),
    ),
    Mutation(
        "a buy's failed first read keeps the held-cash record for the next buy",
        "orders:OrderDesk.check_cash",
        "    if account is not None:\n        before, self._held_before = self._held_before, None\n",
        "    before, self._held_before = self._held_before, None\n    if account is not None:\n",
        (f"{HOLDS}::test_a_failed_first_read_keeps_the_record_for_the_next_buy",),
    ),
    Mutation(
        "a buy's cash check waits for held cash above its record",
        "orders:OrderDesk.check_cash",
        "account = self._await_release(account, before)",
        "pass",
        (f"{HOLDS}::test_a_buy_after_a_cancelled_order_waits_until_held_cash_falls_back",),
    ),
    Mutation(
        "a buy that waited still takes its cash check",
        "orders:OrderDesk.check_cash",
        "account = self._await_release(account, before)",
        "self._await_release(account, before); return",
        (f"{HOLDS}::test_a_short_account_at_the_bound_still_skips_as_settled_cash_short",),
    ),
    Mutation(
        "a buy's cash check keeps its read's held cash to record",
        "orders:OrderDesk.check_cash",
        "self._held_candidate = account.cash_held_for_orders",
        "self._held_candidate = None",
        (f"{HOLDS}::test_a_buy_after_a_cancelled_order_waits_until_held_cash_falls_back",),
    ),
    Mutation(
        "the held-cash wait re-reads the account",
        "orders:OrderDesk._await_release",
        'account = self.skip_unless_read(self._gate_account, "gate account")',
        "account = account",
        (f"{HOLDS}::test_a_buy_after_a_cancelled_order_waits_until_held_cash_falls_back",),
    ),
    Mutation(
        "the held-cash wait is bounded",
        "orders:OrderDesk._await_release",
        "while self._clock.now() < deadline:",
        "while True:",
        (f"{HOLDS}::test_the_bound_passed_writes_the_line_and_the_step_goes_on",),
    ),
    Mutation(
        "a buy the run sends and cancels records its held cash",
        "orders:OrderDesk.send",
        "self._held_before = candidate",
        "self._held_before = None",
        (f"{HOLDS}::test_a_buy_after_a_cancelled_order_waits_until_held_cash_falls_back",),
    ),
    Mutation(
        "a buy refused or declined at its send records no held cash",
        "orders:OrderDesk.send",
        "    if not isinstance(sent, NotSent):\n",
        "    self._held_before = candidate\n    if not isinstance(sent, NotSent):\n",
        (
            f"{HOLDS}::test_the_record_is_taken_where_send_returns_an_order[a-400]",
            f"{HOLDS}::test_the_record_is_taken_where_send_returns_an_order[declined]",
        ),
    ),
    Mutation(
        "a round trip records no held cash",
        "orders:OrderDesk.send",
        " and screen.ending is not Ending.NO_CANCEL",
        "",
        (f"{HOLDS}::test_a_round_trip_records_nothing",),
    ),
    Mutation(
        "a sell leaves the held-cash record as it is",
        "orders:OrderDesk.send",
        "screen.most_cost is not None and ",
        "",
        (f"{HOLDS}::test_a_sell_between_keeps_the_record",),
    ),
    Mutation(
        "the XSP orders wait for no round trip unfinished",
        "orders:OrderDesk.check_none_open",
        "if self.ledger.still_open or self.ledger.unfinished:",
        "if self.ledger.still_open:",
        ("test_final_gate_run.py::test_the_xsp_buy_isnt_placed_with_a_bought_quantity_unsold",),
    ),
    Mutation(
        "a refusal answers a spread only by its reason",
        "orders:refusal_ending",
        "takes and refuses_the_request(exc)",
        "refuses_the_request(exc)",
        (cell("XSP debit spread XSP debit spread", "400"),),
    ),
    Mutation(
        "a spread's refusal answers only when it names the tick",
        "spreads:refusal_answers",
        "return TICK_REASON in reason_text(exc.body).casefold()",
        "return True",
        (cell("SPX debit spread at $3.05 SPX debit spread at $3.05", "400"),),
    ),
    Mutation(
        "the official API orders need their keys",
        "crypto_trading_api:CryptoTradingApiSection._check_keys",
        "if self._unloaded is not None:",
        "if False:",
        (
            "test_final_gate_crypto_trading_api.py::test_without_a_key_file_every_step_skips_and_the_section_fails_the_run",
        ),
    ),
    Mutation(
        "an official API order is open when placed",
        "crypto_trading_api:CryptoTradingApiSection._check_open",
        "if state != _OPEN:",
        "if False:",
        (
            "test_final_gate_crypto_trading_api.py::test_an_order_answered_in_a_state_other_than_open_stops_listing_what_it_leaves[pending]",
            "test_final_gate_crypto_trading_api.py::test_an_order_answered_in_a_state_other_than_open_stops_listing_what_it_leaves[filled]",
        ),
    ),
    Mutation(
        "a watchlist step needs the list made",
        "watchlists:WatchlistSection._check_made",
        "if not self._names:",
        "if False:",
        ("test_final_gate_watchlists.py::test_a_declined_create_sends_nothing_and_skips_the_rest",),
    ),
    Mutation(
        "a watchlist step needs the list alone by its name",
        "watchlists:WatchlistSection._check_alone",
        "if self._shared:",
        "if False:",
        (
            "test_final_gate_watchlists.py::test_an_accepted_duplicate_leaves_both_lists_for_the_owner_and_skips_the_rest",
        ),
    ),
    Mutation(
        "a transfer stays listed moved after a lost session",
        "transfer_section:TransferSection._end",
        "if not isinstance(transferred.then, NeedsFullLogin):",
        "if True:",
        (
            f"{INTERNAL}::test_a_full_login_needed_stops_the_run_with_the_setup_message[at-the-read-back]",
        ),
    ),
    Mutation(
        "a transfer refused at its own request isn't listed moved",
        "transfer_section:TransferSection._transfer",
        "self._unmark_moved(step)",
        "None",
        (cell("$1 deposit (default account) deposit", "lost-session"),),
    ),
    Mutation(
        "the gate account is the one named, or the single default",
        "run:_Run._gate_account",
        "if len(found) != 1:",
        "if not found:",
        ("test_final_gate_run.py::test_no_single_gate_account_stops_before_any_order[two]",),
    ),
    Mutation(
        "nothing is sent before the confirmation is approved",
        "run:_Run._confirm",
        "if not approved:",
        "if False:",
        (
            "test_final_gate_confirmation.py::test_any_answer_but_approve_stops_the_run_with_nothing_sent[no]",
        ),
    ),
    Mutation(
        "the internal transfers left today are counted",
        "run:_Run._check_internal_left",
        ">= INTERNAL_TRANSFERS_A_DAY",
        "> INTERNAL_TRANSFERS_A_DAY",
        (f"{INTERNAL}::test_with_ten_internal_transfers_today_the_run_stops_at_the_account_reads",),
    ),
    Mutation(
        "an unread transfer history stops a run with a second account",
        "run:_Run._check_internal_left",
        "raise Stop(ACCOUNT_READS.name, error_kind(history.error))",
        "return",
        (f"{INTERNAL}::test_a_failed_transfer_history_read_stops_the_run_at_the_account_reads",),
    ),
    Mutation(
        "a limit buy's cost is its price times its quantity",
        "safeguards:most_limit",
        "return product(price, quantity)",
        "return price",
        (f"{COST}[crypto limit buy]", f"{COST}[limit 1]"),
    ),
    Mutation(
        "a market buy's cost is at its collar",
        "safeguards:most_market_buy",
        'shape_price(ask, "up", tick=tick)',
        "ask",
        ("test_final_gate_safeguards.py::test_most_market_buy_is_the_collar_times_the_quantity",),
    ),
    Mutation(
        "a by-dollar buy's cost adds a quantity step at the ask",
        "safeguards:most_by_dollar",
        "return amount + step * ask",
        "return amount",
        (
            f"{COST}[fractional round trip buy]",
            "test_final_gate_safeguards.py::test_most_by_dollar_adds_one_step_at_the_ask",
        ),
    ),
    Mutation(
        "a crypto by-dollar buy's cost is at its collared price",
        "safeguards:most_crypto_by_dollar",
        'collared_price("buy", ask, increment)',
        "ask",
        (
            f"{COST}[crypto round trip buy]",
            "test_final_gate_safeguards.py::test_most_crypto_by_dollar_is_the_quantity_at_the_collared_ask",
            "test_final_gate_crypto.py::test_with_a_crypto_account_the_crypto_orders_rest_and_round_trip",
        ),
    ),
    Mutation(
        "a stop is followed by what it leaves",
        "output:stop_lines",
        ", *closing_lines(still_open, unfinished, moved=moved)",
        "",
        (
            cell("limit buy limit buy", "500"),
            "test_final_gate_crypto.py::test_a_gateway_error_on_a_crypto_order_stops_with_the_order_listed_still_open[crypto limit buy-502]",
        ),
    ),
    Mutation(
        "the closing lines list what may be open",
        "output:closing_lines",
        "if still_open:",
        "if False:",
        (
            cell("limit buy limit buy", "500"),
            "test_final_gate_crypto.py::test_a_gateway_error_on_a_crypto_order_stops_with_the_order_listed_still_open[crypto limit buy-502]",
        ),
    ),
    Mutation(
        "the closing lines list what money may have moved",
        "output:closing_lines",
        "if moved:",
        "if False:",
        (
            cell("$1 deposit (default account) deposit", "ctrl-c-at-post"),
            "test_final_gate_internal_transfer.py::test_a_ctrl_c_once_the_transfer_is_approved_says_money_may_have_moved",
        ),
    ),
    Mutation(
        "the closing lines list each round trip unfinished",
        "output:closing_lines",
        "if unfinished:",
        "if False:",
        (
            "test_final_gate_crypto.py::test_a_crypto_limit_buy_that_fills_stops_and_lists_it",
            "test_final_gate_crypto_trading_api.py::test_an_order_answered_in_a_state_other_than_open_stops_listing_what_it_leaves[filled]",
        ),
    ),
    Mutation(
        "a failure after an approval keeps the order listed",
        "orders:OrderDesk.record_failure",
        "if possibly_open:",
        "if False:",
        (cell("limit buy limit buy", "500"), cell("limit buy limit buy", "timeout")),
    ),
    Mutation(
        "a fill found in a read is a round trip unfinished",
        "orders:OrderDesk.record_surprise",
        "if state in FILLED_STATES:",
        "if False:",
        (
            "test_final_gate_crypto.py::test_a_crypto_limit_buy_that_fills_stops_and_lists_it",
            "test_final_gate_outcomes.py::test_a_resting_order_is_reread_before_its_cancel_and_a_fill_is_an_unfinished_round_trip[filled]",
            "test_final_gate_outcomes.py::test_a_resting_order_is_reread_before_its_cancel_and_a_fill_is_an_unfinished_round_trip[partly-filled]",
        ),
    ),
    Mutation(
        "an order is read again before its cancel",
        "orders:OrderDesk.cancel_read",
        "if current is not OrderState.OPEN:",
        "if False:",
        (
            "test_final_gate_outcomes.py::test_a_resting_order_is_reread_before_its_cancel_and_a_fill_is_an_unfinished_round_trip[filled]",
            "test_final_gate_outcomes.py::test_a_resting_order_is_reread_before_its_cancel_and_a_fill_is_an_unfinished_round_trip[partly-filled]",
            "test_final_gate_outcomes.py::test_a_resting_order_is_reread_before_its_cancel_and_a_fill_is_an_unfinished_round_trip[cancelled]",
            "test_final_gate_products.py::test_a_product_fill_stops_the_run[filled in its first read]",
            "test_final_gate_spreads.py::test_an_xsp_orders_rejection_before_its_cancel_stops_naming_the_word",
        ),
    ),
    Mutation(
        "a failed cancel keeps the order listed",
        "orders:OrderDesk.send_cancel",
        "possibly_open=True",
        "possibly_open=False",
        (cell("limit buy limit buy", "cancel-500"), cell("limit sell limit sell", "cancel-500")),
    ),
    Mutation(
        "an internal transfer's pre_create stop reads as create not sent only with no note",
        "internal_transfer:failed_transfer",
        '        and not getattr(exc, "__notes__", None)\n',
        "",
        (
            cell("$1 internal transfer pre_create", "unreadable"),
            "test_final_gate_internal_transfer.py::test_a_failed_internal_transfer_send_is_classified_by_the_shared_rule_and_pre_create[pre-create-answer-noted]",
        ),
    ),
    Mutation(
        "an internal transfer's pre_create stop is read by its URL",
        "internal_transfer:failed_transfer",
        "and exc.url.endswith(PRE_CREATE_PATH)",
        "and True",
        (
            "test_final_gate_internal_transfer.py::test_any_other_failure_after_an_approval_is_unconfirmed_and_shows_no_value[a-2xx-without-a-transfer-id]",
        ),
    ),
    Mutation(
        "a record names an account only by an account URL the library reads",
        "bank_link:account_outcome",
        "isinstance(url, str) and account_url_segment(url) is not None",
        "isinstance(url, str)",
        (
            "test_final_gate_withdrawal.py::test_a_withdrawal_whose_account_isnt_shown_fails_the_step_and_the_run[unknown-forms]",
            "test_final_gate_withdrawal.py::test_a_records_account_is_worded_by_the_librarys_rule[url-not-an-accounts]",
        ),
    ),
    Mutation(
        "a transfer with an unreadable date counts toward today",
        "transfer_day:in_window",
        "return True",
        "return False",
        (
            "test_final_gate_confirmation.py::test_a_dollar_transfer_without_a_readable_time_counts_as_todays[None]",
            "test_final_gate_confirmation.py::test_a_record_falls_in_the_runs_day_by_its_creation_time[absent-counts]",
            "test_final_gate_confirmation.py::test_a_record_falls_in_the_runs_day_by_its_creation_time[unreadable-counts]",
        ),
    ),
    Mutation(
        "a transfer counts toward today only within today",
        "transfer_day:in_window",
        "window.start <= moment < window.end",
        "window.start <= moment",
        (
            "test_final_gate_confirmation.py::test_a_record_falls_in_the_runs_day_by_its_creation_time[the-next-day-at-05z]",
        ),
    ),
    Mutation(
        "only internal transfers count toward the daily stop",
        "transfer_day:internal_in",
        "record.transfer_type == INTERNAL",
        'record.transfer_type == "none"',
        (
            "test_final_gate_confirmation.py::test_todays_dollar_internal_transfers_follow_the_bank_ones_named_by_their_labels",
            "test_final_gate_internal_transfer.py::test_with_ten_internal_transfers_today_the_run_stops_at_the_account_reads",
            "test_final_gate_internal_transfer.py::test_yesterdays_and_other_transfers_dont_count",
            "test_final_gate_internal_transfer.py::test_the_confirmation_lists_todays_dollar_internal_transfer_by_its_labels",
        ),
    ),
    Mutation(
        "today's internal transfers are counted",
        "transfer_day:internal_today",
        "return sum(1 for _ in internal_in(records, window))",
        "return 0",
        (
            "test_final_gate_internal_transfer.py::test_with_ten_internal_transfers_today_the_run_stops_at_the_account_reads",
        ),
    ),
    Mutation(
        "every request of a guarded handler passes the gate",
        "gate:Gate.guard",
        "self.check(request)",
        "None",
        (
            cell("limit buy limit buy", "declined"),
            "test_final_gate_crypto.py::test_a_90_check_that_sends_or_raises_anything_else_stops_with_nothing_sent[sends-its-post]",
        ),
    ),
    Mutation(
        "every request of the gated client passes the gate",
        "gate:GatedTransport.handle_request",
        "self._gate.check(request)",
        "None",
        (
            "test_final_gate_gate.py::test_the_gated_transport_asks_the_gate_before_its_inner_transport",
        ),
    ),
    Mutation(
        "a transfer's record naming another account by the library's rule differs",
        "bank_link:account_outcome",
        "if _names_another_bank_account(record.raw, account_number):",
        "if False:",
        (
            "test_final_gate_withdrawal.py::test_a_withdrawal_read_back_from_another_account_stops_the_run[account-id]",
            "test_final_gate_withdrawal.py::test_a_withdrawal_read_back_from_another_account_stops_the_run[gate-account-url-percent-encoded]",
            "test_final_gate_withdrawal.py::test_a_records_account_is_worded_by_the_librarys_rule[other-account-id]",
        ),
    ),
    Mutation(
        "a deposit's record is worded by the transfers' one rule",
        "deposit:run_deposit",
        "account_outcome(record, account.number)",
        '"sent, account matches"',
        ("test_final_gate_deposit.py::test_the_deposit_record_gives_its_outcome[null]",),
    ),
    Mutation(
        "a refused transfer reply must name the gate account",
        "bank_link:refused_for_another_account",
        'return _names_another_bank_account(cast("dict[str, JSONValue]", body), account_number)',
        "return False",
        (
            "test_final_gate_deposit.py::test_a_default_gate_accounts_deposit_recorded_against_another_account_stops_the_run",
            "test_final_gate_deposit.py::test_a_deposit_whose_account_url_names_another_account_stops_the_run",
            "test_final_gate_withdrawal.py::test_a_withdrawal_the_library_refuses_for_naming_another_account_stops_the_run[account-id]",
            "test_final_gate_withdrawal.py::test_a_withdrawal_the_library_refuses_for_naming_another_account_stops_the_run[account-url]",
            "test_final_gate_withdrawal.py::test_a_refused_reply_names_another_account_as_the_library_counts_it[account-url-percent-encoded]",
        ),
    ),
    Mutation(
        "a token request is known by its URL",
        "gate:_is_token_request",
        "return (request.url.host, request.url.path) == (_TOKEN.host, _TOKEN.path)",
        "return False",
        (
            "test_final_gate_gate.py::test_a_token_request_that_is_not_a_refresh_is_refused_unshown_in_every_window[armed-password]",
            "test_final_gate_gate.py::test_a_token_request_that_is_not_a_refresh_is_refused_unshown_in_every_window[armed-no-grant]",
            "test_final_gate_gate.py::test_a_token_request_that_is_not_a_refresh_is_refused_unshown_in_every_window[armed-form]",
            "test_final_gate_gate.py::test_a_token_request_that_is_not_a_refresh_is_refused_unshown_in_every_window[armed-empty]",
            "test_final_gate_gate.py::test_a_token_request_that_is_not_a_refresh_is_refused_unshown_in_every_window[armed-put]",
            "test_final_gate_gate.py::test_a_token_request_that_is_not_a_refresh_is_refused_unshown_in_every_window[armed-with-a-query]",
        ),
    ),
    Mutation(
        "a filled official API order is a round trip unfinished",
        "crypto_trading_api:CryptoTradingApiSection._stop_on_state",
        "if state in _BOUGHT or (filled is not None and filled > 0):",
        "if False:",
        (
            "test_final_gate_crypto_trading_api.py::test_an_order_answered_in_a_state_other_than_open_stops_listing_what_it_leaves[filled]",
            "test_final_gate_crypto_trading_api.py::test_an_order_answered_in_a_state_other_than_open_stops_listing_what_it_leaves[partially-filled]",
            "test_final_gate_crypto_trading_api.py::test_an_order_found_filled_after_its_cancel_stops_at_the_cancel",
            "test_final_gate_crypto_trading_api.py::test_an_order_found_filled_before_its_cancel_stops_as_a_round_trip_unfinished",
            "test_final_gate_crypto_trading_api.py::test_a_cancelled_order_that_part_filled_stops_as_a_round_trip_unfinished",
            "test_final_gate_crypto_trading_api.py::test_an_order_robinhood_cancelled_after_a_part_fill_stops_as_a_round_trip_unfinished",
        ),
    ),
    Mutation(
        "an official API order Robinhood ended is off the still-open list",
        "crypto_trading_api:CryptoTradingApiSection._stop_on_state",
        "if state in _ENDED:",
        "if state == _FILLED:",
        (
            "test_final_gate_crypto_trading_api.py::test_an_order_answered_in_a_state_other_than_open_stops_listing_what_it_leaves[canceled]",
            "test_final_gate_crypto_trading_api.py::test_an_order_answered_in_a_state_other_than_open_stops_listing_what_it_leaves[failed]",
            "test_final_gate_crypto_trading_api.py::test_an_order_robinhood_ended_before_its_cancel_stops_with_nothing_left_open[canceled]",
            "test_final_gate_crypto_trading_api.py::test_an_order_robinhood_ended_before_its_cancel_stops_with_nothing_left_open[failed]",
            "test_final_gate_crypto_trading_api.py::test_an_order_robinhood_cancelled_after_a_part_fill_stops_as_a_round_trip_unfinished",
        ),
    ),
    Mutation(
        "the duplicate checks its price's distance from the market again",
        "crypto_trading_api:CryptoTradingApiSection._duplicate",
        "refusal = far_enough(PriceSide.BELOW, price, quote)",
        "refusal = None",
        (
            "test_final_gate_crypto_trading_api.py::test_a_duplicate_whose_price_is_now_near_the_market_is_skipped_unsent",
        ),
    ),
    Mutation(
        "the duplicate checks the buying power again",
        "crypto_trading_api:CryptoTradingApiSection._duplicate",
        "self._read_and_mask_account_covering(most)",
        "None",
        (
            "test_final_gate_crypto_trading_api.py::test_a_duplicate_the_buying_power_no_longer_covers_is_skipped_unsent",
        ),
    ),
    Mutation(
        "input typed before a screen doesn't answer it",
        "gate:Gate._discard_typed_ahead",
        "termios.tcflush(descriptor, termios.TCIFLUSH)",
        "None",
        (
            f"{GATE}::test_an_approval_typed_before_its_screen_is_shown_doesnt_answer_it",
            f"{GATE}::test_one_paste_of_two_approvals_answers_only_the_screen_shown",
        ),
        posix_only=True,
    ),
    Mutation(
        "an order answered without an id stops the run",
        "orders:OrderDesk.place",
        "if order.id is None:",
        "if False:",
        (
            "test_final_gate_crypto.py::"
            "test_a_crypto_order_answer_without_a_body_or_an_id_stops_with_the_order_listed_open"
            "[no-id]",
        ),
    ),
    Mutation(
        "a withdrawal reads back only its own record",
        "withdrawal:_with_id",
        "transfer_id and transfer.id == transfer_id",
        "True",
        ("test_final_gate_withdrawal.py::test_another_withdrawals_record_isnt_read_as_this_ones",),
    ),
    Mutation(
        "CryptoSection._account_exists keeps `if self._unread is not None:`",
        "crypto:CryptoSection._account_exists",
        "if self._unread is not None:",
        "if False:",
        (
            "test_final_gate_crypto.py::test_a_failed_crypto_account_read_skips_every_crypto_row_with_its_error_kind",
        ),
    ),
    Mutation(
        "CryptoSection._limit_buy keeps `if not self._account_exists():`",
        "crypto:CryptoSection._limit_buy",
        "if not self._account_exists():",
        "if False:",
        (
            "test_final_gate_crypto.py::test_an_approved_90_check_raises_before_sending_and_parks_the_crypto_orders",
            "test_final_gate_crypto.py::test_a_declined_90_check_sends_nothing_and_parks_the_crypto_orders[refused]",
            "test_final_gate_crypto.py::test_a_90_check_refused_by_a_safeguard_is_skipped_unscreened_and_parks_the_orders[too-near]",
        ),
    ),
    Mutation(
        "CryptoSection._limit_buy keeps `self._desk.check_cash(most)`",
        "crypto:CryptoSection._limit_buy",
        "self._desk.check_cash(most)",
        "None",
        (
            "test_final_gate_money_paths.py::test_a_buy_shows_and_checks_the_cash_for_the_most_a_re_price_may_cost[crypto limit buy]",
        ),
    ),
    Mutation(
        "CryptoSection._no_crypto_account_check keeps `if account is not None:`",
        "crypto:CryptoSection._no_crypto_account_check",
        "if account is not None:",
        "if False:",
        (
            "test_final_gate_crypto.py::test_the_crypto_steps_the_account_doesnt_take_leave_a_pass_free_to_move_the_tag[account]",
            "test_final_gate_crypto.py::test_with_a_crypto_account_the_crypto_orders_rest_and_round_trip",
            "test_final_gate_crypto.py::test_a_crypto_order_answer_without_a_body_or_an_id_stops_with_the_order_listed_open[no-body]",
        ),
    ),
    Mutation(
        "CryptoSection._no_crypto_account_check keeps `self._desk.check_cash(most)`",
        "crypto:CryptoSection._no_crypto_account_check",
        "self._desk.check_cash(most)",
        "None",
        (
            "test_final_gate_crypto.py::test_a_90_check_refused_by_a_safeguard_is_skipped_unscreened_and_parks_the_orders[cash-short]",
        ),
    ),
    Mutation(
        "CryptoSection._no_crypto_account_check keeps `if not self._gate.ask(call_screen(call, screen)):`",
        "crypto:CryptoSection._no_crypto_account_check",
        "if not self._gate.ask(call_screen(call, screen)):",
        "if False:",
        (
            "test_final_gate_crypto.py::test_a_declined_90_check_sends_nothing_and_parks_the_crypto_orders[refused]",
            "test_final_gate_crypto.py::test_the_full_run_gives_the_tables_step_lines_in_order_one_request_per_step",
            "test_final_gate_money_paths.py::test_a_step_reviewed_as_moving_no_money_sends_no_money_request[no crypto account check]",
        ),
    ),
    Mutation(
        "CryptoSection._round_trip keeps `if not self._account_exists():`",
        "crypto:CryptoSection._round_trip",
        "if not self._account_exists():",
        "if False:",
        (
            "test_final_gate_crypto.py::test_an_approved_90_check_raises_before_sending_and_parks_the_crypto_orders",
            "test_final_gate_crypto.py::test_a_declined_90_check_sends_nothing_and_parks_the_crypto_orders[refused]",
            "test_final_gate_crypto.py::test_a_90_check_refused_by_a_safeguard_is_skipped_unscreened_and_parks_the_orders[too-near]",
        ),
    ),
    Mutation(
        "CryptoSection._round_trip keeps `self._desk.check_cash(most)`",
        "crypto:CryptoSection._round_trip",
        "self._desk.check_cash(most)",
        "None",
        (
            "test_final_gate_money_paths.py::test_a_buy_shows_and_checks_the_cash_for_the_most_a_re_price_may_cost[crypto round trip buy]",
        ),
    ),
    Mutation(
        "CryptoTradingApiSection._cancel keeps `if state != _OPEN:`",
        "crypto_trading_api:CryptoTradingApiSection._cancel",
        "if state != _OPEN:",
        "if False:",
        (
            "test_final_gate_crypto_trading_api.py::test_an_order_found_pending_before_its_cancel_stops_with_the_limit_buy_still_open",
            "test_final_gate_crypto_trading_api.py::test_an_order_found_filled_before_its_cancel_stops_as_a_round_trip_unfinished",
        ),
    ),
    Mutation(
        "CryptoTradingApiSection._cancel_and_read_back keeps `if state != _CANCELLED:`",
        "crypto_trading_api:CryptoTradingApiSection._cancel_and_read_back",
        "if state != _CANCELLED:",
        "if False:",
        (
            "test_final_gate_crypto_trading_api.py::test_an_order_found_filled_after_its_cancel_stops_at_the_cancel",
        ),
    ),
    Mutation(
        "CryptoTradingApiSection._cancel_and_read_back keeps "
        "`self._desk.ledger.still_open.remove(opened.name)`",
        "crypto_trading_api:CryptoTradingApiSection._cancel_and_read_back",
        "self._desk.ledger.still_open.remove(opened.name)",
        "None",
        (
            "test_final_gate_crypto_trading_api.py::test_the_section_places_reads_cancels_and_counts_on_the_owners_keys",
            "test_final_gate_crypto_trading_api.py::test_an_accepted_duplicate_is_a_second_order_cancelled_at_once",
            "test_final_gate_crypto_trading_api.py::test_a_duplicate_answered_with_the_first_order_places_nothing_more",
        ),
    ),
    Mutation(
        "CryptoTradingApiSection._cookie_check keeps `self._check_keys()`",
        "crypto_trading_api:CryptoTradingApiSection._cookie_check",
        "self._check_keys()",
        "None",
        (
            "test_final_gate_crypto_trading_api.py::test_without_a_key_file_every_step_skips_and_the_section_fails_the_run",
            "test_final_gate_crypto_trading_api.py::test_a_key_file_the_library_cant_load_skips_by_its_error_kind_alone",
            "test_final_gate_crypto_trading_api.py::test_a_run_without_a_key_file_fails_and_keeps_the_tag",
        ),
    ),
    Mutation(
        "CryptoTradingApiSection._duplicate keeps `if refusal is not None:`",
        "crypto_trading_api:CryptoTradingApiSection._duplicate",
        "if refusal is not None:",
        "if False:",
        (
            "test_final_gate_crypto_trading_api.py::test_a_duplicate_whose_price_is_now_near_the_market_is_skipped_unsent",
        ),
    ),
    Mutation(
        "CryptoTradingApiSection._duplicate keeps `self._desk.ledger.still_open.remove(step.name)`",
        "crypto_trading_api:CryptoTradingApiSection._duplicate",
        "self._desk.ledger.still_open.remove(step.name)",
        "None",
        (
            "test_final_gate_crypto_trading_api.py::test_a_duplicate_answered_with_the_first_order_places_nothing_more",
        ),
    ),
    Mutation(
        "CryptoTradingApiSection._far keeps `if refusal is not None:`",
        "crypto_trading_api:CryptoTradingApiSection._far",
        "if refusal is not None:",
        "if False:",
        (
            "test_final_gate_money_paths.py::test_a_resting_order_priced_near_the_market_is_skipped_before_its_screen[limit 1]",
            "test_final_gate_money_paths.py::test_a_resting_order_priced_near_the_market_is_skipped_before_its_screen[raw v2 limit]",
        ),
    ),
    Mutation(
        "CryptoTradingApiSection._first keeps `self._check_keys()`",
        "crypto_trading_api:CryptoTradingApiSection._first",
        "self._check_keys()",
        "None",
        (
            "test_final_gate_crypto_trading_api.py::test_without_a_key_file_every_step_skips_and_the_section_fails_the_run",
            "test_final_gate_crypto_trading_api.py::test_a_key_file_the_library_cant_load_skips_by_its_error_kind_alone",
        ),
    ),
    Mutation(
        "CryptoTradingApiSection._limit_buy keeps `self._read_and_mask_account_covering(most)`",
        "crypto_trading_api:CryptoTradingApiSection._limit_buy",
        "self._read_and_mask_account_covering(most)",
        "None",
        (
            "test_final_gate_crypto_trading_api.py::test_a_read_an_order_needs_that_fails_skips_its_order_as_not_read[account]",
            "test_final_gate_money_paths.py::test_a_buy_shows_and_checks_the_cash_for_the_most_a_re_price_may_cost[limit 1]",
        ),
    ),
    Mutation(
        "CryptoTradingApiSection._limit_buy keeps `self._check_open(step, placed)`",
        "crypto_trading_api:CryptoTradingApiSection._limit_buy",
        "self._check_open(step, placed)",
        "None",
        (
            "test_final_gate_crypto_trading_api.py::test_an_order_answered_in_a_state_other_than_open_stops_listing_what_it_leaves[pending]",
        ),
    ),
    Mutation(
        "CryptoTradingApiSection._load_keys keeps `self._check_keys()`",
        "crypto_trading_api:CryptoTradingApiSection._load_keys",
        "self._check_keys()",
        "None",
        (
            "test_final_gate_crypto_trading_api.py::test_without_a_key_file_every_step_skips_and_the_section_fails_the_run",
            "test_final_gate_crypto_trading_api.py::test_a_key_file_the_library_cant_load_skips_by_its_error_kind_alone",
            "test_final_gate_crypto_trading_api.py::test_a_run_without_a_key_file_fails_and_keeps_the_tag",
        ),
    ),
    Mutation(
        "CryptoTradingApiSection._order_states keeps `self._check_keys()`",
        "crypto_trading_api:CryptoTradingApiSection._order_states",
        "self._check_keys()",
        "None",
        (
            "test_final_gate_crypto_trading_api.py::test_without_a_key_file_every_step_skips_and_the_section_fails_the_run",
            "test_final_gate_crypto_trading_api.py::test_a_key_file_the_library_cant_load_skips_by_its_error_kind_alone",
            "test_final_gate_crypto_trading_api.py::test_a_run_without_a_key_file_fails_and_keeps_the_tag",
        ),
    ),
    Mutation(
        "CryptoTradingApiSection._place keeps `if sent.may_have_been_taken or ...:`",
        "crypto_trading_api:CryptoTradingApiSection._place",
        "if sent.may_have_been_taken or (maybe_placed and is_refusal(exc)):",
        "if False:",
        (
            "test_final_gate_crypto_trading_api.py::test_a_limit_buy_that_may_have_been_placed_stops_the_run_and_stays_listed_open",
            "test_final_gate_money_paths.py::test_a_money_request_keeps_every_rule_whatever_fails[crypto API limit buy limit 1 | 408]",
        ),
    ),
    Mutation(
        "CryptoTradingApiSection._place keeps `self._desk.ledger.still_open.remove(step.name)`",
        "crypto_trading_api:CryptoTradingApiSection._place",
        "self._desk.ledger.still_open.remove(step.name)",
        "None",
        (
            "test_final_gate_crypto_trading_api.py::test_the_section_places_reads_cancels_and_counts_on_the_owners_keys",
            "test_final_gate_crypto_trading_api.py::test_a_refused_time_in_force_is_its_answer_and_the_other_stops_still_run",
            "test_final_gate_crypto_trading_api.py::test_a_pass_with_an_order_that_sent_nothing_keeps_the_tag[approved-send-never-connected]",
        ),
    ),
    Mutation(
        "CryptoTradingApiSection._place keeps `if is_refusal(exc):`",
        "crypto_trading_api:CryptoTradingApiSection._place",
        "if is_refusal(exc):",
        "if False:",
        (
            "test_final_gate_crypto_trading_api.py::test_the_section_places_reads_cancels_and_counts_on_the_owners_keys",
            "test_final_gate_crypto_trading_api.py::test_a_refused_time_in_force_is_its_answer_and_the_other_stops_still_run",
            "test_final_gate_crypto_trading_api.py::test_a_pass_moves_the_tag_only_when_every_step_of_the_section_ran[every-step]",
        ),
    ),
    Mutation(
        "CryptoTradingApiSection._stop_loss keeps `self._check_keys()`",
        "crypto_trading_api:CryptoTradingApiSection._stop_loss",
        "self._check_keys()",
        "None",
        (
            "test_final_gate_crypto_trading_api.py::test_without_a_key_file_every_step_skips_and_the_section_fails_the_run",
            "test_final_gate_crypto_trading_api.py::test_a_key_file_the_library_cant_load_skips_by_its_error_kind_alone",
        ),
    ),
    Mutation(
        "CryptoTradingApiSection._stop_on_state keeps `self._desk.ledger.unfinished.add(opened.name)`",
        "crypto_trading_api:CryptoTradingApiSection._stop_on_state",
        "self._desk.ledger.unfinished.add(opened.name)",
        "None",
        (
            "test_final_gate_crypto_trading_api.py::test_an_order_answered_in_a_state_other_than_open_stops_listing_what_it_leaves[filled]",
            "test_final_gate_crypto_trading_api.py::test_an_order_found_filled_after_its_cancel_stops_at_the_cancel",
            "test_final_gate_crypto_trading_api.py::test_an_order_found_filled_before_its_cancel_stops_as_a_round_trip_unfinished",
            "test_final_gate_crypto_trading_api.py::test_an_order_robinhood_cancelled_after_a_part_fill_stops_as_a_round_trip_unfinished",
        ),
    ),
    Mutation(
        "CryptoTradingApiSection._stop_on_state keeps `self._desk.ledger.still_open.remove(opened.name)`",
        "crypto_trading_api:CryptoTradingApiSection._stop_on_state",
        "self._desk.ledger.still_open.remove(opened.name)",
        "None",
        (
            "test_final_gate_crypto_trading_api.py::test_an_order_answered_in_a_state_other_than_open_stops_listing_what_it_leaves[filled]",
            "test_final_gate_crypto_trading_api.py::test_an_order_answered_in_a_state_other_than_open_stops_listing_what_it_leaves[canceled]",
            "test_final_gate_crypto_trading_api.py::test_an_order_answered_in_a_state_other_than_open_stops_listing_what_it_leaves[failed]",
            "test_final_gate_crypto_trading_api.py::test_an_order_found_filled_after_its_cancel_stops_at_the_cancel",
            "test_final_gate_crypto_trading_api.py::test_an_order_found_filled_before_its_cancel_stops_as_a_round_trip_unfinished",
            "test_final_gate_crypto_trading_api.py::test_an_order_robinhood_ended_before_its_cancel_stops_with_nothing_left_open[canceled]",
            "test_final_gate_crypto_trading_api.py::test_an_order_robinhood_ended_before_its_cancel_stops_with_nothing_left_open[failed]",
        ),
    ),
    Mutation(
        "run_deposit keeps `if isinstance(link, TransferSkip):`",
        "deposit:run_deposit",
        "if isinstance(link, TransferSkip):",
        "if False:",
        (
            "test_final_gate_deposit.py::test_without_a_single_usable_link_the_deposit_is_skipped_with_nothing_sent[none]",
        ),
    ),
    Mutation(
        "Gate._check_armed keeps `if _sent(request) in window.given:`",
        "gate:Gate._check_armed",
        "if _sent(request) in window.given:",
        "if False:",
        ("test_final_gate_gate.py::test_a_window_of_two_approvals_refuses_an_identical_resend",),
    ),
    Mutation(
        "Gate._check_armed keeps `if not self.ask(request_screen(request, window.screen)):`",
        "gate:Gate._check_armed",
        "if not self.ask(request_screen(request, window.screen)):",
        "if False:",
        (
            "test_final_gate_crypto.py::test_the_full_run_gives_the_tables_step_lines_in_order_one_request_per_step",
            "test_final_gate_crypto_trading_api.py::test_the_section_places_reads_cancels_and_counts_on_the_owners_keys",
            "test_final_gate_crypto_trading_api.py::test_a_declined_stop_sends_nothing_and_the_others_still_run",
        ),
    ),
    Mutation(
        "Gate._check_armed keeps `if window.restamp is not None:`",
        "gate:Gate._check_armed",
        "if window.restamp is not None:",
        "if False:",
        (
            "test_final_gate_crypto_trading_api.py::test_with_the_clock_unmoved_a_restamp_signs_through_the_public_method_what_the_library_built",
            "test_final_gate_crypto_trading_api.py::test_each_order_carries_the_time_it_was_approved_and_a_signature_that_verifies",
            "test_final_gate_crypto_trading_api.py::test_a_restamp_that_fails_sends_nothing_and_lists_nothing_open",
        ),
    ),
    Mutation(
        "Gate._check_armed keeps `if not window.resend:`",
        "gate:Gate._check_armed",
        "if not window.resend:",
        "if False:",
        (
            "test_final_gate_deposit.py::test_armed_without_resend_passes_the_approved_request_once_and_refuses_its_resend",
            "test_final_gate_deposit.py::test_a_failed_deposit_is_sent_once_never_again_and_the_run_goes_on[401-resend]",
            "test_final_gate_gate.py::test_a_window_of_two_approvals_refuses_an_identical_resend",
        ),
    ),
    Mutation(
        "Gate.armed keeps `if restamp is not None and resend:`",
        "gate:Gate.armed",
        "if restamp is not None and resend:",
        "if False:",
        (
            "test_final_gate_gate.py::test_a_restamped_window_that_would_let_a_resend_pass_is_refused",
        ),
    ),
    Mutation(
        "_read_back keeps `if record.state == COMPLETED:`",
        "internal_transfer:_read_back",
        "if record.state == COMPLETED:",
        "if False:",
        (
            "test_final_gate_crypto.py::test_the_full_run_gives_the_tables_step_lines_in_order_one_request_per_step",
            "test_final_gate_crypto.py::test_the_full_run_with_the_xsp_buy_rejected_ends_on_its_result_and_reason_line",
            "test_final_gate_internal_transfer.py::test_an_approved_transfer_sends_both_posts_once_and_reads_its_record_back_completed",
        ),
    ),
    Mutation(
        "run_internal_transfer keeps `if short is not None:`",
        "internal_transfer:run_internal_transfer",
        "if short is not None:",
        "if False:",
        (
            "test_final_gate_internal_transfer.py::test_the_settled_dollar_check_holds_at_its_boundary[a-cent-short]",
            "test_final_gate_internal_transfer.py::test_without_a_second_account_or_a_settled_dollar_nothing_is_sent[cash-short]",
        ),
    ),
    Mutation(
        "OptionSection._far_option_order keeps `self._desk.check_session(step)`",
        "option_section:OptionSection._far_option_order",
        "self._desk.check_session(step)",
        "None",
        (
            "test_final_gate_run.py::test_a_step_outside_its_session_is_skipped_with_its_round_trip_sell[closed-today]",
            "test_final_gate_run.py::test_a_failed_market_hours_read_skips_each_session_step_as_not_read",
            "test_final_gate_run.py::test_the_extended_session_alone_lets_the_extended_hours_limit_rest",
        ),
    ),
    Mutation(
        "OptionSection._far_option_order keeps `self._desk.check_cash(most)`",
        "option_section:OptionSection._far_option_order",
        "self._desk.check_cash(most)",
        "None",
        (
            "test_final_gate_money_paths.py::test_a_buy_shows_and_checks_the_cash_for_the_most_a_re_price_may_cost[equity option limit buy]",
            "test_final_gate_outcomes.py::test_a_chosen_section_whose_every_order_step_skipped_fails_the_run_with_its_reasons",
            "test_final_gate_run.py::test_an_option_buy_at_035_needs_35_dollars_of_settled_cash[a-cent-short]",
        ),
    ),
    Mutation(
        "OptionSection._usable keeps `if pick.value is None:`",
        "option_section:OptionSection._usable",
        "if pick.value is None:",
        "if False:",
        (
            "test_final_gate_picks.py::test_with_no_call_meeting_the_rule_the_xsp_steps_skip_with_the_reason",
            "test_final_gate_spreads.py::test_the_spx_steps_need_no_xsp_pick",
        ),
    ),
    Mutation(
        "OptionSection._xsp_ready keeps `self._desk.check_none_open()`",
        "option_section:OptionSection._xsp_ready",
        "self._desk.check_none_open()",
        "None",
        (
            "test_final_gate_option_checks.py::test_the_later_xsp_orders_are_held_back_with_an_order_open",
            "test_final_gate_run.py::test_a_declined_round_trip_sell_goes_on_without_the_xsp_buy_and_ends_listing_it",
            "test_final_gate_run.py::test_the_xsp_buy_isnt_placed_with_a_bought_quantity_unsold",
        ),
    ),
    Mutation(
        "OptionSection._xsp_rest keeps `if state is not OrderState.OPEN:`",
        "option_section:OptionSection._xsp_rest",
        "if state is not OrderState.OPEN:",
        "if False:",
        ("test_final_gate_run.py::test_an_xsp_order_filled_when_its_wait_ends_stops_the_run",),
    ),
    Mutation(
        "OrderDesk.await_state keeps `if not waiting:`",
        "orders:OrderDesk.await_state",
        "if not waiting:",
        "if False:",
        (
            "test_final_gate_run.py::test_a_resting_order_that_fills_stops_listing_its_step[filled-on-its-reread]",
        ),
    ),
    Mutation(
        "OrderDesk.cancel_option keeps `self.ledger.still_open.remove(step.name)`",
        "orders:OrderDesk.cancel_option",
        "self.ledger.still_open.remove(step.name)",
        "None",
        (
            "test_final_gate_money_paths.py::test_a_money_request_keeps_every_rule_whatever_fails[XSP debit spread XSP debit spread | none]",
            "test_final_gate_money_paths.py::test_a_buy_shows_and_checks_the_cash_for_the_most_a_re_price_may_cost[SPX debit spread at $3.05]",
            "test_final_gate_money_paths.py::test_a_buys_send_cap_lets_its_cost_at_the_cap_go_and_skips_it_just_over[SPX debit spread at $3.05 at]",
        ),
    ),
    Mutation(
        "OrderDesk.cancel_read keeps `self.ledger.still_open.remove(step.name)`",
        "orders:OrderDesk.cancel_read",
        "self.ledger.still_open.remove(step.name)",
        "None",
        (
            "test_final_gate_crypto.py::test_a_90_check_that_sends_or_raises_anything_else_stops_with_nothing_sent[sends-its-post]",
            "test_final_gate_crypto.py::test_a_gateway_error_on_a_crypto_order_stops_with_the_order_listed_still_open[crypto round trip buy-502]",
            "test_final_gate_crypto.py::test_only_crypto_runs_the_reads_and_the_crypto_section_and_needs_no_instrument[crypto-account]",
        ),
    ),
    Mutation(
        "OrderDesk.fail keeps `self.ledger.failures.add(step.name)`",
        "orders:OrderDesk.fail",
        "self.ledger.failures.add(step.name)",
        "None",
        (
            "test_final_gate_internal_transfer.py::test_a_transfer_not_read_back_fails_the_step_and_the_run[no-record]",
            "test_final_gate_internal_transfer.py::test_a_record_of_another_transfer_between_the_same_accounts_isnt_read_as_this_one",
            "test_final_gate_refresh.py::test_a_read_answered_without_a_401_fails_the_step_and_puts_the_token_back",
        ),
    ),
    Mutation(
        "OrderDesk.filled keeps `self.ledger.still_open.remove(step.name)`",
        "orders:OrderDesk.filled",
        "self.ledger.still_open.remove(step.name)",
        "None",
        (
            "test_final_gate_crypto.py::test_a_90_check_that_sends_or_raises_anything_else_stops_with_nothing_sent[sends-its-post]",
            "test_final_gate_crypto.py::test_only_crypto_runs_the_reads_and_the_crypto_section_and_needs_no_instrument[crypto-account]",
            "test_final_gate_crypto.py::test_the_full_run_gives_the_tables_step_lines_in_order_one_request_per_step",
        ),
    ),
    Mutation(
        "OrderDesk.record_failure keeps `self.ledger.still_open.remove(step.name)`",
        "orders:OrderDesk.record_failure",
        "self.ledger.still_open.remove(step.name)",
        "None",
        (
            "test_final_gate_money_paths.py::test_a_money_request_keeps_every_rule_whatever_fails[limit buy limit buy | 400]",
            "test_final_gate_option_checks.py::test_a_rejected_later_xsp_order_stops_the_run_and_places_no_later_one",
            "test_final_gate_run.py::test_a_rejection_prints_its_step_line_then_its_reason_line_and_sends_nothing_more",
        ),
    ),
    Mutation(
        "OrderDesk.record_surprise keeps `self.ledger.unfinished.add(step.name)`",
        "orders:OrderDesk.record_surprise",
        "self.ledger.unfinished.add(step.name)",
        "None",
        (
            "test_final_gate_crypto.py::test_a_crypto_limit_buy_that_fills_stops_and_lists_it",
            "test_final_gate_outcomes.py::test_a_resting_order_is_reread_before_its_cancel_and_a_fill_is_an_unfinished_round_trip[filled]",
            "test_final_gate_products.py::test_a_product_fill_stops_the_run[filled in its first read]",
        ),
    ),
    Mutation(
        "OrderDesk.record_surprise keeps `self.ledger.still_open.remove(step.name)`",
        "orders:OrderDesk.record_surprise",
        "self.ledger.still_open.remove(step.name)",
        "None",
        (
            "test_final_gate_crypto.py::test_a_crypto_limit_buy_that_fills_stops_and_lists_it",
            "test_final_gate_outcomes.py::test_a_resting_order_is_reread_before_its_cancel_and_a_fill_is_an_unfinished_round_trip[filled]",
            "test_final_gate_run.py::test_a_resting_order_that_fills_stops_listing_its_step[filled-in-its-answer]",
        ),
    ),
    Mutation(
        "OrderDesk.rest_order keeps `if state is not OrderState.OPEN:`",
        "orders:OrderDesk.rest_order",
        "if state is not OrderState.OPEN:",
        "if False:",
        (
            "test_final_gate_crypto.py::test_a_crypto_limit_buy_that_fills_stops_and_lists_it",
            "test_final_gate_run.py::test_a_resting_order_that_fills_stops_listing_its_step[filled-in-its-answer]",
        ),
    ),
    Mutation(
        "OrderDesk.round_trip keeps `if quantity is None or quantity <= 0:`",
        "orders:OrderDesk.round_trip",
        "if quantity is None or quantity <= 0:",
        "if False:",
        (
            "test_final_gate_money_paths.py::test_a_buy_filled_with_no_quantity_stops_with_its_round_trip_unfinished[penny round trip]",
        ),
    ),
    Mutation(
        "OrderDesk.round_trip keeps `self.ledger.unfinished.remove(step.name)`",
        "orders:OrderDesk.round_trip",
        "self.ledger.unfinished.remove(step.name)",
        "None",
        (
            "test_final_gate_crypto.py::test_a_90_check_that_sends_or_raises_anything_else_stops_with_nothing_sent[sends-its-post]",
            "test_final_gate_crypto.py::test_the_crypto_steps_the_account_doesnt_take_leave_a_pass_free_to_move_the_tag[account]",
            "test_final_gate_crypto.py::test_with_a_crypto_account_the_crypto_orders_rest_and_round_trip",
        ),
    ),
    Mutation(
        "OrderDesk.round_trip keeps `self.check_session(step)`",
        "orders:OrderDesk.round_trip",
        "self.check_session(step)",
        "None",
        (
            "test_final_gate_run.py::test_a_round_trip_sell_reached_after_its_session_closes_stops_with_it_unfinished",
        ),
    ),
    Mutation(
        "OrderDesk.send keeps `if refusal is not None:`",
        "orders:OrderDesk.send",
        "if refusal is not None:",
        "if False:",
        (
            "test_final_gate_crypto.py::test_the_full_run_with_the_xsp_buy_rejected_ends_on_its_result_and_reason_line",
            "test_final_gate_money_paths.py::test_a_money_request_keeps_every_rule_whatever_fails[limit buy with trailing zeros limit buy with trailing zeros | 400]",
            "test_final_gate_order_answers.py::test_a_refused_padded_limit_buy_is_its_answer_and_the_run_goes_on",
        ),
    ),
    Mutation(
        "OrderDesk.send keeps `self.ledger.still_open.remove(step.name)`",
        "orders:OrderDesk.send",
        "self.ledger.still_open.remove(step.name)",
        "None",
        (
            "test_final_gate_crypto.py::test_the_full_run_with_the_xsp_buy_rejected_ends_on_its_result_and_reason_line",
            "test_final_gate_money_paths.py::test_a_money_request_keeps_every_rule_whatever_fails[limit buy with trailing zeros limit buy with trailing zeros | 400]",
            "test_final_gate_order_answers.py::test_a_refused_padded_limit_buy_is_its_answer_and_the_run_goes_on",
        ),
    ),
    Mutation(
        'ProductSection._figures keeps `if self._desk.skip_unless_read(lambda: product.account(client), "product account") is None:`',
        "product_section:ProductSection._figures",
        'if self._desk.skip_unless_read(lambda: product.account(client), "product account") is None:',
        "if False:",
        (
            "test_final_gate_products.py::test_a_product_the_account_doesnt_show_enabled_is_skipped[account read gives None]",
            "test_final_gate_products.py::test_a_stray_order_request_from_a_product_read_is_refused_with_nothing_sent",
        ),
    ),
    Mutation(
        "ProductSection._figures keeps `if contract is None:`",
        "product_section:ProductSection._figures",
        "if contract is None:",
        "if False:",
        ("test_final_gate_products.py::test_a_product_with_no_contract_named_is_skipped",),
    ),
    Mutation(
        "ProductSection._order keeps `self._desk.check_cash(most)`",
        "product_section:ProductSection._order",
        "self._desk.check_cash(most)",
        "None",
        (
            "test_final_gate_products.py::test_a_product_order_its_safeguards_refuse_is_skipped_with_nothing_sent[settled cash short]",
        ),
    ),
    Mutation(
        "_Run._confirm keeps `self._desk.check_terminal(CONFIRMATION)`",
        "run:_Run._confirm",
        "self._desk.check_terminal(CONFIRMATION)",
        "None",
        (
            "test_final_gate_crypto.py::test_input_that_isnt_a_terminal_stops_before_90s_screen",
            "test_final_gate_deposit.py::test_input_that_isnt_a_terminal_stops_before_the_deposits_screen",
            "test_final_gate_run.py::test_input_that_isnt_a_terminal_stops_at_the_first_order_with_nothing_sent",
        ),
    ),
    Mutation(
        '_Run._read_account keeps `if account.type not in {"cash", "margin"}:`',
        "run:_Run._read_account",
        'if account.type not in {"cash", "margin"}:',
        "if False:",
        (
            "test_final_gate_run.py::test_a_failed_or_unknown_account_read_stops_with_nothing_sent[unknown-type]",
        ),
    ),
    Mutation(
        "_Run._xsp_instrument keeps `if instrument.chain_symbol != XSP_SYMBOL:`",
        "run:_Run._xsp_instrument",
        "if instrument.chain_symbol != XSP_SYMBOL:",
        "if False:",
        (
            "test_final_gate_option_checks.py::test_an_xsp_spread_option_not_on_xsp_stops_before_any_order",
            "test_final_gate_run.py::test_an_xsp_option_id_not_on_xsp_stops_before_any_order_naming_its_role",
        ),
    ),
    Mutation(
        "SpreadSection._check_allowed keeps `if not spreads_allowed(account_type, level):`",
        "spread_section:SpreadSection._check_allowed",
        "if not spreads_allowed(account_type, level):",
        "if False:",
        (
            "test_final_gate_crypto.py::test_the_full_run_gives_the_tables_step_lines_in_order_one_request_per_step",
            "test_final_gate_spreads.py::test_below_margin_level_3_no_spread_is_sent_and_each_keeps_the_tag[cash-level-2]",
        ),
    ),
    Mutation(
        "SpreadSection._leg_ids keeps `self._desk.check_none_open()`",
        "spread_section:SpreadSection._leg_ids",
        "self._desk.check_none_open()",
        "None",
        (
            "test_final_gate_option_checks.py::test_the_later_xsp_orders_are_held_back_with_an_order_open",
        ),
    ),
    Mutation(
        "SpreadSection._order keeps `self._desk.check_session(step)`",
        "spread_section:SpreadSection._order",
        "self._desk.check_session(step)",
        "None",
        (
            "test_final_gate_run.py::test_a_step_outside_its_session_is_skipped_with_its_round_trip_sell[closed-today]",
            "test_final_gate_run.py::test_a_failed_market_hours_read_skips_each_session_step_as_not_read",
        ),
    ),
    Mutation(
        "SpreadSection._order keeps `self._desk.check_cash(most)`",
        "spread_section:SpreadSection._order",
        "self._desk.check_cash(most)",
        "None",
        (
            "test_final_gate_money_paths.py::test_a_buy_shows_and_checks_the_cash_for_the_most_a_re_price_may_cost[XSP debit spread]",
            "test_final_gate_money_paths.py::test_a_buy_shows_and_checks_the_cash_for_the_most_a_re_price_may_cost[SPX debit spread at $3.05]",
            "test_final_gate_outcomes.py::test_a_chosen_section_whose_every_order_step_skipped_fails_the_run_with_its_reasons",
            "test_final_gate_run.py::test_a_buy_settled_cash_doesnt_cover_is_skipped_and_its_round_trip_sell_with_it[short]",
        ),
    ),
    Mutation(
        "SpreadSection._refused keeps `self._desk.check_cash(most)`",
        "spread_section:SpreadSection._refused",
        "self._desk.check_cash(most)",
        "None",
        (
            "test_final_gate_spreads.py::test_a_deep_spread_needs_settled_cash_for_its_whole_debit[a-cent-short-SPX debit spread off the tick]",
        ),
    ),
    Mutation(
        "SpreadSection._refused keeps `if not self._gate.ask(note_screen([shown, REFUSAL_NOTE], screen)):`",
        "spread_section:SpreadSection._refused",
        "if not self._gate.ask(note_screen([shown, REFUSAL_NOTE], screen)):",
        "if False:",
        (
            "test_final_gate_spreads.py::test_a_declined_off_tick_spread_calls_nothing_and_the_run_goes_on",
            "test_final_gate_money_paths.py::test_a_step_reviewed_as_moving_no_money_sends_no_money_request[SPX debit spread off the tick]",
        ),
    ),
    Mutation(
        "SpreadSection._rest keeps `if isinstance(watched, SpreadRead):`",
        "spread_section:SpreadSection._rest",
        "if isinstance(watched, SpreadRead):",
        "if False:",
        (
            "test_final_gate_spreads.py::test_robinhood_ending_a_spread_at_any_read_is_a_line_and_takes_it_off_the_open_list[in-the-hold]",
        ),
    ),
    Mutation(
        "SpreadSection._rest keeps `self._desk.ledger.still_open.remove(step.name)`",
        "spread_section:SpreadSection._rest",
        "self._desk.ledger.still_open.remove(step.name)",
        "None",
        (
            "test_final_gate_spreads.py::test_a_placement_answer_robinhood_ended_is_a_line_with_no_price_word_and_no_stop[rejected-XSP debit spread]",
            "test_final_gate_spreads.py::test_robinhood_ending_a_spread_at_any_read_is_a_line_and_takes_it_off_the_open_list[in-the-hold]",
        ),
    ),
    Mutation(
        "SpreadSection._run_spread keeps `if waits and not (self._control is not None and self._control.answered):`",
        "spread_section:SpreadSection._run_spread",
        "if waits and not (self._control is not None and self._control.answered):",
        "if False:",
        (
            "test_final_gate_run.py::test_declining_every_order_sends_nothing_and_exits_zero",
            "test_final_gate_spreads.py::test_a_placement_answer_robinhood_ended_is_a_line_with_no_price_word_and_no_stop[rejected-SPX debit spread on the tick]",
            "test_final_gate_spreads.py::test_a_control_whose_price_isnt_shown_kept_leaves_the_off_tick_spread_unsent[no]",
        ),
    ),
    Mutation(
        "SpreadSection._run_spread keeps `if rule.library_refuses:`",
        "spread_section:SpreadSection._run_spread",
        "if rule.library_refuses:",
        "if False:",
        (
            "test_final_gate_spreads.py::test_the_library_refuses_the_off_tick_spread_at_3_03_on_the_3_05_legs_and_nothing_is_sent",
        ),
    ),
    Mutation(
        "SpreadSection._usable keeps `if pick.value is None:`",
        "spread_section:SpreadSection._usable",
        "if pick.value is None:",
        "if False:",
        (
            "test_final_gate_picks.py::test_with_no_call_meeting_the_rule_the_xsp_steps_skip_with_the_reason",
            "test_final_gate_spreads.py::test_with_no_tradable_index_call_the_spx_steps_skip_naming_why",
            "test_final_gate_spreads.py::test_deep_legs_over_the_schedule_cost_cap_pick_no_schedule_pair",
        ),
    ),
    Mutation(
        "StockSection._extended_hours_buy keeps `self._desk.check_session(step)`",
        "stock_section:StockSection._extended_hours_buy",
        "self._desk.check_session(step)",
        "None",
        (
            "test_final_gate_run.py::test_a_step_outside_its_session_is_skipped_with_its_round_trip_sell[closed-today]",
            "test_final_gate_run.py::test_a_failed_market_hours_read_skips_each_session_step_as_not_read",
            "test_final_gate_selection.py::test_a_pass_whose_chosen_section_left_a_step_unrun_keeps_the_tag[after-hours]",
        ),
    ),
    Mutation(
        "StockSection._extended_hours_buy keeps `self._desk.check_cash(most)`",
        "stock_section:StockSection._extended_hours_buy",
        "self._desk.check_cash(most)",
        "None",
        (
            "test_final_gate_money_paths.py::test_a_buy_shows_and_checks_the_cash_for_the_most_a_re_price_may_cost[extended-hours limit buy]",
            "test_final_gate_outcomes.py::test_a_held_round_trip_counts_as_skipped",
            "test_final_gate_run.py::test_a_buy_settled_cash_doesnt_cover_is_skipped_and_its_round_trip_sell_with_it[short]",
        ),
    ),
    Mutation(
        "StockSection._far_limit_buy keeps `self._desk.check_cash(most)`",
        "stock_section:StockSection._far_limit_buy",
        "self._desk.check_cash(most)",
        "None",
        (
            "test_final_gate_money_paths.py::test_a_buy_shows_and_checks_the_cash_for_the_most_a_re_price_may_cost[limit buy]",
            "test_final_gate_order_answers.py::test_the_padded_limit_buy_short_of_cash_is_skipped_with_no_screen",
            "test_final_gate_outcomes.py::test_a_held_round_trip_counts_as_skipped",
        ),
    ),
    Mutation(
        "StockSection._fractional_round_trip keeps `if self._held_back(step):`",
        "stock_section:StockSection._fractional_round_trip",
        "if self._held_back(step):",
        "if False:",
        (
            "test_final_gate_run.py::test_the_day_trade_plan_holds_the_later_round_trip_first_on_margin_only[margin-2]",
            "test_final_gate_selection.py::test_a_pass_whose_chosen_section_left_a_step_unrun_keeps_the_tag[held]",
        ),
    ),
    Mutation(
        "StockSection._fractional_round_trip keeps `self._desk.check_session(step)`",
        "stock_section:StockSection._fractional_round_trip",
        "self._desk.check_session(step)",
        "None",
        (
            "test_final_gate_run.py::test_a_step_outside_its_session_is_skipped_with_its_round_trip_sell[closed-today]",
            "test_final_gate_run.py::test_a_failed_market_hours_read_skips_each_session_step_as_not_read",
            "test_final_gate_selection.py::test_a_pass_whose_chosen_section_left_a_step_unrun_keeps_the_tag[after-hours]",
        ),
    ),
    Mutation(
        "StockSection._fractional_round_trip keeps `self._desk.check_cash(most)`",
        "stock_section:StockSection._fractional_round_trip",
        "self._desk.check_cash(most)",
        "None",
        (
            "test_final_gate_money_paths.py::test_a_buy_shows_and_checks_the_cash_for_the_most_a_re_price_may_cost[fractional round trip buy]",
            "test_final_gate_run.py::test_a_buy_settled_cash_doesnt_cover_is_skipped_and_its_round_trip_sell_with_it[short]",
        ),
    ),
    Mutation(
        "StockSection._held_quote keeps `if not isinstance(exc, UnknownSymbolError):`",
        "stock_section:StockSection._held_quote",
        "if not isinstance(exc, UnknownSymbolError):",
        "if False:",
        (
            "test_final_gate_run.py::test_a_failed_read_skips_its_orders_as_not_read_and_the_run_goes_on[held-stock]",
        ),
    ),
    Mutation(
        "StockSection._penny_round_trip keeps `if self._held_back(step):`",
        "stock_section:StockSection._penny_round_trip",
        "if self._held_back(step):",
        "if False:",
        (
            "test_final_gate_outcomes.py::test_a_held_round_trip_counts_as_skipped",
            "test_final_gate_run.py::test_the_day_trade_plan_holds_the_later_round_trip_first_on_margin_only[margin-3]",
            "test_final_gate_selection.py::test_a_pass_whose_chosen_section_left_a_step_unrun_keeps_the_tag[held]",
        ),
    ),
    Mutation(
        "StockSection._penny_round_trip keeps `self._desk.check_session(step)`",
        "stock_section:StockSection._penny_round_trip",
        "self._desk.check_session(step)",
        "None",
        (
            "test_final_gate_run.py::test_a_step_outside_its_session_is_skipped_with_its_round_trip_sell[closed-today]",
            "test_final_gate_run.py::test_a_failed_market_hours_read_skips_each_session_step_as_not_read",
            "test_final_gate_selection.py::test_a_pass_whose_chosen_section_left_a_step_unrun_keeps_the_tag[after-hours]",
        ),
    ),
    Mutation(
        "StockSection._penny_round_trip keeps `self._desk.check_cash(most)`",
        "stock_section:StockSection._penny_round_trip",
        "self._desk.check_cash(most)",
        "None",
        (
            "test_final_gate_money_paths.py::test_a_buy_shows_and_checks_the_cash_for_the_most_a_re_price_may_cost[penny round trip buy]",
            "test_final_gate_run.py::test_a_buy_settled_cash_doesnt_cover_is_skipped_and_its_round_trip_sell_with_it[short]",
        ),
    ),
    Mutation(
        "StockSection._stock_quote keeps `if quote.bid_price is None or quote.ask_price is None:`",
        "stock_section:StockSection._stock_quote",
        "if quote.bid_price is None or quote.ask_price is None:",
        "if False:",
        (
            "test_final_gate_run.py::test_an_order_without_the_quote_its_check_needs_is_skipped_and_the_run_goes_on[buy-limit-no-bid]",
        ),
    ),
    Mutation(
        "StockSection._stop_limit_buy keeps `self._desk.check_cash(most)`",
        "stock_section:StockSection._stop_limit_buy",
        "self._desk.check_cash(most)",
        "None",
        (
            "test_final_gate_money_paths.py::test_a_buy_shows_and_checks_the_cash_for_the_most_a_re_price_may_cost[stop-limit buy]",
            "test_final_gate_outcomes.py::test_a_held_round_trip_counts_as_skipped",
            "test_final_gate_run.py::test_a_buy_settled_cash_doesnt_cover_is_skipped_and_its_round_trip_sell_with_it[short]",
        ),
    ),
    Mutation(
        "TransferSection._end keeps `if isinstance(transferred.then, Stops):`",
        "transfer_section:TransferSection._end",
        "if isinstance(transferred.then, Stops):",
        "if False:",
        (
            "test_final_gate_internal_transfer.py::test_a_record_not_naming_the_gate_then_the_second_account_stops_the_run[another-receiver]",
            "test_final_gate_internal_transfer.py::test_a_record_whose_amount_isnt_the_dollar_sent_stops_the_run[more]",
            "test_final_gate_internal_transfer.py::test_a_history_the_library_cant_read_after_the_transfer_stops_the_run",
        ),
    ),
    Mutation(
        "TransferSection._end keeps `if isinstance(transferred.then, NeedsFullLogin):`",
        "transfer_section:TransferSection._end",
        "if isinstance(transferred.then, NeedsFullLogin):",
        "if False:",
        (
            "test_final_gate_internal_transfer.py::test_a_full_login_needed_stops_the_run_with_the_setup_message[at-the-read-back]",
            "test_final_gate_withdrawal.py::test_a_full_login_needed_at_the_withdrawals_read_back_says_the_dollar_may_have_moved",
        ),
    ),
    Mutation(
        "TransferSection._unmark_moved keeps `self._desk.ledger.moved.remove(step.name)`",
        "transfer_section:TransferSection._unmark_moved",
        "self._desk.ledger.moved.remove(step.name)",
        "None",
        (
            "test_final_gate_crypto.py::test_the_full_run_gives_the_tables_step_lines_in_order_one_request_per_step",
            "test_final_gate_crypto.py::test_the_full_run_with_the_xsp_buy_rejected_ends_on_its_result_and_reason_line",
            "test_final_gate_deposit.py::test_a_full_login_needed_at_the_deposit_stops_with_the_setup_message",
        ),
    ),
    Mutation(
        "WatchlistSection._check_alone keeps `self._check_made()`",
        "watchlists:WatchlistSection._check_alone",
        "self._check_made()",
        "None",
        (
            "test_final_gate_watchlists.py::test_a_declined_create_sends_nothing_and_skips_the_rest",
            "test_final_gate_watchlists.py::test_a_refused_create_is_its_answer_and_leaves_nothing_open",
            "test_final_gate_watchlists.py::test_a_create_that_never_connected_made_nothing",
        ),
    ),
    Mutation(
        "WatchlistSection._create keeps `self._desk.ledger.still_open.add(step.name)`",
        "watchlists:WatchlistSection._create",
        "self._desk.ledger.still_open.add(step.name)",
        "None",
        (
            "test_final_gate_watchlists.py::test_an_accepted_duplicate_leaves_both_lists_for_the_owner_and_skips_the_rest",
            "test_final_gate_watchlists.py::test_a_declined_delete_lists_the_list_still_open",
        ),
    ),
    Mutation(
        "WatchlistSection._create keeps `self._desk.ledger.still_open.remove(step.name)`",
        "watchlists:WatchlistSection._create",
        "self._desk.ledger.still_open.remove(step.name)",
        "None",
        (
            "test_final_gate_watchlists.py::test_a_refused_create_is_its_answer_and_leaves_nothing_open",
            "test_final_gate_watchlists.py::test_a_create_that_never_connected_made_nothing",
        ),
    ),
    Mutation(
        "WatchlistSection._delete keeps `self._check_alone()`",
        "watchlists:WatchlistSection._delete",
        "self._check_alone()",
        "None",
        (
            "test_final_gate_watchlists.py::test_an_accepted_duplicate_leaves_both_lists_for_the_owner_and_skips_the_rest",
            "test_final_gate_watchlists.py::test_a_declined_create_sends_nothing_and_skips_the_rest",
            "test_final_gate_watchlists.py::test_a_refused_create_is_its_answer_and_leaves_nothing_open",
        ),
    ),
    Mutation(
        "WatchlistSection._duplicate keeps `self._check_made()`",
        "watchlists:WatchlistSection._duplicate",
        "self._check_made()",
        "None",
        ("test_final_gate_watchlists.py::test_a_declined_create_sends_nothing_and_skips_the_rest",),
    ),
    Mutation(
        "WatchlistSection._duplicate keeps `self._desk.ledger.still_open.add(step.name)`",
        "watchlists:WatchlistSection._duplicate",
        "self._desk.ledger.still_open.add(step.name)",
        "None",
        (
            "test_final_gate_watchlists.py::test_an_accepted_duplicate_leaves_both_lists_for_the_owner_and_skips_the_rest",
        ),
    ),
    Mutation(
        "WatchlistSection._duplicate keeps `self._desk.ledger.still_open.remove(step.name)`",
        "watchlists:WatchlistSection._duplicate",
        "self._desk.ledger.still_open.remove(step.name)",
        "None",
        (
            "test_final_gate_outcomes.py::test_the_approve_all_run_takes_every_step_past_its_approval",
            "test_final_gate_run.py::test_no_listed_account_number_is_printed_unmasked_anywhere_in_a_full_run",
            "test_final_gate_watchlists.py::test_the_list_is_created_its_duplicate_refused_then_renamed_and_deleted",
        ),
    ),
    Mutation(
        "WatchlistSection._failure keeps `if is_refusal(error):`",
        "watchlists:WatchlistSection._failure",
        "if is_refusal(error):",
        "if False:",
        (
            "test_final_gate_money_paths.py::test_a_step_reviewed_as_moving_no_money_sends_no_money_request[watchlist duplicate create]",
            "test_final_gate_outcomes.py::test_the_approve_all_run_takes_every_step_past_its_approval",
            "test_final_gate_run.py::test_no_listed_account_number_is_printed_unmasked_anywhere_in_a_full_run",
        ),
    ),
    Mutation(
        "WatchlistSection._made_none keeps `self._desk.ledger.still_open.remove(WATCHLIST_CREATE.name)`",
        "watchlists:WatchlistSection._made_none",
        "self._desk.ledger.still_open.remove(WATCHLIST_CREATE.name)",
        "None",
        (
            "test_final_gate_outcomes.py::test_the_approve_all_run_takes_every_step_past_its_approval",
            "test_final_gate_run.py::test_no_listed_account_number_is_printed_unmasked_anywhere_in_a_full_run",
            "test_final_gate_watchlists.py::test_the_list_is_created_its_duplicate_refused_then_renamed_and_deleted",
        ),
    ),
    Mutation(
        "WatchlistSection._rename keeps `self._check_alone()`",
        "watchlists:WatchlistSection._rename",
        "self._check_alone()",
        "None",
        (
            "test_final_gate_watchlists.py::test_an_accepted_duplicate_leaves_both_lists_for_the_owner_and_skips_the_rest",
            "test_final_gate_watchlists.py::test_a_declined_create_sends_nothing_and_skips_the_rest",
        ),
    ),
    Mutation(
        "_read_back keeps `if words == ACCOUNT_DIFFERS:`",
        "withdrawal:_read_back",
        "if words == ACCOUNT_DIFFERS:",
        "if False:",
        (
            "test_final_gate_withdrawal.py::test_a_withdrawal_read_back_from_another_account_stops_the_run[account-id]",
        ),
    ),
    Mutation(
        "_read_back keeps `if words == ACCOUNT_NOT_SHOWN:`",
        "withdrawal:_read_back",
        "if words == ACCOUNT_NOT_SHOWN:",
        "if False:",
        (
            "test_final_gate_withdrawal.py::test_a_withdrawal_whose_account_isnt_shown_fails_the_step_and_the_run[no-account]",
        ),
    ),
    Mutation(
        "run_withdrawal keeps `if isinstance(ready, TransferSkip):`",
        "withdrawal:run_withdrawal",
        "if isinstance(ready, TransferSkip):",
        "if False:",
        (
            "test_final_gate_withdrawal.py::test_a_withdrawal_its_checks_refuse_is_skipped_with_nothing_sent_and_no_screen[no-link]",
        ),
    ),
    Mutation(
        "_read_back keeps `clock.now() >= deadline`",
        "internal_transfer:_read_back",
        "clock.now() >= deadline",
        "clock.now() >= deadline + 3600",
        (
            "test_final_gate_internal_transfer.py::test_the_record_read_back_answers_only_when_completed[pending-too-long]",
        ),
    ),
    Mutation(
        "OrderDesk.await_state keeps `if self._clock.now() >= deadline:`",
        "orders:OrderDesk.await_state",
        "if self._clock.now() >= deadline:",
        "if self._clock.now() >= deadline + 3600:",
        (
            "test_final_gate_run.py::test_an_order_not_cancelled_when_the_wait_ends_stops_listing_it_still_open",
            "test_final_gate_run.py::test_a_round_trip_order_unfilled_when_its_wait_ends_stops_listing_it_open",
        ),
    ),
    Mutation(
        "CryptoTradingApiSection._cancel_and_read_back keeps `if self._clock.now() >= deadline:`",
        "crypto_trading_api:CryptoTradingApiSection._cancel_and_read_back",
        "if self._clock.now() >= deadline:",
        "if self._clock.now() >= deadline + 60:",
        (
            "test_final_gate_crypto_trading_api.py::test_a_cancel_the_order_never_shows_stops_when_its_wait_ends_with_the_order_open",
        ),
    ),
    Mutation(
        "_with_id keeps `if record.id == transfer_id`",
        "internal_transfer:_with_id",
        "if record.id == transfer_id",
        "if True",
        (
            "test_final_gate_internal_transfer.py::test_a_record_of_another_transfer_between_the_same_accounts_isnt_read_as_this_one",
        ),
    ),
    Mutation(
        "_link_or_reason keeps `return link if withdrawable(account) else TransferSkip(CASH_SHORT)`",
        "withdrawal:_link_or_reason",
        "return link if withdrawable(account) else TransferSkip(CASH_SHORT)",
        "return link",
        (
            "test_final_gate_withdrawal.py::test_a_withdrawal_its_checks_refuse_is_skipped_with_nothing_sent_and_no_screen[under-a-dollar]",
            "test_final_gate_withdrawal.py::test_a_withdrawal_its_checks_refuse_is_skipped_with_nothing_sent_and_no_screen[not-reported]",
        ),
    ),
    Mutation(
        "restamp_signed keeps `or request.url.host != OFFICIAL_API_HOST`",
        "crypto_trading_api:restamp_signed",
        " or request.url.host != OFFICIAL_API_HOST",
        "",
        (
            "test_final_gate_crypto_trading_api.py::test_a_restamp_leaves_a_request_it_didnt_sign_unchanged[another-host]",
        ),
    ),
    Mutation(
        'restamp_signed keeps `"x-signature" not in request.headers or`',
        "crypto_trading_api:restamp_signed",
        '"x-signature" not in request.headers or ',
        "",
        (
            "test_final_gate_crypto_trading_api.py::test_a_restamp_leaves_a_request_it_didnt_sign_unchanged[unsigned]",
        ),
    ),
    Mutation(
        "Gate.armed refuses a resend unless asked to let it pass",
        "gate:Gate.armed",
        "resend: bool = False,",
        "resend: bool = True,",
        ("test_final_gate_deposit.py::test_armed_refuses_its_identical_resend_by_default",),
    ),
    Mutation(
        "StockSection._held_back keeps `>= self._trips_allowed`",
        "stock_section:StockSection._held_back",
        ">= self._trips_allowed",
        "> self._trips_allowed",
        (
            "test_final_gate_outcomes.py::test_a_held_round_trip_counts_as_skipped",
            "test_final_gate_run.py::test_the_day_trade_plan_holds_the_later_round_trip_first_on_margin_only[margin-2]",
        ),
    ),
    Mutation(
        "CryptoTradingApiSection._duplicate keeps `self._check_open(step, placed)`",
        "crypto_trading_api:CryptoTradingApiSection._duplicate",
        "self._check_open(step, placed)",
        "None",
        (
            "test_final_gate_crypto_trading_api.py::test_each_order_answered_in_a_state_other_than_open_stops_with_it_still_open[the-duplicates-second-order]",
        ),
    ),
    Mutation(
        "CryptoTradingApiSection._stop_loss keeps `self._check_open(step, placed)`",
        "crypto_trading_api:CryptoTradingApiSection._stop_loss",
        "self._check_open(step, placed)",
        "None",
        (
            "test_final_gate_crypto_trading_api.py::test_each_order_answered_in_a_state_other_than_open_stops_with_it_still_open[a-stop-loss-buy]",
        ),
    ),
    Mutation(
        "ProductSection._order keeps `if not order_id:`",
        "product_section:ProductSection._order",
        "if not order_id:",
        "if False:",
        (
            "test_final_gate_products.py::test_a_product_order_answered_without_an_id_stops_with_it_still_open",
        ),
    ),
    Mutation(
        "SpreadSection._rest keeps `if state in FILLED_STATES:`",
        "spread_section:SpreadSection._rest",
        "if state in FILLED_STATES:",
        "if False:",
        (
            "test_final_gate_spreads.py::test_a_filled_quantity_outranks_the_state_word_and_stops_the_run[cancelled-filled]",
            "test_final_gate_spreads.py::test_a_filled_quantity_outranks_the_state_word_and_stops_the_run[rejected-filled]",
            "test_final_gate_spreads.py::test_a_filled_quantity_outranks_the_state_word_and_stops_the_run[filled]",
        ),
    ),
    Mutation(
        "CryptoTradingApiSection._cancel_and_read_back keeps `if filled is not None and filled > 0:`",
        "crypto_trading_api:CryptoTradingApiSection._cancel_and_read_back",
        "if filled is not None and filled > 0:",
        "if False:",
        (
            "test_final_gate_crypto_trading_api.py::"
            "test_a_cancelled_order_that_part_filled_stops_as_a_round_trip_unfinished",
        ),
    ),
    Mutation(
        'Gate._discard_typed_ahead keeps `if sys.platform == "win32":`',
        "gate:Gate._discard_typed_ahead",
        'if sys.platform == "win32":',
        "if False:",
        (f"{GATE}::test_on_windows_the_gate_shows_no_screen_it_cant_clear_typed_ahead_input_for",),
    ),
    Mutation(
        "_Run._confirm keeps `raise Stop(CONFIRMATION.name, str(error)) from None`",
        "run:_Run._confirm",
        "raise Stop(CONFIRMATION.name, str(error)) from None",
        "raise",
        (
            "test_final_gate_confirmation.py::"
            "test_a_windows_terminal_stops_the_run_at_the_confirmation_with_nothing_sent",
        ),
    ),
    Mutation(
        "a refusal check runs its call with the gate refusing every request",
        "bank_link:refusal_check",
        "with gate.refusing():",
        "with gate.armed(account.screen(step.name)):",
        (
            "test_final_gate_deposit.py::test_a_refusal_check_whose_call_tries_to_send_is_refused_by_the_gate_and_stops_the_run[deposit]",
            "test_final_gate_deposit.py::test_a_refusal_check_whose_call_tries_to_send_is_refused_by_the_gate_and_stops_the_run[withdrawal]",
        ),
    ),
    Mutation(
        "a declined refusal check calls nothing",
        "bank_link:refusal_check",
        "return StepEnd(DECLINED)",
        "pass",
        (
            "test_final_gate_deposit.py::test_a_declined_refusal_check_calls_nothing[$1 deposit]",
            "test_final_gate_deposit.py::test_a_declined_refusal_check_calls_nothing[$1 withdrawal]",
        ),
    ),
    Mutation(
        "only the library's refusal of another account passes the refusal check",
        "bank_link:refusal_check",
        "if type(exc) is ValueError and exc.args == (NOT_DEFAULT_MESSAGE,):",
        "if isinstance(exc, ValueError):",
        (
            "test_final_gate_deposit.py::test_an_ira_gate_account_other_than_the_default_stops_on_the_librarys_ira_refusal[deposit]",
            "test_final_gate_deposit.py::test_an_ira_gate_account_other_than_the_default_stops_on_the_librarys_ira_refusal[withdrawal]",
        ),
    ),
    Mutation(
        "a listing with no single default gives no default-account transfer",
        "bank_link:refusal_check",
        "return StepEnd(skipped(NO_SINGLE_DEFAULT))",
        "return StepEnd(Outcome(RAISED_BEFORE_SENDING))",
        (
            "test_final_gate_deposit.py::test_without_a_single_default_the_check_is_skipped_and_no_default_account_deposit_is_tried",
        ),
    ),
    Mutation(
        "another error in a refusal check stops the run",
        "bank_link:refusal_check",
        "then=Stops(error_kind(exc)),",
        "",
        (
            "test_final_gate_deposit.py::test_another_error_in_a_refusal_check_stops_the_run_on_its_kind[deposit]",
            "test_final_gate_deposit.py::test_another_error_in_a_refusal_check_stops_the_run_on_its_kind[withdrawal]",
        ),
    ),
    Mutation(
        "a refusal check whose call answers stops the run",
        "bank_link:refusal_check",
        "return StepEnd(Outcome(ANSWERED, Ran.UNANSWERED), then=Stops(NOT_DEFAULT_ANSWERED))",
        "return StepEnd(Outcome(RAISED_BEFORE_SENDING))",
        (
            "test_final_gate_deposit.py::test_a_refusal_check_whose_call_answers_stops_the_run_as_a_library_finding[deposit]",
            "test_final_gate_deposit.py::test_a_refusal_check_whose_call_answers_stops_the_run_as_a_library_finding[withdrawal]",
        ),
    ),
    Mutation(
        "the gate's default rule takes the only listed account",
        "bank_link:default_account",
        "if len(accounts) == 1:",
        "if False:",
        (
            "test_final_gate_deposit.py::test_the_gate_picks_the_default_the_library_picks[one-unmarked]",
            "test_final_gate_deposit.py::test_the_gate_picks_the_default_the_library_picks[one-null]",
        ),
    ),
    Mutation(
        "the gate's default rule needs exactly one marked account",
        "bank_link:default_account",
        "if len(marked) != 1:",
        "if not marked:",
        (
            "test_final_gate_deposit.py::test_the_gate_picks_the_default_the_library_picks[two-marked]",
        ),
    ),
    Mutation(
        "a default gate account sends its bank transfers on itself",
        "bank_link:bank_default",
        "if number == gate_number:",
        "if False:",
        (
            "test_final_gate_deposit.py::test_bank_default_names_the_default_or_why_there_is_none",
            "test_final_gate_deposit.py::test_an_approved_deposit_sends_one_post_to_the_gate_account_as_its_screen_shows",
        ),
    ),
    Mutation(
        "a gate account other than the default gets the refusal check",
        "transfer_section:TransferSection._bank_transfer",
        "if default is None:",
        "if True:",
        ("test_final_gate_deposit.py::test_a_declined_default_account_deposit_sends_nothing",),
    ),
    Mutation(
        "only the expected refusal lets the default account's transfer follow",
        "transfer_section:TransferSection._bank_transfer",
        "if checked.outcome != Outcome(RAISED_BEFORE_SENDING):",
        "if False:",
        (
            "test_final_gate_deposit.py::test_a_declined_refusal_check_offers_no_default_account_transfer",
            "test_final_gate_deposit.py::test_an_unexpected_refusal_check_outcome_runs_no_default_account_transfer",
        ),
    ),
    Mutation(
        "a stop at a bank transfer's default-account row counts against that row",
        "transfer_section:TransferSection._bank_transfer",
        "self._on_row(row)",
        "None",
        (
            cell("$1 deposit (default account) deposit", "lost-session"),
            cell("$1 withdrawal (default account) withdraw", "lost-session"),
        ),
    ),
    Mutation(
        "a bank transfer's default-account row sends on the default account",
        "transfer_section:TransferSection._bank_transfer",
        "self._transfer(row, send, default.account)",
        "self._transfer(row, send)",
        (
            "test_final_gate_deposit.py::test_a_refused_default_account_deposit_is_rejected_with_its_reason",
        ),
    ),
    Mutation(
        "a deposit recorded against another account stops the run",
        "deposit:run_deposit",
        "if elsewhere:",
        "if False:",
        (
            "test_final_gate_deposit.py::test_a_default_gate_accounts_deposit_recorded_against_another_account_stops_the_run",
            "test_final_gate_deposit.py::test_a_default_account_deposit_recorded_against_another_account_stops_the_run",
        ),
    ),
    Mutation(
        "a withdrawal the library refuses for naming another account stops the run",
        "withdrawal:run_withdrawal",
        "if refused_for_another_account(record.error, account.number):",
        "if False:",
        (
            "test_final_gate_withdrawal.py::test_a_withdrawal_the_library_refuses_for_naming_another_account_stops_the_run[account-id]",
            "test_final_gate_withdrawal.py::test_a_default_account_withdrawal_recorded_against_another_account_stops_the_run",
        ),
    ),
    Mutation(
        "the raw v2 limit buy's cost",
        "crypto_trading_api:CryptoTradingApiSection._limit_figures",
        "most = most_limit(price, smallest)",
        f"most = most_limit(price, smallest){CENT_LESS}",
        (f"{COST}[raw v2 limit]",),
    ),
    Mutation(
        "a refusal of the raw v2 limit buy stops the run with the order listed",
        "crypto_trading_api:CryptoTradingApiSection._raw_limit_buy",
        "refusal_means=_RefusalMeans.MAYBE_PLACED,",
        "refusal_means=_RefusalMeans.NO_ANSWER,",
        (
            "test_final_gate_crypto_trading_api.py::test_a_refused_raw_v2_limit_buy_prints_its_masked_reason_and_stops_with_the_order_listed",
            cell("crypto API raw v2 limit buy raw v2 limit", "400"),
        ),
    ),
    Mutation(
        "a refusal stops the run where the step takes it as maybe placed",
        "crypto_trading_api:CryptoTradingApiSection._place",
        "if sent.may_have_been_taken or (maybe_placed and is_refusal(exc)):",
        "if sent.may_have_been_taken:",
        (
            "test_final_gate_crypto_trading_api.py::test_a_refused_raw_v2_limit_buy_prints_its_masked_reason_and_stops_with_the_order_listed",
            cell("crypto API raw v2 limit buy raw v2 limit", "400"),
        ),
    ),
    Mutation(
        "a raw v2 limit buy's stop on its send says to check the app",
        "crypto_trading_api:CryptoTradingApiSection._place",
        'self._stop(step, f"{cause}; {CHECK_THE_APP}" if maybe_placed else cause)',
        "self._stop(step, cause)",
        (
            "test_final_gate_crypto_trading_api.py::test_a_refused_raw_v2_limit_buy_prints_its_masked_reason_and_stops_with_the_order_listed",
            "test_final_gate_crypto_trading_api.py::test_a_raw_v2_limit_buy_that_may_have_been_placed_stops_the_run_and_stays_listed_open[500]",
        ),
    ),
    Mutation(
        "the raw v2 limit buy is sent only with the account's number",
        "crypto_trading_api:CryptoTradingApiSection._raw_limit_buy",
        "if not number:",
        "if False:",
        (
            "test_final_gate_crypto_trading_api.py::test_a_raw_v2_limit_buy_whose_account_read_holds_no_number_skips_unsent",
        ),
    ),
    Mutation(
        "a raw v2 answer with no order id stops with the order listed",
        "crypto_trading_api:CryptoTradingApiSection._raw_limit_buy",
        "if order_id is None:",
        "if False:",
        (
            "test_final_gate_crypto_trading_api.py::test_a_raw_v2_answer_with_no_order_id_stops_the_run_and_stays_listed_open[no id]",
            "test_final_gate_crypto_trading_api.py::test_a_raw_v2_answer_with_no_order_id_stops_the_run_and_stays_listed_open[string]",
        ),
    ),
    Mutation(
        "a raw v2 answer not naming the client order id sent stops with the order listed",
        "crypto_trading_api:CryptoTradingApiSection._raw_limit_buy",
        "if order.client_order_id != client_order_id:",
        "if False:",
        (
            "test_final_gate_crypto_trading_api.py::test_a_raw_v2_answer_not_naming_the_client_order_id_sent_stops_and_stays_listed_open[other client id]",
            "test_final_gate_crypto_trading_api.py::test_a_raw_v2_answer_not_naming_the_client_order_id_sent_stops_and_stays_listed_open[no client id]",
        ),
    ),
    Mutation(
        "a raw v2 answer's id that isn't a UUID counts as no order id",
        "crypto_trading_api:_raw_order",
        "(order_id if shaped else None)",
        "(order_id or None)",
        (
            "test_final_gate_crypto_trading_api.py::test_a_raw_v2_answer_with_no_order_id_stops_the_run_and_stays_listed_open[slash id]",
            "test_final_gate_crypto_trading_api.py::test_a_raw_v2_answer_with_no_order_id_stops_the_run_and_stays_listed_open[word id]",
        ),
    ),
    Mutation(
        "a raw v2 order answered in a state other than open is cancelled anyway",
        "crypto_trading_api:CryptoTradingApiSection._read_or_stop_before_cancel",
        """seen.append(f"{state or 'no state'} when placed")""",
        """self._stop(step, f"{state} when placed")""",
        (
            "test_final_gate_crypto_trading_api.py::test_a_raw_v2_order_answered_in_a_state_neither_open_nor_ended_is_cancelled_anyway[pending]",
            "test_final_gate_crypto_trading_api.py::test_a_raw_v2_order_answered_in_a_state_neither_open_nor_ended_is_cancelled_anyway[queued]",
        ),
    ),
    Mutation(
        "a raw v2 order not read before its cancel is cancelled anyway",
        "crypto_trading_api:CryptoTradingApiSection._read_or_stop_before_cancel",
        "seen.append(before)",
        "self._stop(step, before)",
        (
            "test_final_gate_crypto_trading_api.py::test_a_raw_v2_order_not_read_before_its_cancel_is_cancelled_anyway",
            "test_final_gate_crypto_trading_api.py::test_a_raw_v2_order_no_read_finds_is_cancelled_then_stops_named_and_still_open",
            cell("crypto API raw v2 limit buy raw v2 limit", "read-500"),
        ),
    ),
    Mutation(
        "a raw v2 order read in a state neither open nor ended before its cancel is cancelled anyway",
        "crypto_trading_api:CryptoTradingApiSection._read_or_stop_before_cancel",
        """seen.append(f"{found} before its cancel")""",
        """self._stop(step, f"{found} before its cancel")""",
        (
            "test_final_gate_crypto_trading_api.py::test_a_raw_v2_order_found_pending_before_its_cancel_is_cancelled_anyway",
            "test_final_gate_crypto_trading_api.py::test_a_raw_v2_order_found_part_filled_before_its_cancel_is_cancelled_then_left_to_sell_back",
            "test_final_gate_crypto_trading_api.py::test_a_raw_v2_order_answered_in_a_state_neither_open_nor_ended_is_cancelled_anyway[pending]",
        ),
    ),
    Mutation(
        "a raw v2 order read ended or filled before its cancel stops uncancelled, listing what it leaves",
        "crypto_trading_api:CryptoTradingApiSection._read_or_stop_before_cancel",
        "if found in _ENDED:",
        "if False:",
        (
            "test_final_gate_crypto_trading_api.py::test_a_raw_v2_order_answered_and_read_ended_or_filled_stops_uncancelled_listing_what_it_leaves[filled]",
            "test_final_gate_crypto_trading_api.py::test_a_raw_v2_order_answered_and_read_ended_or_filled_stops_uncancelled_listing_what_it_leaves[canceled]",
            "test_final_gate_crypto_trading_api.py::test_a_raw_v2_order_answered_and_read_ended_or_filled_stops_uncancelled_listing_what_it_leaves[failed]",
            "test_final_gate_crypto_trading_api.py::test_a_raw_v2_order_found_filled_before_its_cancel_stops_as_a_round_trip_unfinished",
        ),
    ),
    Mutation(
        "each stop of the raw v2 limit buy names its client order id",
        "crypto_trading_api:CryptoTradingApiSection._stop",
        'cause if named is None else f"{cause}, client order id {named}"',
        "cause",
        (
            "test_final_gate_crypto_trading_api.py::test_a_raw_v2_limit_buy_that_may_have_been_placed_stops_the_run_and_stays_listed_open[timeout]",
            "test_final_gate_crypto_trading_api.py::test_a_raw_v2_answer_with_no_order_id_stops_the_run_and_stays_listed_open[no id]",
            "test_final_gate_crypto_trading_api.py::test_a_raw_v2_order_no_read_finds_is_cancelled_then_stops_named_and_still_open",
            "test_final_gate_crypto_trading_api.py::test_a_raw_v2_cancel_that_fails_stops_with_the_order_still_open",
        ),
    ),
    Mutation(
        "every later screen and reason line masks the official API account's number",
        "crypto_trading_api:CryptoTradingApiSection._read_and_mask_account_covering",
        "self._desk.mask_also(account.account_number, API_ACCOUNT_LABEL)",
        "None",
        (
            f"{API_MASK}[space slash plus]",
            f"{API_MASK}[encoded holds it]",
        ),
    ),
    Mutation(
        "every later screen and reason line masks the official API account's number as the raw "
        "step's query encodes it",
        "crypto_trading_api:CryptoTradingApiSection._read_and_mask_account_covering",
        "self._desk.mask_also(quote_plus(account.account_number), API_ACCOUNT_LABEL)",
        "None",
        (
            f"{API_MASK}[space slash plus]",
            f"{API_MASK}[encoded holds it]",
        ),
    ),
)

INVENTORY: Final[tuple[str, ...]] = (
    "bank_link:account_outcome",
    "bank_link:bank_default",
    "bank_link:default_account",
    "bank_link:refusal_check",
    "bank_link:refused_for_another_account",
    "bank_link:transfer_error",
    "bank_link:usable_link",
    "crypto:CryptoSection._account_exists",
    "crypto:CryptoSection._far_price",
    "crypto:CryptoSection._limit_buy",
    "crypto:CryptoSection._limit_figures",
    "crypto:CryptoSection._no_crypto_account_check",
    "crypto:CryptoSection._round_trip",
    "crypto:CryptoSection._round_trip_cost",
    "crypto_trading_api:CryptoTradingApiSection._cancel",
    "crypto_trading_api:CryptoTradingApiSection._cancel_and_read_back",
    "crypto_trading_api:CryptoTradingApiSection._check_keys",
    "crypto_trading_api:CryptoTradingApiSection._check_open",
    "crypto_trading_api:CryptoTradingApiSection._cookie_check",
    "crypto_trading_api:CryptoTradingApiSection._duplicate",
    "crypto_trading_api:CryptoTradingApiSection._far",
    "crypto_trading_api:CryptoTradingApiSection._first",
    "crypto_trading_api:CryptoTradingApiSection._limit_buy",
    "crypto_trading_api:CryptoTradingApiSection._limit_figures",
    "crypto_trading_api:CryptoTradingApiSection._load_keys",
    "crypto_trading_api:CryptoTradingApiSection._order_states",
    "crypto_trading_api:CryptoTradingApiSection._place",
    "crypto_trading_api:CryptoTradingApiSection._raw_limit_buy",
    "crypto_trading_api:CryptoTradingApiSection._read_and_mask_account_covering",
    "crypto_trading_api:CryptoTradingApiSection._read_or_stop_before_cancel",
    "crypto_trading_api:CryptoTradingApiSection._stop",
    "crypto_trading_api:CryptoTradingApiSection._stop_figures",
    "crypto_trading_api:CryptoTradingApiSection._stop_loss",
    "crypto_trading_api:CryptoTradingApiSection._stop_on_state",
    "crypto_trading_api:_raw_order",
    "crypto_trading_api:restamp_signed",
    "deposit:run_deposit",
    "gate:Gate._check_armed",
    "gate:Gate._discard_typed_ahead",
    "gate:Gate._open",
    "gate:Gate.armed",
    "gate:Gate.ask",
    "gate:Gate.cancelling",
    "gate:Gate.check",
    "gate:Gate.guard",
    "gate:GatedTransport.handle_request",
    "gate:_is_cancel_of",
    "gate:_is_refresh",
    "gate:_is_token_request",
    "gate:window_approved",
    "internal_transfer:_failed",
    "internal_transfer:_mismatch",
    "internal_transfer:_read_back",
    "internal_transfer:_with_id",
    "internal_transfer:failed_transfer",
    "internal_transfer:run_internal_transfer",
    "internal_transfer:second_account",
    "option_section:OptionSection._far_option_order",
    "option_section:OptionSection._option_figures",
    "option_section:OptionSection._usable",
    "option_section:OptionSection._xsp_ready",
    "option_section:OptionSection._xsp_rest",
    "orders:OrderDesk._await_release",
    "orders:OrderDesk.await_state",
    "orders:OrderDesk.cancel_option",
    "orders:OrderDesk.cancel_read",
    "orders:OrderDesk.cash_short",
    "orders:OrderDesk.check_cash",
    "orders:OrderDesk.check_far",
    "orders:OrderDesk.check_none_open",
    "orders:OrderDesk.check_session",
    "orders:OrderDesk.check_terminal",
    "orders:OrderDesk.fail",
    "orders:OrderDesk.filled",
    "orders:OrderDesk.place",
    "orders:OrderDesk.record_failure",
    "orders:OrderDesk.record_surprise",
    "orders:OrderDesk.rest_order",
    "orders:OrderDesk.round_trip",
    "orders:OrderDesk.send",
    "orders:OrderDesk.send_cancel",
    "orders:cash_short_of",
    "orders:held_back",
    "orders:refusal_ending",
    "output:closing_lines",
    "output:stop_lines",
    "picks:far_call",
    "picks:off_tick_pair",
    "picks:schedule_price",
    "product_section:ProductSection._figures",
    "product_section:ProductSection._order",
    "refusals:is_refusal",
    "refusals:refuses_the_request",
    "refusals:sent_nothing",
    "run:_Run._check_internal_left",
    "run:_Run._confirm",
    "run:_Run._gate_account",
    "run:_Run._read_account",
    "run:_Run._xsp_instrument",
    "safeguards:covers",
    "safeguards:day_trade_count",
    "safeguards:far_bound",
    "safeguards:far_enough",
    "safeguards:fitting_lot",
    "safeguards:fitting_positions",
    "safeguards:most_by_dollar",
    "safeguards:most_crypto_by_dollar",
    "safeguards:most_limit",
    "safeguards:most_market_buy",
    "safeguards:most_option",
    "safeguards:order_state",
    "safeguards:required_id",
    "safeguards:session_open",
    "safeguards:settled_cash",
    "safeguards:stock_round_trips_allowed",
    "safeguards:tradable_stock",
    "sending:NotSent.may_have_been_taken",
    "sending:send_once",
    "spread_prices:_fixed_spread_price",
    "spread_prices:most_spread",
    "spread_section:SpreadSection._check_allowed",
    "spread_section:SpreadSection._figures",
    "spread_section:SpreadSection._leg_ids",
    "spread_section:SpreadSection._order",
    "spread_section:SpreadSection._refused",
    "spread_section:SpreadSection._rest",
    "spread_section:SpreadSection._run_spread",
    "spread_section:SpreadSection._usable",
    "spread_section:spreads_allowed",
    "spreads:library_refused",
    "spreads:refusal_answers",
    "stock_section:StockSection._buy_figures",
    "stock_section:StockSection._extended_hours_buy",
    "stock_section:StockSection._far_limit_buy",
    "stock_section:StockSection._far_price",
    "stock_section:StockSection._fractional_cost",
    "stock_section:StockSection._fractional_round_trip",
    "stock_section:StockSection._held_back",
    "stock_section:StockSection._held_quote",
    "stock_section:StockSection._penny_cost",
    "stock_section:StockSection._penny_round_trip",
    "stock_section:StockSection._stock_quote",
    "stock_section:StockSection._stop_limit_buy",
    "transfer_day:in_window",
    "transfer_day:internal_in",
    "transfer_day:internal_today",
    "transfer_result:failed_send",
    "transfer_section:TransferSection._bank_transfer",
    "transfer_section:TransferSection._end",
    "transfer_section:TransferSection._mark_moved",
    "transfer_section:TransferSection._transfer",
    "transfer_section:TransferSection._unmark_moved",
    "watchlists:WatchlistSection._check_alone",
    "watchlists:WatchlistSection._check_made",
    "watchlists:WatchlistSection._create",
    "watchlists:WatchlistSection._delete",
    "watchlists:WatchlistSection._duplicate",
    "watchlists:WatchlistSection._failure",
    "watchlists:WatchlistSection._made_none",
    "watchlists:WatchlistSection._rename",
    "withdrawal:_link_or_reason",
    "withdrawal:_read_back",
    "withdrawal:_with_id",
    "withdrawal:run_withdrawal",
    "withdrawal:withdrawable",
)
"""Each function of the money modules that holds a guard of its own, by ``module:qualname``."""
MONEY_MODULES: Final = (
    "bank_link",
    "crypto",
    "crypto_trading_api",
    "deposit",
    "exact",
    "gate",
    "internal_transfer",
    "option_section",
    "orders",
    "output",
    "picks",
    "product_section",
    "refresh_check",
    "refusals",
    "run",
    "safeguards",
    "sending",
    "spread_prices",
    "spread_section",
    "spreads",
    "stock_section",
    "transfer_day",
    "transfer_result",
    "transfer_section",
    "watchlists",
    "withdrawal",
)
"""The tool's modules each of whose functions is on the inventory or on :data:`EXEMPT`."""
OTHER_MODULES: Final[Mapping[str, str]] = {
    "__main__": "starts the tool on the real terminal, network and clock",
    "attempt": "a try that hands a failure to its caller's handler",
    "command": "parses the command line and starts the run",
    "confirmation": (
        "words the confirmation screen and its planned figures, display only; its approval is "
        "run._Run._confirm's row"
    ),
    "option_reads": "the read-only option checks' reads, which place nothing",
    "picked": "the run's picks as one value, with no function",
    "products": "the product step's declaration and its collector, which send nothing",
    "selection": "chooses which sections a run runs, which moves no money",
    "step_end": "the shapes a step's end takes, with no function",
    "steps": "the table of steps, with no function",
}
"""The tool's other modules, each with why none of its functions guards money."""

EXEMPT: Final[Mapping[str, tuple[str, ...]]] = {
    ("builds an exception, a value, a section or its table of runners, and decides nothing"): (
        "crypto:CryptoSection.__init__",
        "crypto:CryptoSection.runners",
        "crypto_trading_api:CryptoTradingApiSection.__init__",
        "crypto_trading_api:CryptoTradingApiSection._id",
        "crypto_trading_api:CryptoTradingApiSection._replies",
        "crypto_trading_api:CryptoTradingApiSection.runners",
        "gate:Armed.approved",
        "gate:Declined.__init__",
        "gate:Gate.__init__",
        "gate:Gate.stdin",
        "gate:Gate.stdout",
        "gate:GatedTransport.__init__",
        "gate:GatedTransport.close",
        "gate:Refused.__init__",
        "gate:gated_http_client",
        "internal_transfer:SecondAccount.described",
        "option_section:OptionSection.__init__",
        "option_section:OptionSection.runners",
        "orders:OrderDesk.__init__",
        "orders:OrderDesk.gate_account",
        "orders:OrderDesk.mask_also",
        "orders:OrderDesk.options_level",
        "orders:OrderDesk.set_account",
        "orders:RefusedStep.__init__",
        "orders:Skip.__init__",
        "orders:StepList.__bool__",
        "orders:StepList.__contains__",
        "orders:StepList.__init__",
        "orders:StepList.add",
        "orders:StepList.names",
        "orders:StepList.remove",
        "orders:Stop.__init__",
        "product_section:ProductSection.__init__",
        "product_section:ProductSection._products",
        "product_section:ProductSection.rows",
        "refresh_check:RefreshSection.__init__",
        "refresh_check:RefreshSection.runners",
        "run:_Run.__init__",
        "run:_Run._order_sections",
        "run:run",
        "run:run_ended",
        "spread_section:SpreadSection.__init__",
        "spread_section:SpreadSection.runners",
        "spread_section:_legs",
        "stock_section:StockSection.__init__",
        "stock_section:StockSection.runners",
        "transfer_section:TransferSection.__init__",
        "transfer_section:TransferSection._context",
        "transfer_section:TransferSection.runs",
        "watchlists:WatchlistSection.__init__",
        "watchlists:WatchlistSection.runners",
    ),
    (
        "passes its work to a checked path, the gate's window or the desk's send, read, wait, "
        "cancel or stop, and adds no check of its own"
    ): (
        "bank_link:TransferCall.make",
        "crypto_trading_api:CryptoTradingApiSection._cancel_resting",
        "crypto_trading_api:CryptoTradingApiSection._cancelled",
        "crypto_trading_api:CryptoTradingApiSection._restamp",
        "gate:Gate.refusing",
        "gate:_sent",
        "orders:OrderDesk.cancel_order",
        "orders:OrderDesk.end_step",
        "orders:OrderDesk._gate_account",
        "orders:OrderDesk.note_interrupted",
        "orders:OrderDesk.option_quote",
        "orders:OrderDesk.place_spread",
        "orders:OrderDesk.refused",
        "orders:OrderDesk.rest",
        "orders:OrderDesk.screen",
        "orders:OrderDesk.skip",
        "orders:OrderDesk.skip_unless_read",
        "orders:OrderDesk.stop",
        "orders:OrderDesk.stop_with_nothing_open",
        "orders:OrderDesk.stopping",
        "orders:OrderDesk.surprise",
        "orders:OrderDesk.wait_for",
        "orders:OrderDesk.write",
        "orders:OrderDesk.write_rejection",
        "refresh_check:RefreshSection._refresh_after_401",
        "deposit:check_deposit",
        "refresh_check:check_refresh",
        "transfer_section:TransferSection.run_step",
        "withdrawal:check_withdrawal",
    ),
    (
        "runs a step: it prices, checks and sends through the desk, whose checks have rows; "
        "the matrix's cells for each request hold the step's own calls"
    ): (
        "crypto_trading_api:CryptoTradingApiSection._state_filter",
        "option_section:OptionSection._equity_option_buy",
        "option_section:OptionSection._option_buy",
        "option_section:OptionSection._xsp_buy",
        "option_section:OptionSection._xsp_buy_by_contract",
        "option_section:OptionSection._xsp_contract_buy",
        "option_section:OptionSection._xsp_quantity_buy",
        "option_section:OptionSection._xsp_stop_limit_buy",
        "stock_section:StockSection._limit_buy",
        "stock_section:StockSection._limit_buy_trailing_zeros",
        "stock_section:StockSection._limit_sell",
        "stock_section:StockSection._stop_loss_sell",
        "stock_section:StockSection._tax_lot_sell",
        "stock_section:StockSection._trailing_stop_sell",
    ),
    (
        "reads, parses or finds what a check then takes; a failed read skips the step or "
        "stops the run, and no read moves money"
    ): (
        "crypto_trading_api:CryptoTradingApiSection._read",
        "bank_link:sent",
        "crypto:_terms",
        "crypto_trading_api:CryptoTradingApiSection._lists",
        "crypto_trading_api:_changed",
        "crypto_trading_api:_cookies",
        "crypto_trading_api:_count_states",
        "crypto_trading_api:_reaches_app",
        "internal_transfer:_history_not_read",
        "internal_transfer:_not_read_back",
        "internal_transfer:_unproven",
        "orders:filled_quantity",
        "orders:same_state",
        "orders:state_of_order",
        "run:_Run._internal_to",
        "run:_Run._read_history",
        "run:_Run._read_transfers",
        "run:_Run._todays_transfers",
        "run:_Run._utc_today",
        "spread_section:_state",
        "stock_section:StockSection._far_stock_price",
        "stock_section:StockSection._held_stock",
        "stock_section:StockSection._lot_figures",
        "stock_section:StockSection._lots",
        "stock_section:StockSection._open_lot",
        "stock_section:StockSection._positions",
        "stock_section:StockSection._sell_figures",
        "stock_section:StockSection._sellable",
        "stock_section:StockSection._tradable",
        "transfer_day:day_window",
    ),
    (
        "words a line or a screen; what is listed, and why a run stopped, come from rows of "
        "their own"
    ): (
        "bank_link:TransferCall.shown",
        "crypto_trading_api:reply_shape",
        "output:GateAccount.screen",
        "output:_fixed_detail",
        "output:_screen_lines",
        "output:_text_of",
        "output:body_keys",
        "output:call_screen",
        "output:cancel_reply_line",
        "output:error_kind",
        "output:error_with_body_keys",
        "output:failed",
        "output:listing_labels",
        "output:mask_account",
        "output:note_screen",
        "output:reason_line",
        "output:reason_text",
        "output:rejected",
        "output:rejection_lines",
        "output:reply_shape",
        "output:request_screen",
        "output:skipped",
        "output:step_line",
        "refresh_check:refused_outcome",
        "run:_Run._bank_default_shown",
        "run:_Run._round_trips",
        "spreads:state_word",
    ),
    (
        "shows lines on the owner's screen; their words, and what they ask, come from rows of "
        "their own"
    ): ("gate:Gate.show",),
    (
        "picks an instrument or prices an order far from the market; every send checks the "
        "price it sends for distance, and its cost cap and cash, again in checks with rows"
    ): (
        "picks:_first_tradable_series",
        "picks:_narrowest_pair",
        "picks:_none_of",
        "picks:_pair_picks",
        "picks:_pairs_by_gap",
        "picks:_picked",
        "picks:_plain",
        "picks:_priced",
        "picks:_reading",
        "picks:_series",
        "picks:chain_multileg",
        "picks:default",
        "picks:given",
        "picks:nearest_expiration",
        "picks:pick_call",
        "picks:pick_leg",
        "picks:pick_spx_legs",
        "picks:schedule_pair",
        "picks:spread_leg",
        "picks:tradable_on_both",
        "picks:unusable",
        "run:_Run._named_or",
        "run:_Run._pick",
        "run:_Run._pick_spread",
        "run:_Run._pick_spx",
        "safeguards:option_price",
        "safeguards:step_price",
        "safeguards:stock_price",
        "safeguards:with_trailing_zeros",
        "spread_prices:SpreadTicks.at",
        "spread_prices:SpreadTicks.of",
        "spread_prices:TicksAt.every",
        "spread_prices:TicksAt.largest",
        "spread_prices:TicksAt.legs",
        "spread_prices:adverse_spread_quote",
        "spread_prices:held_price",
        "spread_prices:off_tick_spread_price",
        "spread_prices:off_tick_step_price",
        "spread_prices:on_tick_spread_price",
        "spread_prices:price_kept",
        "spread_prices:schedule_spread_price",
        "spread_prices:spread_price",
        "spread_prices:spread_quote",
        "spread_prices:ticked_spread_price",
    ),
    (
        "decides which word answers a spread step, not what is listed: the listing's marks "
        "and the spread's cap have rows"
    ): (
        "spreads:Spread.answered",
        "spreads:Spread.outcome",
        "spreads:_held",
        "spreads:_open",
        "spreads:after_cancel",
        "spreads:answers",
        "spreads:closed_by_robinhood",
        "spreads:read_while",
        "spreads:watch_spread",
    ),
    ("decides whether the passing tag moves or the run fails at its end, which moves no money"): (
        "run:_Run._reach_row",
        "run:_Run._sections_that_sent_nothing",
        "run:_Run.not_run",
    ),
    ("exact Decimal arithmetic the cost figures use; the figures' rows hold it"): (
        "exact:exact_context",
        "exact:off_step",
        "exact:on_step",
        "exact:product",
    ),
    (
        "a watchlist step's write moves no money; its screens and writes are held to their "
        "review in the matrix's NO_MONEY rows"
    ): ("watchlists:WatchlistSection._owner_matches",),
    ("a read-only option check: it places nothing, and a failed read is its line"): (
        "option_section:OptionSection._finder_by_strike",
        "option_section:OptionSection._index_chain",
        "option_section:OptionSection._market_data_batches",
        "option_section:OptionSection._option_read",
        "option_section:OptionSection._order_account_filter",
    ),
    (
        "orders the run's steps and turns each step's end into its line and the run's exit; "
        "what is listed, and the stop's lines, come from rows of their own"
    ): (
        "run:_Run._arrive",
        "run:_Run._closing_lines",
        "run:_Run._run_rows",
        "run:_Run._run_step",
        "run:_Run._run_steps",
        "run:_Run._stop_report",
        "run:_Run.run",
    ),
    (
        "its only guards stop a value a read or a call left out from reaching code that needs it; "
        "weakened, that code raises, and the run's handler stops with its lists written"
    ): (
        "bank_link:not_sent",
        "bank_link:transfer_link",
        "crypto:CryptoSection._market",
        "crypto_trading_api:CryptoTradingApiSection._market",
        "option_section:OptionSection._xsp_contract",
        "run:_Run._read",
        "spread_section:SpreadSection._picked",
    ),
    (
        "gives the confirmation's planned figures, display only; the step reads and prices again "
        "before its own screen"
    ): (
        "crypto:CryptoSection._plan_limit_buy",
        "crypto:CryptoSection._plan_round_trip",
        "crypto:CryptoSection.planners",
        "crypto_trading_api:CryptoTradingApiSection._plan_limit_buy",
        "crypto_trading_api:CryptoTradingApiSection._plan_limit_order",
        "crypto_trading_api:CryptoTradingApiSection._plan_stop_loss",
        "crypto_trading_api:CryptoTradingApiSection._planned",
        "crypto_trading_api:CryptoTradingApiSection.planners",
        "option_section:OptionSection._plan_equity_option_buy",
        "option_section:OptionSection._plan_xsp_buy",
        "option_section:OptionSection._plan_xsp_buy_by_contract",
        "option_section:OptionSection.planners",
        "product_section:ProductSection._planned",
        "product_section:ProductSection.plans",
        "run:_Run._plans",
        "spread_section:SpreadSection._plan_spread",
        "spread_section:SpreadSection.planners",
        "stock_section:StockSection._plan_buy",
        "stock_section:StockSection._plan_round_trip",
        "stock_section:StockSection._plan_sell",
        "stock_section:StockSection._plan_tax_lot_sell",
        "stock_section:StockSection._plan_trailing_stop_sell",
        "stock_section:StockSection.planners",
    ),
    (
        "its only check is the run's terminal check, which the confirmation screen already ran: "
        "the run checks its input once, so this call can't refuse"
    ): (
        "transfer_result:send_transfer",
        "watchlists:WatchlistSection._write",
    ),
}
"""Every other function of the money modules, by why it guards nothing a row could weaken."""


def weakened(mutation: Mutation) -> tuple[object, object]:
    """Build the mutation's weakened function, and give it with the original it replaces."""
    module_name, qualname = mutation.function.split(":")
    module = importlib.import_module(f"{PACKAGE}.{module_name}")
    *owners, name = qualname.split(".")
    owner: Any = module
    for part in owners:
        owner = getattr(owner, part)
    original = cast("object", vars(owner)[name])
    # A property's source is its getter's, decorator included, so it builds a property.
    defined = original.fget if isinstance(original, property) else original
    source = textwrap.dedent(inspect.getsource(cast("Callable[..., object]", defined)))
    found = source.count(mutation.old)
    assert found == 1, f"{mutation.function} holds {mutation.old!r} {found} times"
    namespace: dict[str, Any] = {}
    code = compile(source.replace(mutation.old, mutation.new), module.__file__ or "", "exec")
    exec(code, vars(module), namespace)  # noqa: S102 -- the tool's own source, changed by one row of MUTATIONS
    return namespace[name], original


def weaken(mutation: Mutation, replacements: Replacements) -> None:
    """Put the mutation's weakened function wherever a loaded test module holds the original.

    Fail when no module holds the original, or when a module of the tool still reaches it once
    it is replaced.
    """
    function, original = weakened(mutation)
    assert replacements.replace(original, function), f"no module holds {mutation.function}"
    kept = held_out_of_reach(original)
    assert not kept, f"{mutation.function} is kept where it can't be replaced: {kept}"


def test_a_row_whose_original_a_module_of_the_tool_keeps_out_of_reach_fails(
    monkeypatch: pytest.MonkeyPatch, replacements: Replacements
) -> None:
    row = MUTATIONS[0]
    _, original = weakened(row)
    registry = ModuleType(f"{PACKAGE}.held_out_of_reach_registry")
    vars(registry).update(handlers=[original])
    monkeypatch.setitem(sys.modules, registry.__name__, registry)

    with pytest.raises(AssertionError, match=re.escape(f"['{registry.__name__}.handlers']")):
        weaken(row, replacements)


def test_a_row_whose_original_no_loaded_module_holds_fails(
    monkeypatch: pytest.MonkeyPatch, replacements: Replacements
) -> None:
    row = MUTATIONS[0]
    monkeypatch.setattr(final_gate_reach, "loaded_test_modules", list)

    with pytest.raises(AssertionError, match=re.escape(f"no module holds {row.function}")):
        weaken(row, replacements)


def run_tests(
    pytester: pytest.Pytester, killers: tuple[str, ...]
) -> tuple[set[str], set[str], set[str]]:
    """Run ``killers`` in-process; give the IDs that passed, failed an assertion, or crashed.

    A weakened safeguard counts as caught only by an assertion, a ``pytest.fail`` or a
    ``pytest.raises`` that didn't see its error: a test that crashes on a weakened function's
    own error proves nothing about the guard. Each test module the run imported and then dropped
    from ``sys.modules`` is then unbound from its package (:func:`drop_unloaded_submodules`).
    """
    recorder = pytester.inline_run(  # pyright: ignore[reportUnknownMemberType] -- pytest leaves inline_run's plugins parameter unannotated
        *(str(HERE / killer) for killer in killers), "-p", "no:cacheprovider"
    )
    drop_unloaded_submodules()
    passed, _, failed = recorder.listoutcomes()
    asserted = [report for report in failed if _asserted(report)]
    crashed = [report for report in failed if not _asserted(report)]
    return _ids(passed), _ids(asserted), _ids(crashed)


def _asserted(report: Any) -> bool:
    crash = getattr(report.longrepr, "reprcrash", None)
    message = "" if crash is None else str(crash.message)
    return message.startswith(("assert", "AssertionError", "Failed:"))


def _ids(reports: Any) -> set[str]:
    return {report.nodeid.split("integration/", 1)[-1] for report in reports}


def test_every_safeguard_on_the_inventory_has_a_row_and_every_row_weakens_one() -> None:
    assert len(set(INVENTORY)) == len(INVENTORY)
    assert set(INVENTORY) == {mutation.function for mutation in MUTATIONS}


def functions_of(module: str) -> set[str]:
    """Each function and method ``module`` writes, by ``module:qualname``, its protocols left out.

    A function nested in another is part of it: a row on the enclosing function weakens its
    text. Any other form, an ``async def``, a ``def`` under ``if`` or ``try``, or a class inside
    another, fails the walk rather than go unseen.
    """
    tree = ast.parse((HERE / "final_gate" / f"{module}.py").read_text(encoding="utf-8"))
    found: set[str] = set()
    seen: set[ast.AST] = set()
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            found.add(node.name)
            seen.add(node)
        elif isinstance(node, ast.ClassDef):
            seen.add(node)
            protocol = any(
                isinstance(base, ast.Name) and base.id == "Protocol" for base in node.bases
            )
            for inner in node.body:
                if isinstance(inner, ast.FunctionDef):
                    seen.add(inner)
                    if not protocol:
                        found.add(f"{node.name}.{inner.name}")
    inside = {
        nested
        for function in ast.walk(tree)
        if isinstance(function, ast.FunctionDef | ast.AsyncFunctionDef)
        for child in function.body
        for nested in ast.walk(child)
    }
    unseen = [
        f"{module}:{node.name}"
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef)
        and node not in seen
        and node not in inside
    ]
    assert not unseen, f"written in a form the walk doesn't read: {unseen}"
    return {f"{module}:{name}" for name in found}


def test_every_module_of_the_tool_is_a_money_module_or_reviewed_out() -> None:
    modules = {path.stem for path in (HERE / "final_gate").glob("*.py")} - {"__init__"}

    assert modules == set(MONEY_MODULES) | set(OTHER_MODULES)
    assert set(MONEY_MODULES).isdisjoint(OTHER_MODULES)


def test_every_function_of_the_money_modules_is_on_the_inventory_or_exempt() -> None:
    exempt = [name for names in EXEMPT.values() for name in names]
    written = {name for module in MONEY_MODULES for name in functions_of(module)}

    assert len(exempt) == len(set(exempt))
    assert set(INVENTORY).isdisjoint(exempt)
    assert written == set(INVENTORY) | set(exempt)


def test_every_mutation_names_its_killing_tests() -> None:
    assert MUTATIONS
    assert all(mutation.killers for mutation in MUTATIONS)
    assert len({mutation.safeguard for mutation in MUTATIONS}) == len(MUTATIONS)


def runnable() -> tuple[Mutation, ...]:
    """The rows whose killers run on this platform: on Windows, none that needs a terminal."""
    return tuple(row for row in MUTATIONS if not (row.posix_only and sys.platform == "win32"))


def test_on_windows_only_the_rows_needing_a_terminal_are_left_out(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    posix_only = [row for row in MUTATIONS if row.posix_only]
    assert posix_only

    monkeypatch.setattr(sys, "platform", "win32")
    on_windows = runnable()
    monkeypatch.setattr(sys, "platform", "linux")
    on_linux = runnable()

    assert on_linux == MUTATIONS
    assert on_windows == tuple(row for row in MUTATIONS if not row.posix_only)


def test_the_killing_tests_pass_unweakened(pytester: pytest.Pytester) -> None:
    killers = tuple(sorted({killer for mutation in runnable() for killer in mutation.killers}))

    passed, asserted, crashed = run_tests(pytester, killers)

    assert (asserted, crashed) == (set(), set())
    assert passed == set(killers)


@pytest.mark.parametrize(
    "mutation",
    [
        pytest.param(
            row,
            id=row.safeguard,
            marks=pytest.mark.skipif(row not in runnable(), reason="its killers need a terminal"),
        )
        for row in MUTATIONS
    ],
)
def test_a_weakened_safeguard_fails_each_test_named_for_it(
    mutation: Mutation, pytester: pytest.Pytester, replacements: Replacements
) -> None:
    weaken(mutation, replacements)

    passed, asserted, crashed = run_tests(pytester, mutation.killers)

    assert (passed, crashed) == (set(), set())
    assert asserted == set(mutation.killers)
