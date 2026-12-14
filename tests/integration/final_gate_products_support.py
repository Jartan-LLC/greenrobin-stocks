"""A test product's step, names and replies, for the final-gate tests that run the product step."""

from collections.abc import Mapping
from decimal import Decimal
from typing import cast

from greenrobin_stocks import Client
from tests.conftest import HttpMock
from tests.integration.final_gate.products import ProductOrder, ProductQuote, ProductStep
from tests.integration.final_gate.safeguards import OrderState, order_state
from tests.integration.final_gate_offline import http_of

API = "https://api.robinhood.com"
PRODUCT_URL = f"{API}/test-products"
ORDERS_URL = f"{PRODUCT_URL}/orders/"


PRODUCT = "FUTX"
CONTRACT = "FUT-CONTRACT-qz9"
ORDER_ID = "0f000001-0000-4000-8000-0000000000f1"
BID, ASK, TICK = "37.46", "37.52", "0.25"


MULTIPLIER = Decimal(5)
"""The test product's multiplier: its far price, 18.50, costs $92.50, under the $100 cap."""
STEP_NAME = "product order"
LINE_NAME = f"{STEP_NAME} ({PRODUCT})"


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
