"""The final-gate tool's product step, driven offline on the harness client through the gate.

Collection is proved on the real ``gate_products`` package (a subset check only, since
product writers add its modules) and on packages built in ``tmp_path``. The product runs use
``final_gate_scenario``'s answers with every earlier order step skipped for want of a quote
or a held position, so the scripted answers reach the product's approval screen alone; a
test ``ProductStep`` sends its requests through the client's own HTTP client, so the gate
sees each one. "Sends nothing" means ``http.calls`` holds no non-GET request for it. Each
test asserts the product lines only, and their place before the XSP order's step.
"""

import importlib
import json
import sys
import textwrap
from collections.abc import Callable, Iterator, Mapping
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from types import ModuleType
from typing import Any, cast

import pytest

from greenrobin_stocks import Client
from tests.conftest import HttpMock
from tests.integration import gate_products
from tests.integration.final_gate import product_section
from tests.integration.final_gate.confirmation import CONFIRMATION_DECLINED, PLANNED_PREFIX
from tests.integration.final_gate.gate import APPROVAL_WORD
from tests.integration.final_gate.orders import RefusedStep
from tests.integration.final_gate.output import (
    CANCEL_NOTE,
    SCREEN_CLOSE,
    SCREEN_OPEN,
    Outcome,
    Ran,
)
from tests.integration.final_gate.picks import COST_CAP
from tests.integration.final_gate.products import (
    ProductOrder,
    ProductQuote,
    ProductStep,
    collect_product_steps,
)
from tests.integration.final_gate.run import EVERY_STEP_SKIPPED, FAILED_EXIT, RunArguments, run
from tests.integration.final_gate.safeguards import (
    OrderState,
    order_state,
)
from tests.integration.final_gate.selection import selecting
from tests.integration.final_gate.steps import INDEX_OPTION_STEPS, STEPS, GateSection, Step
from tests.integration.final_gate_offline import (
    FINAL_GATE_ACCOUNTS,
    FINAL_GATE_FRACTIONAL,
    FINAL_GATE_OPTION_ID,
    FINAL_GATE_STOCK,
    FINAL_GATE_XSP_ID,
    FinalGateFactory,
    FinalGateRun,
    FinalGateScenarioFactory,
    http_of,
    non_gets,
    with_gate,
)
from tests.integration.test_final_gate_money_paths import near_price

pytestmark = pytest.mark.unit

API = "https://api.robinhood.com"
PRODUCT_URL = f"{API}/test-products"
ORDERS_URL = f"{PRODUCT_URL}/orders/"
GATE = FINAL_GATE_ACCOUNTS[1]
SETTLED = Decimal("95.00")
"""The gate account's settled cash in a product run: under the $100 cap, so the cash check
decides a cost below the cap."""
PRODUCT = "FUTX"
CONTRACT = "FUT-CONTRACT-qz9"
ORDER_ID = "0f000001-0000-4000-8000-0000000000f1"
BID, ASK, TICK = "37.46", "37.52", "0.25"
FAR_PRICE = Decimal("18.50")
"""Half the bid, 18.73, floored to the quote's tick."""
MULTIPLIER = Decimal(5)
"""The test product's multiplier: its far price, 18.50, costs $92.50, under the $100 cap."""
STEP_NAME = "product order"
LINE_NAME = f"{STEP_NAME} ({PRODUCT})"
TEST_PACKAGE = "final_gate_test_products"


def read_account(client: Client) -> object | None:
    answer = http_of(client).get(f"{PRODUCT_URL}/account/")
    answer.raise_for_status()
    return cast("Mapping[str, object]", answer.json())["account"]


def read_quote(client: Client, contract: str) -> ProductQuote:
    answer = http_of(client).get(f"{PRODUCT_URL}/quotes/{contract}/")
    answer.raise_for_status()
    found = cast("Mapping[str, str | None]", answer.json())
    bid, ask, tick = (found[key] for key in ("bid", "ask", "tick"))
    return ProductQuote(
        Decimal(bid) if bid else None,
        Decimal(ask) if ask else None,
        Decimal(tick) if tick else None,
    )


def place(client: Client, order: ProductOrder) -> str:
    body = {
        "contract": order.contract,
        "quantity": str(order.quantity),
        "price": str(order.price),
        "account": order.account_number,
    }
    answer = http_of(client).post(ORDERS_URL, json=body)
    answer.raise_for_status()
    return cast("Mapping[str, str]", answer.json())["id"]


def read_state(client: Client, order_id: str) -> OrderState:
    answer = http_of(client).get(f"{ORDERS_URL}{order_id}/")
    answer.raise_for_status()
    found = cast("Mapping[str, str]", answer.json())
    return order_state(found["state"], Decimal(found["filled"]))


def cancel(client: Client, order_id: str) -> None:
    http_of(client).post(f"{ORDERS_URL}{order_id}/cancel/").raise_for_status()


def futures_cost(order: ProductOrder) -> Decimal:
    return order.price * order.quantity * MULTIPLIER


def settled_cost(_order: ProductOrder) -> Decimal:
    """Exactly the gate account's settled cash."""
    return SETTLED


def beyond_settled_cost(_order: ProductOrder) -> Decimal:
    """One cent more than the gate account's settled cash."""
    return SETTLED + Decimal("0.01")


TEST_STEP = ProductStep(
    product=PRODUCT,
    account=read_account,
    quote=read_quote,
    smallest_quantity=lambda _client, _contract: Decimal(1),
    most_cost=futures_cost,
    place_buy_limit=place,
    order_state=read_state,
    cancel=cancel,
)


def quiet_scenario(
    scenario_factory: FinalGateScenarioFactory, settled: Decimal = SETTLED
) -> RunArguments:
    """Register a run whose order steps before and after the product's all skip unscreened."""
    no_quote = (None, None)
    return scenario_factory(
        accounts=with_gate(cash=f"{settled:f}", unsettled_funds="0.00"),
        positions=[],
        quotes={FINAL_GATE_STOCK: no_quote, FINAL_GATE_FRACTIONAL: no_quote},
        option_quotes={FINAL_GATE_OPTION_ID: no_quote, FINAL_GATE_XSP_ID: no_quote},
    ).arguments


def product_replies(
    http: HttpMock,
    *,
    account: object = None,
    quote: tuple[str | None, str | None, str | None] = (BID, ASK, TICK),
    states: tuple[tuple[str, str], ...] = (("queued", "0"), ("cancelled", "0")),
) -> None:
    """Register the test product's account, quote, order, re-reads and cancel answers."""
    http.get(f"{PRODUCT_URL}/account/", json={"account": account or {"product": PRODUCT}})
    bid, ask, tick = quote
    http.get(f"{PRODUCT_URL}/quotes/{CONTRACT}/", json={"bid": bid, "ask": ask, "tick": tick})
    http.post(ORDERS_URL, json={"id": ORDER_ID})
    for state, filled in states:
        http.get(f"{ORDERS_URL}{ORDER_ID}/", json={"state": state, "filled": filled})
    http.post(f"{ORDERS_URL}{ORDER_ID}/cancel/", json={})


def start(  # noqa: PLR0913 -- the fixtures, the input and the product run's terms
    setup_factory: FinalGateFactory,
    scenario_factory: FinalGateScenarioFactory,
    typed: str = f"{APPROVAL_WORD}\n",
    *,
    steps: tuple[ProductStep, ...] = (TEST_STEP,),
    contracts: Mapping[str, str] | None = None,
    settled: Decimal = SETTLED,
) -> FinalGateRun:
    arguments = replace(
        quiet_scenario(scenario_factory, settled),
        product_contracts={PRODUCT: CONTRACT} if contracts is None else contracts,
        selection=selecting({GateSection.PRODUCTS}, "--only"),
    )
    setup = setup_factory(typed, confirm=APPROVAL_WORD)
    code = run(
        arguments,
        client=setup.client,
        gate=setup.gate,
        clock=setup.clock,
        product_steps=steps,
    )
    return FinalGateRun(setup, code)


def product_orders(http: HttpMock) -> list[Mapping[str, Any]]:
    return [
        json.loads(request.content) for request in non_gets(http) if str(request.url) == ORDERS_URL
    ]


@pytest.fixture
def make_package(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Callable[..., ModuleType]]:
    """Build a package of product modules under a test-only name, from module sources."""
    monkeypatch.setattr(sys, "path", [str(tmp_path), *sys.path])

    def build(**modules: str) -> ModuleType:
        package_dir = tmp_path / TEST_PACKAGE
        package_dir.mkdir()
        (package_dir / "__init__.py").write_text('"""Test-made product modules."""\n')
        for name, source in modules.items():
            (package_dir / f"{name}.py").write_text(textwrap.dedent(source))
        return importlib.import_module(TEST_PACKAGE)

    yield build
    for name in [name for name in sys.modules if name.split(".")[0] == TEST_PACKAGE]:
        del sys.modules[name]


def declaring(*products: str) -> str:
    """A product module's source declaring one test step per product."""
    steps = "".join(f"replace(TEST_STEP, product={product!r}), " for product in products)
    return f"""
        from dataclasses import replace

        from tests.integration.test_final_gate_products import TEST_STEP

        STEPS = ({steps})
    """


def test_collecting_the_real_package_gives_only_product_steps() -> None:
    steps = collect_product_steps()

    assert all(isinstance(step, ProductStep) for step in steps)


def test_a_packages_modules_are_collected_in_name_order(
    make_package: Callable[..., ModuleType],
) -> None:
    # GIVEN modules written in the reverse of their name order
    package = make_package(zz_second=declaring("third"), aa_first=declaring("first", "second"))

    steps = collect_product_steps(package)

    assert [step.product for step in steps] == ["first", "second", "third"]


@pytest.mark.parametrize(
    "source",
    ['"""Declares nothing."""\n', "STEPS = ['not a product step']\n"],
    ids=["no STEPS", "STEPS not of ProductStep"],
)
def test_a_module_without_a_steps_tuple_is_named(
    make_package: Callable[..., ModuleType], source: str
) -> None:
    package = make_package(aa_good=declaring("first"), bb_bad=source)

    # WHEN / THEN
    with pytest.raises(TypeError, match=rf"^{TEST_PACKAGE}\.bb_bad "):
        collect_product_steps(package)


def test_the_product_row_comes_before_the_xsp_buy() -> None:
    sections = [step.section for step in STEPS]
    first_index_option = next(i for i, step in enumerate(STEPS) if step in INDEX_OPTION_STEPS)

    assert sections.index(GateSection.PRODUCTS) < first_index_option
    assert STEPS[sections.index(GateSection.PRODUCTS)].name == STEP_NAME


def test_with_no_product_step_the_line_says_so_and_run_never_scans_the_package(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # GIVEN the real package holding a module that declares a step
    (tmp_path / "aa_planted.py").write_text(textwrap.dedent(declaring("PLANTEDX")))
    monkeypatch.setattr(gate_products, "__path__", [str(tmp_path)])
    product_replies(http)
    arguments = replace(
        quiet_scenario(final_gate_scenario), product_contracts={"PLANTEDX": CONTRACT}
    )

    for explicit in (True, False):
        setup = final_gate_setup(f"{APPROVAL_WORD}\n")

        # WHEN run without product steps, explicitly and by the default
        extra: dict[str, Any] = {"product_steps": ()} if explicit else {}
        code = run(
            arguments,
            client=setup.client,
            gate=setup.gate,
            clock=setup.clock,
            **extra,
        )

        ran = FinalGateRun(setup, code)
        assert ran.outcome(STEP_NAME) == "skipped, no product step"
        assert not [line for line in ran.lines if "PLANTEDX" in line]
        assert ran.outside.index(f"{STEP_NAME}: skipped, no product step") < ran.outside.index(
            next(line for line in ran.outside if line.startswith("XSP buy limit: "))
        )
    assert not non_gets(http)
    assert f"{TEST_PACKAGE}" not in sys.modules
    assert not [name for name in sys.modules if name.endswith(".aa_planted")]


@pytest.mark.parametrize(
    ("status", "reason"),
    [
        pytest.param(200, "product not enabled", id="account read gives None"),
        pytest.param(
            404,
            "product account not read, HTTPStatusError, no status",
            id="account read fails",
        ),
    ],
)
def test_a_product_the_account_doesnt_show_enabled_is_skipped(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    status: int,
    reason: str,
) -> None:
    # GIVEN a product whose account read gives None, or fails
    if status == 200:
        http.get(f"{PRODUCT_URL}/account/", json={"account": None})
    else:
        http.get(f"{PRODUCT_URL}/account/", json={"detail": "no"}, status=status)

    ran = start(final_gate_setup, final_gate_scenario)

    assert ran.outcome(LINE_NAME) == f"skipped, {reason}"
    assert ran.outcome(STEP_NAME) is None
    assert not non_gets(http)
    assert ran.outside[-1].startswith(f"{EVERY_STEP_SKIPPED}products: ")
    assert ran.code == FAILED_EXIT


def test_a_product_with_no_contract_named_is_skipped(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    product_replies(http)

    # WHEN a contract is named for another product only
    ran = start(final_gate_setup, final_gate_scenario, contracts={"OTHERX": CONTRACT})

    assert ran.outcome(LINE_NAME) == "skipped, no contract named"
    assert not non_gets(http)
    assert not [
        call
        for call in http.calls
        if "/quotes/" in str(call.request.url) and str(call.request.url).startswith(PRODUCT_URL)
    ]


def test_a_product_order_rests_at_half_the_bid_through_the_screen_and_is_cancelled(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    # GIVEN an order that reads open twice after its cancel, then cancelled
    open_read = ("queued", "0")
    product_replies(http, states=(open_read, open_read, open_read, ("cancelled", "0")))

    ran = start(final_gate_setup, final_gate_scenario)

    # THEN one order, at half the bid on the tick, in the gate account
    assert product_orders(http) == [
        {"contract": CONTRACT, "quantity": "1", "price": str(FAR_PRICE), "account": GATE.number}
    ]
    # THEN shown on the approval screen with the step's own cost and the cancel note
    screen = ran.lines[ran.lines.index(SCREEN_OPEN) : ran.lines.index(SCREEN_CLOSE) + 1]
    assert f"step: {LINE_NAME}" in screen
    assert (
        f"most it can cost: {futures_cost(ProductOrder(CONTRACT, Decimal(1), FAR_PRICE, GATE.number))}"
        in screen
    )
    assert CANCEL_NOTE in screen
    assert screen.count(SCREEN_OPEN) == 1
    # THEN cancelled by its id, and confirmed
    assert [str(request.url) for request in non_gets(http)] == [
        ORDERS_URL,
        f"{ORDERS_URL}{ORDER_ID}/cancel/",
    ]
    assert ran.outcome(LINE_NAME) == "rested, cancel confirmed"
    assert ran.outside[-1] == f"{LINE_NAME}: rested, cancel confirmed"
    assert ran.code == 0


@pytest.mark.parametrize(
    ("quote", "most_cost", "outcome"),
    [
        (("0.40", "0.45", TICK), futures_cost, "skipped, too near the market"),
        ((None, ASK, TICK), futures_cost, "skipped, no quote"),
        ((BID, ASK, None), futures_cost, "skipped, no quote"),
        (
            (BID, ASK, TICK),
            beyond_settled_cost,
            "skipped, settled cash short",
        ),
    ],
    ids=["too near", "no bid", "no tick", "settled cash short"],
)
def test_a_product_order_its_safeguards_refuse_is_skipped_with_nothing_sent(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    quote: tuple[str | None, str | None, str | None],
    most_cost: Callable[[ProductOrder], Decimal],
    outcome: str,
) -> None:
    product_replies(http, quote=quote)

    ran = start(
        final_gate_setup, final_gate_scenario, steps=(replace(TEST_STEP, most_cost=most_cost),)
    )

    assert ran.outcome(LINE_NAME) == outcome
    assert SCREEN_OPEN not in ran.lines
    assert not non_gets(http)
    assert ran.outside[-1].startswith(f"{EVERY_STEP_SKIPPED}products: ")
    assert ran.code == FAILED_EXIT


def test_settled_cash_that_just_covers_the_product_order_lets_it_go_on(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    product_replies(http)

    # WHEN the most it can cost is exactly the settled cash
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        steps=(replace(TEST_STEP, most_cost=settled_cost),),
    )

    assert ran.outcome(LINE_NAME) == "rested, cancel confirmed"


def costing(most: Decimal) -> Callable[[ProductOrder], Decimal]:
    """A product's cost that is ``most`` whatever the order."""

    def cost(_order: ProductOrder) -> Decimal:
        return most

    return cost


@pytest.mark.parametrize(
    ("most", "outcome"),
    [
        pytest.param(COST_CAP, "rested, cancel confirmed", id="exactly-the-cap"),
        pytest.param(COST_CAP + Decimal("0.01"), "skipped, costs more than $100", id="a-cent-over"),
    ],
)
def test_a_product_order_is_capped_at_100_dollars_at_its_send(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    most: Decimal,
    outcome: str,
) -> None:
    # GIVEN settled cash well over the cap, so the cap alone decides
    product_replies(http)

    ran = start(
        final_gate_setup,
        final_gate_scenario,
        steps=(replace(TEST_STEP, most_cost=costing(most)),),
        settled=Decimal(500),
    )

    assert ran.outcome(LINE_NAME) == outcome
    assert len(product_orders(http)) == (1 if outcome.startswith("rested") else 0)


def test_a_product_order_priced_near_the_market_is_skipped_before_its_screen(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # GIVEN the step's price function gives the bid, a price the market may fill at once
    product_replies(http)
    monkeypatch.setattr(product_section, "step_price", near_price)

    ran = start(final_gate_setup, final_gate_scenario)

    assert ran.outcome(LINE_NAME) == "skipped, too near the market"
    assert SCREEN_OPEN not in ran.lines
    assert product_orders(http) == []


def placed_without_an_id(client: Client, order: ProductOrder) -> str:
    """Place the order, and give back an answer with no id."""
    place(client, order)
    return ""


def test_a_product_order_answered_without_an_id_stops_with_it_still_open(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    # An order with no id can be neither read back nor cancelled
    product_replies(http)

    ran = start(
        final_gate_setup,
        final_gate_scenario,
        steps=(replace(TEST_STEP, place_buy_limit=placed_without_an_id),),
    )

    assert ran.outside[-2:] == [
        f"stopped at {LINE_NAME}: order answer without an id",
        f"still open: {LINE_NAME}",
    ]
    assert len(product_orders(http)) == 1


def test_a_declined_product_order_sends_nothing_and_the_run_goes_on(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    product_replies(http)

    ran = start(final_gate_setup, final_gate_scenario, "no\n")

    assert ran.outcome(LINE_NAME) == "declined"
    assert not non_gets(http)
    assert not any(line.startswith("stopped at ") for line in ran.outside)
    assert ran.code == 0


@pytest.mark.parametrize(
    ("states", "cancels"),
    [
        ((("filled", "1"),), 0),
        ((("queued", "0"), ("queued", "0.5")), 1),
    ],
    ids=["filled in its first read", "partly filled after its cancel"],
)
def test_a_product_fill_stops_the_run(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    states: tuple[tuple[str, str], ...],
    cancels: int,
) -> None:
    product_replies(http, states=states)

    ran = start(final_gate_setup, final_gate_scenario)

    assert ran.code == FAILED_EXIT
    stop = next(line for line in ran.outside if line.startswith("stopped at "))
    assert stop.startswith(f"stopped at {LINE_NAME}: ")
    assert "filled" in stop
    assert f"round trip unfinished: {LINE_NAME}" in ran.outside
    assert ran.outcome("XSP buy limit") is None
    assert len(product_orders(http)) == 1
    assert len(non_gets(http)) == 1 + cancels


def test_a_refusal_ending_the_order_section_runs_no_later_product_row(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    monkeypatch: pytest.MonkeyPatch,
    http: HttpMock,
) -> None:
    # GIVEN two products, the first refused in the way that ends the order section, as the XSP
    # buy limit's refusal does; the product's reads answered for the planned figures
    product_replies(http)
    ordered: list[str] = []

    def refused(_section: object, _step: Step, product: ProductStep) -> Outcome:
        ordered.append(product.product)
        raise RefusedStep(RuntimeError("planted"), Ran.YES, ends_section=True)

    monkeypatch.setattr(product_section.ProductSection, "_order", refused)
    later = replace(TEST_STEP, product="FUTY")

    ran = start(final_gate_setup, final_gate_scenario, steps=(TEST_STEP, later))

    assert ordered == [PRODUCT]
    assert ran.outcome(LINE_NAME) == "rejected, RuntimeError, no status"
    assert ran.outcome(f"{STEP_NAME} (FUTY)") is None


def test_a_stray_order_request_from_a_product_read_is_refused_with_nothing_sent(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    # GIVEN a product whose account read also places an order
    def placing_account(client: Client) -> object | None:
        place(client, ProductOrder(CONTRACT, Decimal(1), FAR_PRICE, GATE.number))
        return read_account(client)

    product_replies(http)

    ran = start(
        final_gate_setup, final_gate_scenario, steps=(replace(TEST_STEP, account=placing_account),)
    )

    # THEN the gate refused it: nothing sent, no screen
    assert not non_gets(http)
    assert SCREEN_OPEN not in ran.lines
    assert ran.outcome(LINE_NAME) == "skipped, product account not read, Refused, no status"


def test_a_stray_cancel_of_another_order_is_refused_and_stops_with_the_order_open(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    # GIVEN a product whose cancel names an order this run didn't place
    other = "0f000099-0000-4000-8000-0000000000f9"

    def cancel_other(client: Client, _order_id: str) -> None:
        cancel(client, other)

    http.post(f"{ORDERS_URL}{other}/cancel/", json={})
    product_replies(http)

    ran = start(
        final_gate_setup,
        final_gate_scenario,
        steps=(replace(TEST_STEP, cancel=cancel_other),),
    )

    # THEN only the approved order was sent; the run stopped with it still open
    assert [str(request.url) for request in non_gets(http)] == [ORDERS_URL]
    assert ran.code == FAILED_EXIT
    assert ran.outcome(LINE_NAME) == "rejected, Refused, no status"
    assert f"stopped at {LINE_NAME}: Refused, no status" in ran.outside
    assert f"still open: {LINE_NAME}" in ran.outside


# The planned figures on the confirmation screen.


def planned(ran: FinalGateRun) -> list[str]:
    return [line for line in ran.confirmation if line.startswith(PLANNED_PREFIX)]


def test_each_product_row_plans_with_its_price_and_the_cost_its_writer_gives(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    # GIVEN a second product with no contract named
    product_replies(http)
    later = replace(TEST_STEP, product="FUTY")

    ran = start(final_gate_setup, final_gate_scenario, steps=(TEST_STEP, later))

    # THEN its price half the bid on the tick, its cost the writer's, 18.50 x 1 x 5
    assert planned(ran) == [
        f"planned {LINE_NAME}: price {FAR_PRICE}, cash need {FAR_PRICE * MULTIPLIER}",
        f"planned {STEP_NAME} (FUTY): no contract named",
    ]
    assert ran.outcome(LINE_NAME) == "rested, cancel confirmed"
    assert [order["price"] for order in product_orders(http)] == [str(FAR_PRICE)]


def test_a_product_not_enabled_plans_as_product_not_enabled(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    http.get(f"{PRODUCT_URL}/account/", json={"account": None})

    ran = start(final_gate_setup, final_gate_scenario)

    assert planned(ran) == [f"planned {LINE_NAME}: product not enabled"]


def test_a_run_declined_at_the_screen_plans_the_product_rows_and_sends_nothing(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    product_replies(http)
    arguments = replace(
        quiet_scenario(final_gate_scenario, SETTLED),
        product_contracts={PRODUCT: CONTRACT},
        selection=selecting({GateSection.PRODUCTS}, "--only"),
    )
    setup = final_gate_setup(f"{APPROVAL_WORD}\n", confirm="no")

    code = run(
        arguments,
        client=setup.client,
        gate=setup.gate,
        clock=setup.clock,
        product_steps=(TEST_STEP,),
    )

    ran = FinalGateRun(setup, code)
    assert planned(ran) == [
        f"planned {LINE_NAME}: price {FAR_PRICE}, cash need {FAR_PRICE * MULTIPLIER}"
    ]
    assert ran.outside[-1] == f"stopped at confirmation: {CONFIRMATION_DECLINED}"
    assert non_gets(http) == []
