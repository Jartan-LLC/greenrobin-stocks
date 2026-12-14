"""Near-market prices for the final-gate tests that plan a money path's order."""

from decimal import Decimal

from tests.integration.final_gate.safeguards import PriceSide, Quote


def near_price(side: PriceSide, quote: Quote, *_: object) -> Decimal:
    """The quote's own bid for a price below the market, its ask for one above: never far."""
    near = quote.bid if side is PriceSide.BELOW else quote.ask
    assert near is not None
    return near
