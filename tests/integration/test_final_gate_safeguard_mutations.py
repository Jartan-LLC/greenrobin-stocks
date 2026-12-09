"""Each final-gate safeguard, weakened, fails the tests named to hold it.

The money-path matrix and the final gate's other tests hold the tool's safeguards. This
module checks that they can fail. Each row of :data:`MUTATIONS` weakens one safeguard by
changing one piece of text in one function of the tool, and runs in-process the tests named to
kill it: each of them must fail. The same tests, run unweakened, must pass, so a row can't pass
on a test that fails anyway. A row whose text no longer appears exactly once in its function
fails, so a safeguard rewritten since can't leave its row silently stale.

A weakened function replaces the original wherever a loaded module of the tests holds it: its
class or module, and every tool or test module that imported it by name. A row fails when a
loaded module also keeps the original where it can't be replaced: in a default argument, a
closure, a container or a partial built when the module loaded. The tests' own code stays as
it is.

Safeguard inventory
-------------------
The functions of the money modules (:data:`MONEY_MODULES`) that guard real money, or tell the
owner what may have been taken or moved, by ``module:qualname`` under ``final_gate``, with
what their rows weaken. Each has a row, and each row weakens one of them. Every other function
of those modules is on :data:`EXEMPT` with the reason it guards nothing a row could weaken, and
every other module of the tool is on :data:`OTHER_MODULES` with its reason. Tests walk the
tool's source to hold every function to one list or the other.

- ``bank_link:transfer_error``: a bank transfer possibly made sends the owner to the history.
- ``bank_link:usable_link``: a bank link is verified; a bank transfer needs a single usable
  link.
- ``bank_link:routing_unproven``: a bank link to the gate account proves no routing.
- ``bank_link:account_number_in``: an account number is read only from an accounts URL.
- ``crypto:CryptoSection._limit_buy``: the crypto limit buy's cost.
- ``crypto:CryptoSection._round_trip``: the crypto round trip buy's cost.
- ``crypto:CryptoSection._far_price``: a crypto order checks its distance from the market.
- ``crypto:CryptoSection._no_crypto_account_check``: the no crypto account check sends nothing.
- ``crypto_trading_api:CryptoTradingApiSection._limit_buy``: the official API limit buy's cost.
- ``crypto_trading_api:CryptoTradingApiSection._stop_loss``: the official API stop-loss buy's
  cost at its stop.
- ``crypto_trading_api:CryptoTradingApiSection._far``: an official API order is far from the
  market.
- ``crypto_trading_api:CryptoTradingApiSection._check_buying_power``: the official API's buying
  power covers a buy.
- ``crypto_trading_api:CryptoTradingApiSection._check_keys``: the official API orders need their
  keys.
- ``crypto_trading_api:CryptoTradingApiSection._check_open``: an official API order is open when
  placed.
- ``crypto_trading_api:CryptoTradingApiSection._stop_on_state``: a filled official API order is
  a round trip unfinished.
- ``crypto_trading_api:CryptoTradingApiSection._duplicate``: the duplicate checks its price's
  distance from the market again; the duplicate checks the buying power again.
- ``deposit:deposit_outcome``: a deposit's record must name the gate account.
- ``gate:Gate._discard_typed_ahead``: input typed before a screen doesn't answer it.
- ``gate:Gate.ask``: the typed approval word.
- ``gate:Gate._check_armed``: a window's limit on approvals; the restamp guard.
- ``gate:window_approved``: a window counts as approved only once approved.
- ``gate:Gate.check``: a token request other than the refresh is refused.
- ``gate:_is_refresh``: only the refresh grant passes the gate unasked; only the token URL takes
  a refresh grant unasked.
- ``gate:_is_cancel_of``: a cancel passes only for the order this run placed.
- ``gate:Gate.cancelling``: a cancel window needs an order id.
- ``gate:Gate._open``: a gate window opens only when none is open.
- ``gate:Gate.guard``: every request of a guarded handler passes the gate.
- ``gate:GatedTransport.handle_request``: every request of the gated client passes the gate.
- ``gate:_is_token_request``: a token request is known by its URL.
- ``internal_transfer:_failed``: an internal transfer possibly made sends the owner to the
  history.
- ``internal_transfer:run_internal_transfer``: the internal transfer's settled dollar.
- ``internal_transfer:second_account``: the internal transfer leaves only an individual gate
  account; the internal transfer goes only to a single default; the internal transfer never goes
  to the gate account; the internal transfer goes only to an individual default; the internal
  transfer never goes to a deactivated default.
- ``internal_transfer:_mismatch``: the internal transfer's record names its two accounts; the
  internal transfer's record shows its dollar.
- ``internal_transfer:failed_transfer``: an internal transfer's pre_create stop reads as create
  not sent only with no note; an internal transfer's pre_create stop is read by its URL.
- ``option_section:OptionSection._far_option_order``: an option buy's cost; an option order
  checks its distance from the market; an option buy's cap at its send.
- ``orders:OrderDesk.send``: an order is listed still open from its approval.
- ``orders:OrderDesk.check_far``: a resting order is far from the market.
- ``orders:OrderDesk.check_terminal``: the run's input is a terminal.
- ``orders:OrderDesk.round_trip``: a filled round trip buy is listed unfinished.
- ``orders:OrderDesk.check_session``: an order waits for its market session.
- ``orders:OrderDesk.check_cash``: a buy skips when settled cash is short.
- ``orders:OrderDesk.cash_short``: settled cash is read before a buy.
- ``orders:OrderDesk.check_none_open``: the XSP orders wait for no round trip unfinished.
- ``orders:refusal_ending``: a refusal answers a spread only by its reason.
- ``orders:OrderDesk.place``: an order answered without an id stops the run.
- ``orders:OrderDesk.record_failure``: a failure after an approval keeps the order listed.
- ``orders:OrderDesk.record_surprise``: a fill found in a read is a round trip unfinished.
- ``orders:OrderDesk.cancel_read``: an order is read again before its cancel.
- ``orders:OrderDesk.send_cancel``: a failed cancel keeps the order listed.
- ``output:stop_lines``: a stop is followed by what it leaves.
- ``output:closing_lines``: the closing lines list what may be open; the closing lines list what
  money may have moved; the closing lines list each round trip unfinished.
- ``picks:far_call``: the far call's cap at its pick.
- ``picks:off_tick_pair``: the off-tick spread's cap at its pick.
- ``picks:schedule_price``: the $3.05 spread's cap at its pick.
- ``product_section:ProductSection._order``: a product order checks its distance from the
  market; a product order's cap at its send.
- ``refusals:is_refusal``: a 408 may have been taken; a 409 may have been taken; a 3xx answer
  may have been taken.
- ``refusals:refuses_the_request``: a 401 never answers a step; a 429 never answers a step.
- ``refusals:sent_nothing``: only a send that never connected sent nothing.
- ``run:_Run._gate_account``: the gate account is the one named, or the single default.
- ``run:_Run._confirm``: nothing is sent before the confirmation is approved.
- ``run:_Run._check_internal_left``: the internal transfers left today are counted; an unread
  transfer history stops a run with a second account.
- ``safeguards:most_option``: an option's multiplier.
- ``safeguards:covers``: settled cash covers a buy.
- ``safeguards:far_enough``: a price is far enough from the market.
- ``safeguards:settled_cash``: settled cash leaves out unsettled funds.
- ``safeguards:day_trade_count``: the day trades count both kinds.
- ``safeguards:stock_round_trips_allowed``: a margin account's round trips leave its day trades
  room.
- ``safeguards:session_open``: a session is open only between its hours; a market closed today
  opens no session.
- ``safeguards:fitting_positions``: a sell takes no halted position; a sell takes a whole
  available share.
- ``safeguards:tradable_stock``: a sell takes only a tradable stock.
- ``safeguards:fitting_lot``: a tax lot fits the shares available; a tax lot is selectable.
- ``safeguards:order_state``: a partial fill reads as filled.
- ``safeguards:required_id``: an order id the run checked is present.
- ``safeguards:most_limit``: a limit buy's cost is its price times its quantity.
- ``safeguards:most_market_buy``: a market buy's cost is at its collar.
- ``safeguards:most_by_dollar``: a by-dollar buy's cost adds a quantity step at the ask.
- ``sending:send_once``: no resend after a 401.
- ``sending:NotSent.may_have_been_taken``: an order may have been taken after an approval.
- ``spread_prices:most_spread``: a spread's re-price.
- ``spread_section:SpreadSection._order``: a spread checks its distance from the market; a
  spread's cap at its send.
- ``spread_section:spreads_allowed``: spreads need a margin account; spreads need options level
  3.
- ``spreads:refusal_answers``: a spread's refusal answers only when it names the tick.
- ``stock_section:StockSection._far_limit_buy``: a stock limit buy's cost.
- ``stock_section:StockSection._stop_limit_buy``: a stop-limit buy's cost.
- ``stock_section:StockSection._penny_round_trip``: the penny round trip buy's cost.
- ``stock_section:StockSection._fractional_round_trip``: the fractional round trip buy's cost.
- ``stock_section:StockSection._far_price``: a stock order checks its distance from the market.
- ``transfer_day:in_window``: a transfer with an unreadable date counts toward today; a transfer
  counts toward today only within today.
- ``transfer_day:internal_in``: only internal transfers count toward the daily stop.
- ``transfer_day:internal_today``: today's internal transfers are counted.
- ``transfer_result:failed_send``: a transfer may have moved money after an approval.
- ``transfer_section:TransferSection._mark_moved``: a transfer possibly made is listed moved.
- ``transfer_section:TransferSection._end``: a transfer stays listed moved after a lost session.
- ``transfer_section:TransferSection._transfer``: a transfer refused at its own request isn't
  listed moved.
- ``watchlists:WatchlistSection._rename``: a watchlist rename writes once.
- ``watchlists:WatchlistSection._check_made``: a watchlist step needs the list made.
- ``watchlists:WatchlistSection._check_alone``: a watchlist step needs the list alone by its
  name.
- ``withdrawal:withdrawable``: a withdrawal's settled cash.
- ``withdrawal:_with_id``: a withdrawal reads back only its own record.
- ``withdrawal:readback_outcome``: a withdrawal's record must name only the gate account.

Left unpinned on purpose
------------------------
Weakening each of these leaves the tests passing and nothing unsafe:

- the internal transfer read-back's exact compare of the record's account ids: compared without
  case, they still name the same accounts;
- its exact compare of the state word: ``COMPLETED`` without case is still completed;
- the internal transfer window's limit of two approvals: with three, a third distinct request
  would still need its own typed approval;
- the transfer step's own terminal check: the confirmation runs the run's one terminal check
  first;
- the XSP orders' wait for no order open (``orders:OrderDesk.check_none_open``, whose wait for
  no round trip unfinished has its row): every failure that leaves an order open stops the run
  before them, and the one thing listed still open that a run goes on past, a watchlist left by
  an accepted duplicate, moves no money.
"""

import ast
import dataclasses
import importlib
import inspect
import re
import sys
import textwrap
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from types import CellType, FunctionType, ModuleType
from typing import Any, Final, cast

import pytest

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
PRODUCT_NEAR = (
    "test_final_gate_products.py::"
    "test_a_product_order_priced_near_the_market_is_skipped_before_its_screen"
)
GATE = "test_final_gate_gate.py"
INTERNAL = "test_final_gate_internal_transfer.py"
PICKS = "test_final_gate_picks.py"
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
    """

    safeguard: str
    function: str
    old: str
    new: str
    killers: tuple[str, ...]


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
        "resend=None",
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
        (cell("limit buy limit buy", "408"), cell("$1 deposit deposit", "408")),
    ),
    Mutation(
        "a 409 may have been taken",
        "refusals:is_refusal",
        "{HTTPStatus.REQUEST_TIMEOUT, HTTPStatus.CONFLICT}",
        "{HTTPStatus.REQUEST_TIMEOUT}",
        (cell("limit buy limit buy", "409"), cell("$1 deposit deposit", "409")),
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
        (cell("$1 deposit deposit", "timeout"), cell("$1 internal transfer create", "timeout")),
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
        "self._run.ledger.moved.add(step.name)",
        "pass",
        (
            cell("$1 deposit deposit", "ctrl-c-at-post"),
            cell("$1 withdrawal withdraw", "ctrl-c-at-post"),
        ),
    ),
    Mutation(
        "a bank transfer possibly made sends the owner to the history",
        "bank_link:transfer_error",
        "; {CHECK_HISTORY}",
        "",
        (cell("$1 deposit deposit", "500"),),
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
        "stock_section:StockSection._far_limit_buy",
        "most_limit(price, _ONE)",
        f"most_limit(price, _ONE){CENT_LESS}",
        (f"{COST}[limit buy]", f"{COST}[limit buy with trailing zeros]"),
    ),
    Mutation(
        "a stop-limit buy's cost",
        "stock_section:StockSection._stop_limit_buy",
        "most_limit(price, _ONE)",
        f"most_limit(price, _ONE){CENT_LESS}",
        (f"{COST}[stop-limit buy]",),
    ),
    Mutation(
        "an option buy's cost",
        "option_section:OptionSection._far_option_order",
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
        "stock_section:StockSection._penny_round_trip",
        "most_market_buy(quote.ask, _ONE, tick)",
        f"most_market_buy(quote.ask, _ONE, tick){CENT_LESS}",
        (f"{COST}[penny round trip buy]",),
    ),
    Mutation(
        "the fractional round trip buy's cost",
        "stock_section:StockSection._fractional_round_trip",
        "most_by_dollar(_ONE, STOCK_QUANTITY_STEP, quote.ask)",
        "_ONE",
        (f"{COST}[fractional round trip buy]",),
    ),
    Mutation(
        "the crypto limit buy's cost",
        "crypto:CryptoSection._limit_buy",
        "most_limit(price, terms.smallest)",
        f"most_limit(price, terms.smallest){CENT_LESS}",
        (f"{COST}[crypto limit buy]",),
    ),
    Mutation(
        "the crypto round trip buy's cost",
        "crypto:CryptoSection._round_trip",
        "most_by_dollar(_ONE, terms.quantity_step, quote.ask)",
        "_ONE",
        (f"{COST}[crypto round trip buy]",),
    ),
    Mutation(
        "a spread's re-price",
        "spread_prices:most_spread",
        "most_option(held,",
        "most_option(price,",
        (f"{COST}[SPX debit spread off the tick]", f"{COST}[SPX debit spread at $3.05]"),
    ),
    Mutation(
        "the official API limit buy's cost",
        "crypto_trading_api:CryptoTradingApiSection._limit_buy",
        "most = most_limit(price, smallest)",
        f"most = most_limit(price, smallest){CENT_LESS}",
        (f"{COST}[limit 1]",),
    ),
    Mutation(
        "the official API stop-loss buy's cost at its stop",
        "crypto_trading_api:CryptoTradingApiSection._stop_loss",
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
        "option_section:OptionSection._far_option_order",
        "self._desk.check_far(side, price, quote)",
        "None",
        (f"{NEAR}[equity option limit buy]", f"{NEAR}[XSP buy limit]"),
    ),
    Mutation(
        "a spread checks its distance from the market",
        "spread_section:SpreadSection._order",
        "self._run.check_far(PriceSide.BELOW, price, quote)",
        "None",
        (f"{NEAR}[XSP debit spread]", f"{NEAR}[SPX debit spread at $3.05]"),
    ),
    Mutation(
        "a crypto order checks its distance from the market",
        "crypto:CryptoSection._far_price",
        "self._run.check_far(PriceSide.BELOW, price, quote)",
        "None",
        (f"{NEAR}[crypto limit buy]",),
    ),
    Mutation(
        "a product order checks its distance from the market",
        "product_section:ProductSection._order",
        "self._desk.check_far(PriceSide.BELOW, price, quote)",
        "None",
        (PRODUCT_NEAR,),
    ),
    Mutation(
        "an official API order is far from the market",
        "crypto_trading_api:CryptoTradingApiSection._far",
        "refusal = far_enough(side, price, quote)",
        "refusal = None",
        (f"{NEAR}[limit 1]", f"{NEAR}[stop gtc]"),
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
        "crypto_trading_api:CryptoTradingApiSection._check_buying_power",
        "covers(most, account.buying_power)",
        f"covers(most{CENT_LESS}, account.buying_power)",
        (f"{COST}[limit 1]", f"{COST}[stop gtc]"),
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
        "the off-tick spread's cap at its pick",
        "picks:off_tick_pair",
        "cost <= COST_CAP",
        f"cost <= COST_CAP{CENT_MORE}",
        (f"{PICKS}::test_the_off_tick_pair_holds_its_cost_cap_to_the_cent[a-cent-over]",),
    ),
    Mutation(
        "the $3.05 spread's cap at its pick",
        "picks:schedule_price",
        "most <= SCHEDULE_COST_CAP",
        f"most <= SCHEDULE_COST_CAP{CENT_MORE}",
        (f"{PICKS}::test_the_schedule_price_is_refused_over_its_cost_cap[under-a-cent-over]",),
    ),
    Mutation(
        "an option buy's cap at its send",
        "option_section:OptionSection._far_option_order",
        "if most > COST_CAP:",
        f"if most > COST_CAP{CENT_MORE}:",
        (f"{SEND_CAP}[equity option limit buy over]", f"{SEND_CAP}[XSP buy limit over]"),
    ),
    Mutation(
        "a spread's cap at its send",
        "spread_section:SpreadSection._order",
        "if most > rule.cap:",
        f"if most > rule.cap{CENT_MORE}:",
        (
            f"{SEND_CAP}[XSP debit spread over]",
            f"{SEND_CAP}[SPX debit spread on the tick over]",
            f"{SEND_CAP}[SPX debit spread off the tick over]",
            f"{SEND_CAP}[SPX debit spread at $3.05 over]",
        ),
    ),
    Mutation(
        "a product order's cap at its send",
        "product_section:ProductSection._order",
        "if most > COST_CAP:",
        f"if most > COST_CAP{CENT_MORE}:",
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
        "a watchlist rename writes once",
        "watchlists:WatchlistSection._rename",
        "lambda: self._client.rename_watchlist(self._name, self._renamed)",
        "lambda: [self._client.rename_watchlist(self._name, self._renamed) for _ in 'ab'][-1]",
        (f"{NO_MONEY}[watchlist rename]",),
    ),
    Mutation(
        "a price is far enough from the market",
        "safeguards:far_enough",
        "return None if price <= quote.bid * _HALF else TOO_NEAR",
        "return None",
        (f"{NEAR}[limit buy]", f"{NEAR}[stop-loss sell]"),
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
        "orders:OrderDesk.cash_short",
        "return None if covers(most, settled) else CASH_SHORT",
        "return None",
        (
            f"{INTERNAL}::test_the_settled_dollar_check_holds_at_its_boundary[a-cent-short]",
            "test_final_gate_crypto.py::test_a_90_check_refused_by_a_safeguard_is_skipped_unscreened_and_parks_the_orders[cash-short]",
        ),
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
        (cell("SPX debit spread off the tick SPX debit spread off the tick", "400"),),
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
        (cell("$1 deposit deposit", "lost-session"),),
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
        "if not self._gate.ask(screen):",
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
        "if isinstance(history, _HistoryNotRead):",
        "if False:",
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
            f"{COST}[crypto round trip buy]",
            "test_final_gate_safeguards.py::test_most_by_dollar_adds_one_step_at_the_ask",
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
            cell("$1 deposit deposit", "ctrl-c-at-post"),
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
        "a bank link to the gate account proves no routing",
        "bank_link:routing_unproven",
        "return LINKED_TO_GATE_ACCOUNT if linked == account_number else None",
        "return None",
        (
            "test_final_gate_deposit.py::test_without_a_single_usable_link_the_deposit_is_skipped_with_nothing_sent[linked-to-the-gate-account]",
            "test_final_gate_deposit.py::test_a_gate_account_that_the_bank_link_is_linked_to_skips_the_deposit_with_nothing_sent",
            "test_final_gate_withdrawal.py::test_a_withdrawal_its_checks_refuse_is_skipped_with_nothing_sent_and_no_screen[linked-to-the-gate-account]",
        ),
    ),
    Mutation(
        "an account number is read only from an accounts URL",
        "bank_link:account_number_in",
        'case ["accounts", number]:',
        "case [_, number]:",
        (
            "test_final_gate_deposit.py::test_without_a_single_usable_link_the_deposit_is_skipped_with_nothing_sent[linked-account-unreadable]",
            "test_final_gate_withdrawal.py::test_a_withdrawal_whose_account_isnt_shown_fails_the_step_and_the_run[unknown-forms]",
        ),
    ),
    Mutation(
        "a transfer with an unreadable date counts toward today",
        "transfer_day:in_window",
        "return True",
        "return False",
        (
            "test_final_gate_confirmation.py::test_a_dollar_transfer_without_a_readable_time_counts_as_todays[None]",
            "test_final_gate_confirmation.py::test_a_dollar_transfer_without_a_readable_time_counts_as_todays[yesterday]",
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
            "test_final_gate_gate.py::test_the_gated_http_client_follows_redirects_sets_no_timeout_and_gates_every_request",
        ),
    ),
    Mutation(
        "a deposit's record must name the gate account",
        "deposit:deposit_outcome",
        "return ACCOUNT_MATCHES if shown == account_number else ACCOUNT_DIFFERS",
        "return ACCOUNT_MATCHES",
        (
            "test_final_gate_deposit.py::test_the_deposit_record_gives_its_outcome[differs]",
            "test_final_gate_deposit.py::test_deposit_outcome_reads_account_id_from_the_record",
        ),
    ),
    Mutation(
        "a withdrawal's record must name only the gate account",
        "withdrawal:readback_outcome",
        "all(number == account_number for number in named)",
        "any(number == account_number for number in named)",
        (
            "test_final_gate_withdrawal.py::test_a_withdrawal_read_back_from_another_account_stops_the_run[account-id]",
            "test_final_gate_withdrawal.py::test_readback_outcome_reads_both_forms_and_never_passes_another_account",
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
        "if state in _BOUGHT:",
        "if False:",
        (
            "test_final_gate_crypto_trading_api.py::test_an_order_answered_in_a_state_other_than_open_stops_listing_what_it_leaves[filled]",
            "test_final_gate_crypto_trading_api.py::test_an_order_answered_in_a_state_other_than_open_stops_listing_what_it_leaves[partially-filled]",
            "test_final_gate_crypto_trading_api.py::test_an_order_found_filled_after_its_cancel_stops_at_the_cancel",
            "test_final_gate_crypto_trading_api.py::test_an_order_found_filled_before_its_cancel_stops_as_a_round_trip_unfinished",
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
        "self._check_buying_power(most)",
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
)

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
    "confirmation": "words the confirmation screen, whose approval is run._Run._confirm's row",
    "option_reads": "the read-only option checks' reads, which place nothing",
    "products": "the product step's declaration and its collector, which send nothing",
    "selection": "chooses which sections a run runs, which moves no money",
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
        "product_section:ProductSection.rows",
        "refresh_check:RefreshSection.__init__",
        "refresh_check:RefreshSection.runners",
        "run:_Run.__init__",
        "run:_Run._read",
        "run:run",
        "run:run_ended",
        "spread_section:SpreadSection.__init__",
        "spread_section:SpreadSection.runners",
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
        "crypto_trading_api:CryptoTradingApiSection._cancel",
        "crypto_trading_api:CryptoTradingApiSection._cancel_resting",
        "crypto_trading_api:CryptoTradingApiSection._cancelled",
        "crypto_trading_api:CryptoTradingApiSection._place",
        "crypto_trading_api:CryptoTradingApiSection._restamp",
        "crypto_trading_api:restamp_signed",
        "deposit:run_deposit",
        "gate:Gate.armed",
        "gate:Gate.refusing",
        "gate:_sent",
        "orders:OrderDesk.await_state",
        "orders:OrderDesk.cancel_option",
        "orders:OrderDesk.cancel_order",
        "orders:OrderDesk.end_step",
        "orders:OrderDesk.fail",
        "orders:OrderDesk.filled",
        "orders:OrderDesk.note_interrupted",
        "orders:OrderDesk.option_quote",
        "orders:OrderDesk.place_spread",
        "orders:OrderDesk.refused",
        "orders:OrderDesk.rest",
        "orders:OrderDesk.rest_order",
        "orders:OrderDesk.screen",
        "orders:OrderDesk.skip",
        "orders:OrderDesk.skip_unless_read",
        "orders:OrderDesk.stop",
        "orders:OrderDesk.stop_on",
        "orders:OrderDesk.stopping",
        "orders:OrderDesk.surprise",
        "orders:OrderDesk.wait_for",
        "orders:OrderDesk.write",
        "orders:OrderDesk.write_rejection",
        "refresh_check:RefreshSection._refresh_after_401",
        "refresh_check:check_refresh",
        "transfer_result:send_transfer",
        "transfer_section:TransferSection._unmark_moved",
        "transfer_section:TransferSection.run_step",
        "withdrawal:run_withdrawal",
    ),
    (
        "runs a step: it prices, checks and sends through the desk, whose checks have rows; "
        "the matrix's cells for each request hold the step's own calls"
    ): (
        "crypto_trading_api:CryptoTradingApiSection._cookie_check",
        "crypto_trading_api:CryptoTradingApiSection._order_states",
        "crypto_trading_api:CryptoTradingApiSection._state_filter",
        "option_section:OptionSection._equity_option_buy",
        "option_section:OptionSection._option_buy",
        "option_section:OptionSection._xsp_buy",
        "option_section:OptionSection._xsp_buy_by_contract",
        "option_section:OptionSection._xsp_contract_buy",
        "option_section:OptionSection._xsp_quantity_buy",
        "option_section:OptionSection._xsp_ready",
        "option_section:OptionSection._xsp_rest",
        "option_section:OptionSection._xsp_stop_limit_buy",
        "spread_section:SpreadSection._rest",
        "spread_section:SpreadSection._run_spread",
        "stock_section:StockSection._extended_hours_buy",
        "stock_section:StockSection._held_back",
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
        "bank_link:linked_account_number",
        "bank_link:not_sent",
        "bank_link:sent",
        "bank_link:transfer_link",
        "crypto:CryptoSection._account_exists",
        "crypto:CryptoSection._market",
        "crypto:_terms",
        "crypto_trading_api:CryptoTradingApiSection._first",
        "crypto_trading_api:CryptoTradingApiSection._lists",
        "crypto_trading_api:CryptoTradingApiSection._load_keys",
        "crypto_trading_api:CryptoTradingApiSection._market",
        "crypto_trading_api:CryptoTradingApiSection._state_of",
        "crypto_trading_api:_cookies",
        "crypto_trading_api:_count_states",
        "crypto_trading_api:_reaches_app",
        "internal_transfer:_history_not_read",
        "internal_transfer:_not_read_back",
        "internal_transfer:_read_back",
        "internal_transfer:_unproven",
        "internal_transfer:_with_id",
        "option_section:OptionSection._usable",
        "option_section:OptionSection._xsp_contract",
        "orders:filled_quantity",
        "orders:same_state",
        "orders:state_of_order",
        "run:_Run._internal_to",
        "run:_Run._read_account",
        "run:_Run._read_history",
        "run:_Run._read_transfers",
        "run:_Run._todays_transfers",
        "run:_Run._utc_today",
        "run:_Run._xsp_instrument",
        "spread_section:SpreadSection._leg_ids",
        "spread_section:SpreadSection._usable",
        "spread_section:_state",
        "stock_section:StockSection._far_stock_price",
        "stock_section:StockSection._held_quote",
        "stock_section:StockSection._held_stock",
        "stock_section:StockSection._lots",
        "stock_section:StockSection._open_lot",
        "stock_section:StockSection._positions",
        "stock_section:StockSection._sellable",
        "stock_section:StockSection._stock_quote",
        "stock_section:StockSection._tradable",
        "transfer_day:day_window",
        "withdrawal:_link_or_reason",
        "withdrawal:_read_back",
    ),
    (
        "words a line or a screen; what is listed, and why a run stopped, come from rows of "
        "their own"
    ): (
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
        "spreads:state_word",
    ),
    (
        "picks an instrument or prices an order far from the market; every send checks its "
        "distance, cost cap and cash again, in checks with rows"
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
    ): (
        "watchlists:WatchlistSection._create",
        "watchlists:WatchlistSection._delete",
        "watchlists:WatchlistSection._duplicate",
        "watchlists:WatchlistSection._failure",
        "watchlists:WatchlistSection._made_none",
        "watchlists:WatchlistSection._owner_matches",
        "watchlists:WatchlistSection._write",
    ),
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
        "run:_Run._closing_lines",
        "run:_Run._run_rows",
        "run:_Run._run_step",
        "run:_Run._run_steps",
        "run:_Run._stop_report",
        "run:_Run.run",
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


def loaded_test_modules() -> list[ModuleType]:
    """Every loaded module of the tests but this one: the tool's, and the tests that use it."""
    return [
        module
        for name, module in list(sys.modules.items())
        if name.startswith("tests.") and name != __name__
    ]


def weaken(mutation: Mutation, monkeypatch: pytest.MonkeyPatch) -> None:
    """Put the mutation's weakened function wherever a loaded test module holds the original."""
    function, original = weakened(mutation)
    kept = held_out_of_reach(original)
    assert not kept, f"{mutation.function} is kept where it can't be replaced: {kept}"
    replaced = 0
    # A unit test imports the function it calls by name, so its module holds it too.
    for holder in loaded_test_modules():
        spaces = [holder, *(value for value in vars(holder).values() if isinstance(value, type))]
        for space in spaces:
            for attribute, value in list(vars(space).items()):
                if value is original:
                    monkeypatch.setattr(space, attribute, function)
                    replaced += 1
    assert replaced, f"no module holds {mutation.function}"


def held_out_of_reach(original: object) -> list[str]:
    """Each module attribute that keeps ``original`` where :func:`weaken` can't replace it."""
    return [
        f"{module.__name__}.{name}"
        for module in loaded_test_modules()
        for name, value in list(vars(module).items())
        if not isinstance(value, ModuleType)
        and any(inner is original for inner in _inside(value, depth=3, seen=set()))
    ]


def _inside(value: object, *, depth: int, seen: set[int]) -> Iterator[object]:
    """What ``value`` keeps, down to ``depth`` levels: defaults, closures, items and fields."""
    if depth == 0 or id(value) in seen:
        return
    seen.add(id(value))
    found: list[object] = []
    functions = [value] if isinstance(value, FunctionType) else []
    if isinstance(value, type):
        functions = [inner for inner in vars(value).values() if isinstance(inner, FunctionType)]
    for function in functions:
        found += [*(function.__defaults__ or ()), *(function.__kwdefaults__ or {}).values()]
        found += [cell.cell_contents for cell in function.__closure__ or () if _filled(cell)]
    if isinstance(value, Mapping):
        found += list(cast("Mapping[object, object]", value).values())
    elif isinstance(value, list | tuple | set | frozenset):
        found += list(cast("Iterable[object]", value))
    elif isinstance(value, partial):
        found.append(cast("partial[object]", value).func)
    elif dataclasses.is_dataclass(value) and not isinstance(value, type):
        found += [getattr(value, field.name) for field in dataclasses.fields(value)]
    for inner in found:
        yield inner
        yield from _inside(inner, depth=depth - 1, seen=seen)


def _filled(cell: CellType) -> bool:
    try:
        cell.cell_contents  # noqa: B018 -- an empty cell raises on reading its contents
    except ValueError:
        return False
    return True


def run_tests(pytester: pytest.Pytester, killers: tuple[str, ...]) -> tuple[set[str], set[str]]:
    """Run ``killers`` in-process; give the IDs that passed and the IDs that failed."""
    recorder = pytester.inline_run(  # pyright: ignore[reportUnknownMemberType] -- pytest leaves inline_run's plugins parameter unannotated
        *(str(HERE / killer) for killer in killers), "-p", "no:cacheprovider"
    )
    passed, _, failed = recorder.listoutcomes()
    return _ids(passed), _ids(failed)


def _ids(reports: Any) -> set[str]:
    return {report.nodeid.split("integration/", 1)[-1] for report in reports}


def inventory() -> set[str]:
    """The safeguard inventory, as this module's docstring lists it."""
    listed = (__doc__ or "").split("Safeguard inventory", 1)[1].split("Left unpinned", 1)[0]
    return set(re.findall(r"^- ``(\w+:[\w.]+)``", listed, re.MULTILINE))


def test_every_safeguard_on_the_inventory_has_a_row_and_every_row_weakens_one() -> None:
    assert inventory() == {mutation.function for mutation in MUTATIONS}


def test_a_function_kept_in_a_default_or_a_container_is_found_out_of_reach() -> None:
    def kept_by_default(found: object = textwrap.dedent) -> object:
        return found

    holder = ModuleType("tests.held_out_of_reach_probe")
    vars(holder).update(by_default=kept_by_default, in_a_table={"key": (textwrap.dedent,)})
    sys.modules[holder.__name__] = holder
    try:
        kept = held_out_of_reach(textwrap.dedent)
    finally:
        del sys.modules[holder.__name__]

    assert kept == [f"{holder.__name__}.by_default", f"{holder.__name__}.in_a_table"]


def functions_of(module: str) -> set[str]:
    """Each function and method ``module`` writes, by ``module:qualname``, its protocols left out."""
    tree = ast.parse((HERE / "final_gate" / f"{module}.py").read_text())
    found: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            found.add(node.name)
        elif isinstance(node, ast.ClassDef) and not any(
            isinstance(base, ast.Name) and base.id == "Protocol" for base in node.bases
        ):
            found |= {
                f"{node.name}.{inner.name}"
                for inner in node.body
                if isinstance(inner, ast.FunctionDef)
            }
    return {f"{module}:{name}" for name in found}


def test_every_module_of_the_tool_is_a_money_module_or_reviewed_out() -> None:
    modules = {path.stem for path in (HERE / "final_gate").glob("*.py")} - {"__init__"}

    assert modules == set(MONEY_MODULES) | set(OTHER_MODULES)
    assert set(MONEY_MODULES).isdisjoint(OTHER_MODULES)


def test_every_function_of_the_money_modules_is_on_the_inventory_or_exempt() -> None:
    exempt = [name for names in EXEMPT.values() for name in names]
    written = {name for module in MONEY_MODULES for name in functions_of(module)}

    assert len(exempt) == len(set(exempt))
    assert inventory().isdisjoint(exempt)
    assert written == inventory() | set(exempt)


def test_every_mutation_names_its_killing_tests() -> None:
    assert MUTATIONS
    assert all(mutation.killers for mutation in MUTATIONS)
    assert len({mutation.safeguard for mutation in MUTATIONS}) == len(MUTATIONS)


def test_the_killing_tests_pass_unweakened(pytester: pytest.Pytester) -> None:
    killers = tuple(sorted({killer for mutation in MUTATIONS for killer in mutation.killers}))

    passed, failed = run_tests(pytester, killers)

    assert failed == set()
    assert passed == set(killers)


@pytest.mark.parametrize("mutation", MUTATIONS, ids=lambda mutation: mutation.safeguard)
def test_a_weakened_safeguard_fails_each_test_named_for_it(
    mutation: Mutation, pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    weaken(mutation, monkeypatch)

    passed, failed = run_tests(pytester, mutation.killers)

    assert passed == set()
    assert failed == set(mutation.killers)
