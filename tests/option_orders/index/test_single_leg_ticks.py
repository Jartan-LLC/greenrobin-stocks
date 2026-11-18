"""An index option's price is checked on that option's own ticks (CAP-004 ST-001 AC-001-5, -5b).

Tick option A ticks in ``0.05`` below a ``3.00`` cutoff and ``0.10`` at or above it; tick option
B in ``0.01`` below it. Both are synthetic XSP options, ordered by contract (through XSP's
index record) and by id, on both clients.
"""

from typing import Any

import pytest

from greenrobin_stocks import Client
from tests.conftest import HttpMock
from tests.option_orders.index.payloads import (
    EXPIRATION,
    LISTING,
    TICK_A,
    TICK_B,
    Option,
    account_reads,
    answer_by_id,
    answer_one_chain,
    answer_placement,
    by_id_read,
    exactly,
    one_chain_lookup,
    order_post,
    order_posts,
    requests,
    single_leg_body,
)

pytestmark = pytest.mark.unit

FORMS = ["contract", "id"]


def answer_lookup(http: HttpMock, option: Option, form: str) -> None:
    if form == "contract":
        answer_one_chain(http, option)
    else:
        answer_by_id(http, option)


def lookup(option: Option, form: str) -> list[Any]:
    return one_chain_lookup(option) if form == "contract" else [by_id_read(option)]


def buy_limit(client: Client, option: Option, form: str, price: str) -> Any:
    if form == "contract":
        return client.order_buy_option_limit(
            "XSP", 1, "open", "debit", price, expiration_date=EXPIRATION, strike=option.strike,
            option_type="call",
        )  # fmt: skip
    return client.order_buy_option_limit_by_id(option.id, 1, "open", "debit", price)


def buy_stop_limit(client: Client, option: Option, form: str, limit: str, stop: str) -> Any:
    if form == "contract":
        return client.order_buy_option_stop_limit(
            "XSP", 1, "open", "debit", limit, stop, expiration_date=EXPIRATION,
            strike=option.strike, option_type="call",
        )  # fmt: skip
    return client.order_buy_option_stop_limit_by_id(option.id, 1, "open", "debit", limit, stop)


@pytest.mark.parametrize("form", FORMS)
@pytest.mark.parametrize("price", ["0.35", "3.00", "3.10"])
def test_a_price_on_its_band_s_tick_is_sent_as_given(
    client: Client, http: HttpMock, form: str, price: str
):
    answer_lookup(http, TICK_A, form)
    answer_placement(http)

    buy_limit(client, TICK_A, form, price)

    assert requests(http) == [
        *lookup(TICK_A, form),
        LISTING,
        order_post(single_leg_body(TICK_A, prices={"price": price})),
    ]


@pytest.mark.parametrize("form", FORMS)
@pytest.mark.parametrize(
    ("price", "message"),
    [
        ("0.37", "price is 0.37, not a multiple of the option's tick 0.05 for prices below 3.00"),
        (
            "3.05",
            "price is 3.05, not a multiple of the option's tick 0.10 for prices at or above 3.00",
        ),
    ],
)
def test_a_price_off_its_band_s_tick_is_refused_after_the_lookup(
    client: Client, http: HttpMock, form: str, price: str, message: str
):
    answer_lookup(http, TICK_A, form)

    with pytest.raises(ValueError, match=exactly(message)):
        buy_limit(client, TICK_A, form, price)

    assert requests(http) == lookup(TICK_A, form)
    assert account_reads(http) == []
    assert order_posts(http) == []


@pytest.mark.parametrize("form", FORMS)
def test_a_cent_band_accepts_a_price_in_cents(client: Client, http: HttpMock, form: str):
    answer_lookup(http, TICK_B, form)
    answer_placement(http)

    buy_limit(client, TICK_B, form, "0.37")

    assert requests(http)[-1] == order_post(single_leg_body(TICK_B, prices={"price": "0.37"}))


@pytest.mark.parametrize("form", FORMS)
def test_a_price_off_whole_cents_is_refused_before_any_request(
    client: Client, http: HttpMock, form: str
):
    with pytest.raises(ValueError, match=r"^price is 0\.375, but .*whole number of cents"):
        buy_limit(client, TICK_B, form, "0.375")

    assert http.calls == []


@pytest.mark.parametrize("form", FORMS)
def test_a_stop_limit_checks_each_price_on_its_own_band(client: Client, http: HttpMock, form: str):
    answer_lookup(http, TICK_A, form)
    answer_placement(http)

    buy_stop_limit(client, TICK_A, form, "3.10", "2.95")

    assert requests(http)[-1] == order_post(
        single_leg_body(TICK_A, trigger="stop", prices={"price": "3.10", "stop_price": "2.95"})
    )


@pytest.mark.parametrize("form", FORMS)
@pytest.mark.parametrize(
    ("limit", "stop", "name"),
    [("3.05", "2.95", "limit_price"), ("3.10", "2.97", "stop_price")],
)
def test_a_stop_limit_price_off_its_band_is_refused_naming_it(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client, http: HttpMock, form: str, limit: str, stop: str, name: str
):
    answer_lookup(http, TICK_A, form)

    with pytest.raises(ValueError, match=rf"^{name} is "):
        buy_stop_limit(client, TICK_A, form, limit, stop)

    assert requests(http) == lookup(TICK_A, form)
