"""The product orders: one buy limit per product step a module of ``gate_products`` adds.

Each row, ``product order (<product>)``, prices its buy limit far below the product's quote
on its tick, caps the cost its writer gives at ``COST_CAP``, checks settled cash, and places it
through the order desk, then cancels it and waits for the cancel to show.

Each row's order and cost come from one pricing half, :meth:`ProductSection._figures`, which its
runner calls before its cash check, and its plan calls for the confirmation screen
(:meth:`ProductSection.plans`).
"""

from collections.abc import Callable, Mapping, Sequence
from decimal import Decimal
from typing import Final

from greenrobin_stocks import (
    Client,
)
from tests.integration.final_gate.confirmation import Plan, plan_of
from tests.integration.final_gate.orders import (
    CANCEL_WAIT_SECONDS,
    OrderDesk,
    Skip,
    Stop,
    same_state,
)
from tests.integration.final_gate.output import (
    RESTED,
    Ending,
    Outcome,
)
from tests.integration.final_gate.picks import (
    COST_CAP,
    OVER_CAP,
)
from tests.integration.final_gate.products import ProductOrder, ProductStep
from tests.integration.final_gate.safeguards import (
    NO_QUOTE,
    OrderState,
    PriceSide,
    Quote,
    step_price,
)
from tests.integration.final_gate.steps import (
    Step,
)

NO_PRODUCT_STEP: Final = "no product step"
NOT_ENABLED: Final = "product not enabled"
NO_CONTRACT: Final = "no contract named"


class ProductSection:
    """The product order rows, each on the gate account through the order desk."""

    def __init__(
        self,
        desk: OrderDesk,
        *,
        client: Client,
        number: str,
        steps: Sequence[ProductStep],
        contracts: Mapping[str, str],
    ) -> None:
        """Place on ``desk`` through ``client``, on the gate account ``number``.

        Args:
            desk: The run's order desk.
            client: The run's client, every non-GET request through the gate.
            number: The gate account's number, which every order takes.
            steps: The product steps to run.
            contracts: The contract the owner named for each product.
        """
        self._desk = desk
        self._client = client
        self._number = number
        self._steps = tuple(steps)
        self._contracts = contracts

    def rows(self, step: Step) -> list[tuple[Step, Callable[[Step], Outcome]]]:
        """Each product's row of ``step``, the product order step, with its runner."""
        return [
            (row, lambda row, product=product: self._order(row, product))
            for row, product in self._products(step)
        ]

    def plans(self, step: Step) -> list[Plan]:
        """Each product's row of ``step`` planned, for the confirmation screen.

        A row's plan calls the pricing half its runner calls, on reads made now, and leaves the
        settled cash to the step.
        """
        return [
            plan_of(row, lambda product=product: self._planned(product))
            for row, product in self._products(step)
        ]

    def _products(self, step: Step) -> list[tuple[Step, ProductStep]]:
        return [
            (Step(f"{step.name} ({product.product})", step.section, step.session), product)
            for product in self._steps
        ]

    def _planned(self, product: ProductStep) -> tuple[Decimal, Decimal]:
        order, most = self._figures(product)
        return order.price, most

    def _order(self, step: Step, product: ProductStep) -> Outcome:
        client = self._client
        order, most = self._figures(product)
        self._desk.check_cash(most)
        screen = self._desk.screen(step, most, Ending.AT_ONCE)
        order_id = self._desk.send(step, screen, lambda: product.place_buy_limit(client, order))
        if not order_id:
            raise Stop(step.name, "order answer without an id")

        def reread() -> OrderState:
            return product.order_state(client, order_id)

        self._desk.cancel_read(
            step,
            order_id,
            reread,
            same_state,
            cancel=lambda: product.cancel(client, order_id),
            confirm=lambda: self._desk.await_state(
                step, reread, same_state, OrderState.CANCELLED, CANCEL_WAIT_SECONDS
            ),
        )
        return Outcome(RESTED)

    def _figures(self, product: ProductStep) -> tuple[ProductOrder, Decimal]:
        """A row's pricing half: its buy limit far below the quote read now, and the cost its
        writer gives.

        Skipped when the account doesn't show the product enabled, no contract is named, the
        price is near the market or the cost is over ``COST_CAP``.
        """
        client = self._client
        if self._desk.skip_unless_read(lambda: product.account(client), "product account") is None:
            raise Skip(NOT_ENABLED)
        contract = self._contracts.get(product.product)
        if contract is None:
            raise Skip(NO_CONTRACT)
        found = self._desk.skip_unless_read(
            lambda: product.quote(client, contract), "product quote"
        )
        if found.tick is None or found.tick <= 0:
            raise Skip(NO_QUOTE)
        quote = Quote(found.bid, found.ask)
        price = step_price(PriceSide.BELOW, quote, found.tick)
        if isinstance(price, str):
            raise Skip(price)
        self._desk.check_far(PriceSide.BELOW, price, quote)
        quantity = self._desk.skip_unless_read(
            lambda: product.smallest_quantity(client, contract), "smallest quantity"
        )
        order = ProductOrder(contract, quantity, price, self._number)
        most = product.most_cost(order)
        # A product's writer gives its cost, so the tool's own cap bounds it, as an option's.
        if most > COST_CAP:
            raise Skip(OVER_CAP.format(cap=COST_CAP))
        return order, most
