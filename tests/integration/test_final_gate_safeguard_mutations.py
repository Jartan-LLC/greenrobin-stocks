"""Each final-gate safeguard, weakened, fails the tests named to hold it.

The money-path matrix and the final gate's other tests hold the safeguards that keep real
money safe. This module checks that they can fail, so their strength needs no reviewer. Each row
of :data:`MUTATIONS` weakens one safeguard by changing one piece of text in one function of
the tool, and runs in-process the tests named to kill it: each of them must fail. The same
tests, run unweakened, must pass, so a row can't pass on a test that fails anyway. A row
whose text no longer appears exactly once in its function fails, so a safeguard rewritten
since can't leave its row silently stale.

A weakened function replaces the original wherever a loaded module of the tests holds it: its
class or module, and every tool or test module that imported it by name. The tests' own
code stays as it is.
"""

import importlib
import inspect
import sys
import textwrap
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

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
            f"{INTERNAL}::test_a_record_not_naming_the_gate_then_the_second_account_stops_the_run[swapped]",
        ),
    ),
    Mutation(
        "the internal transfer's record shows its dollar",
        "internal_transfer:_mismatch",
        "if record.amount != AMOUNT:",
        "if False:",
        (f"{INTERNAL}::test_a_record_whose_amount_isnt_the_dollar_sent_stops_the_run[more]",),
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
)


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


def weaken(mutation: Mutation, monkeypatch: pytest.MonkeyPatch) -> None:
    """Put the mutation's weakened function wherever a loaded test module holds the original."""
    function, original = weakened(mutation)
    # A unit test imports the function it calls by name, so its module holds it too.
    holders = [
        module
        for module_name, module in list(sys.modules.items())
        if module_name.startswith("tests.") and module_name != __name__
    ]
    replaced = 0
    for holder in holders:
        spaces = [holder, *(value for value in vars(holder).values() if isinstance(value, type))]
        for space in spaces:
            for attribute, value in list(vars(space).items()):
                if value is original:
                    monkeypatch.setattr(space, attribute, function)
                    replaced += 1
    assert replaced, f"no module holds {mutation.function}"


def run_tests(pytester: pytest.Pytester, killers: tuple[str, ...]) -> tuple[set[str], set[str]]:
    """Run ``killers`` in-process; give the IDs that passed and the IDs that failed."""
    recorder = pytester.inline_run(  # pyright: ignore[reportUnknownMemberType] -- pytest leaves inline_run's plugins parameter unannotated
        *(str(HERE / killer) for killer in killers), "-p", "no:cacheprovider"
    )
    passed, _, failed = recorder.listoutcomes()
    return _ids(passed), _ids(failed)


def _ids(reports: Any) -> set[str]:
    return {report.nodeid.split("integration/", 1)[-1] for report in reports}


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
