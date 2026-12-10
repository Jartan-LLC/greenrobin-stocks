"""The product step's seam: what a product writer declares, and how the tool collects it.

A module of :mod:`tests.integration.gate_products` declares ``STEPS``, a tuple of
:class:`ProductStep`; :func:`collect_product_steps` imports those modules in name order and
joins their steps. Only the tool's command collects them: ``run`` takes the steps it is
given, so no offline run depends on what the package holds.
"""

import importlib
import pkgutil
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from types import ModuleType
from typing import cast

from greenrobin_stocks import Client
from tests.integration import gate_products
from tests.integration.final_gate.safeguards import (
    OrderState,
)


@dataclass(frozen=True)
class ProductQuote:
    """A product contract's quote, as its step reads it.

    Attributes:
        bid: The bid, or ``None`` without one.
        ask: The ask, or ``None`` without one.
        tick: The contract's price increment, or ``None`` when the read gives none.
    """

    bid: Decimal | None
    ask: Decimal | None
    tick: Decimal | None


@dataclass(frozen=True)
class ProductOrder:
    """The one buy limit a product step places, as the tool chose it.

    Both the cost check and the placing read this one value, so neither can take the
    quantity for the price.

    Attributes:
        contract: The contract the owner named for the product.
        quantity: The contract's smallest order quantity.
        price: The buy limit's price, far below the market.
        account_number: The gate account's number.
    """

    contract: str
    quantity: Decimal
    price: Decimal
    account_number: str


@dataclass(frozen=True)
class ProductStep:
    """One product's resting buy limit, declared by its writer; the tool does the rest.

    Attributes:
        product: The product's name, which its step line shows.
        account: Reads the account's product account; ``None`` means the product isn't
            enabled.
        quote: Reads a named contract's quote and price tick.
        smallest_quantity: Reads a named contract's smallest order quantity.
        most_cost: The most an order can cost.
        place_buy_limit: Places an order and returns its id.
        order_state: Re-reads an order, by its id, as one of the tool's order states.
        cancel: Cancels an order by its id.
    """

    product: str
    account: Callable[[Client], object | None]
    quote: Callable[[Client, str], ProductQuote]
    smallest_quantity: Callable[[Client, str], Decimal]
    most_cost: Callable[[ProductOrder], Decimal]
    place_buy_limit: Callable[[Client, ProductOrder], str]
    order_state: Callable[[Client, str], OrderState]
    cancel: Callable[[Client, str], None]


def collect_product_steps(package: ModuleType = gate_products) -> tuple[ProductStep, ...]:
    """Import each module of ``package`` in name order and join their ``STEPS``.

    Args:
        package: The package of product modules.

    Returns:
        Every module's steps, in module-name order, then in each module's order.

    Raises:
        TypeError: A module declares no ``STEPS`` tuple of :class:`ProductStep`; the
            message names it.
    """
    collected: list[ProductStep] = []
    names = sorted(found.name for found in pkgutil.iter_modules(package.__path__))
    for name in names:
        module_name = f"{package.__name__}.{name}"
        steps: object = getattr(importlib.import_module(module_name), "STEPS", None)
        declared = cast("tuple[object, ...]", steps) if isinstance(steps, tuple) else None
        found = [step for step in declared or () if isinstance(step, ProductStep)]
        if declared is None or len(found) != len(declared):
            msg = f"{module_name} declares no STEPS tuple of ProductStep"
            raise TypeError(msg)
        collected += found
    return tuple(collected)
