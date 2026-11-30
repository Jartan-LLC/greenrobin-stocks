"""A refused argument sends nothing; an off-tick price or an inactive option stops after the lookup.

Every case runs on both clients through the methods. A refused-argument case serves every read
and the POST and asserts ``http.calls == []``, so only the refusal keeps the transport empty. A
tick case serves the same, then asserts the requests are the lookup's alone: no account read, no
POST. An inactive option stops only an opening order; a closing order on it is sent. Each
refusal is shown on every method that takes the argument; the ``_by_id`` twins take all but
``option_type`` and ``strike``.
"""

from collections.abc import Callable
from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import Client, InactiveOptionError, IncompleteResponseError, OptionOrder
from tests.conftest import HttpMock
from tests.option_orders.placement.support import (
    COMMITTED_TICKS,
    CONTRACT_METHODS,
    ID_LOOKUP,
    ID_METHODS,
    LISTING,
    MARKET_METHODS,
    METHODS,
    OPTION_ID,
    ORDERS_URL,
    PRICE_METHODS,
    PRICE_NAMES,
    SPLIT_TICKS,
    STOP_LIMIT_METHODS,
    answer_id_lookup,
    answer_listing,
    answer_lookup,
    answer_placement,
    answer_post,
    exactly,
    kind_of,
    lookup_requests,
    option_record,
    place,
    requests,
)

pytestmark = pytest.mark.unit

BUYS = [name for name in METHODS if "_buy_" in name]
SELLS = [name for name in METHODS if "_sell_" in name]


def price_arguments() -> list[tuple[str, str]]:
    """Each (method, price argument) pair, every price of every price method."""
    return [(name, price) for name in PRICE_METHODS for price in PRICE_NAMES[kind_of(name)]]


def number_arguments() -> list[tuple[str, str]]:
    """Each (method, number argument) pair: quantity, the prices, and strike by contract."""
    return [
        *[(name, "quantity") for name in METHODS],
        *price_arguments(),
        *[(name, "strike") for name in CONTRACT_METHODS],
    ]


def refused(client: Client, http: HttpMock, name: str, **overrides: object) -> None:
    """Serve a whole placement, then call ``name`` with ``overrides`` inside ``pytest.raises``."""
    answer_placement(http, name)
    place(client, name, **overrides)


# The numeric-input rule on every number


@pytest.mark.parametrize(("name", "argument"), number_arguments())
@pytest.mark.parametrize(
    ("value", "type_name"),
    [(0.35, "float"), (True, "bool"), (None, "NoneType"), ([1], "list")],
)
def test_a_number_of_a_refused_type_raises_type_error_naming_it_and_sends_nothing(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client, http: HttpMock, name: str, argument: str, value: object, type_name: str
):
    with pytest.raises(
        TypeError, match=f"^{argument} must be a Decimal, a str or an int, not {type_name}"
    ):
        refused(client, http, name, **{argument: value})

    assert http.calls == []


@pytest.mark.parametrize(("name", "argument"), number_arguments())
def test_a_float_refusal_carries_the_fix_hint(
    client: Client, http: HttpMock, name: str, argument: str
):
    with pytest.raises(TypeError, match=r"pass it as a string, '0\.35'"):
        refused(client, http, name, **{argument: 0.35})

    assert http.calls == []


@pytest.mark.parametrize(("name", "argument"), number_arguments())
@pytest.mark.parametrize("value", ["abc", "nan", "1e"])
def test_a_string_that_isnt_a_finite_number_raises_value_error_and_sends_nothing(
    client: Client, http: HttpMock, name: str, argument: str, value: str
):
    with pytest.raises(
        ValueError, match=exactly(f"{argument} must be a finite decimal number, not {value!r}")
    ):
        refused(client, http, name, **{argument: value})

    assert http.calls == []


# Whole, positive contracts


@pytest.mark.parametrize("name", METHODS)
@pytest.mark.parametrize(
    ("value", "shown"),
    [(0, "0"), (-1, "-1"), (Decimal("1.5"), "1.5"), ("0.5", "0.5"), ("2.5", "2.5")],
)
def test_a_quantity_not_a_positive_whole_number_is_refused_and_sends_nothing(
    client: Client, http: HttpMock, name: str, value: object, shown: str
):
    text = f"quantity must be a positive whole number of contracts, not {shown}"

    with pytest.raises(ValueError, match=exactly(text)):
        refused(client, http, name, quantity=value)

    assert http.calls == []


@pytest.mark.parametrize("name", METHODS)
@pytest.mark.parametrize("value", [2, "2", Decimal(2)])
def test_a_whole_quantity_is_accepted(client: Client, http: HttpMock, name: str, value: object):
    answer_placement(http, name)

    place(client, name, quantity=value)

    assert requests(http)[-1][3]["quantity"] == "2"


# Positive prices


@pytest.mark.parametrize(("name", "argument"), price_arguments())
@pytest.mark.parametrize(("value", "shown"), [(0, "0"), ("-0.35", "-0.35"), (-1, "-1")])
def test_a_price_zero_or_below_is_refused_and_sends_nothing(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client, http: HttpMock, name: str, argument: str, value: object, shown: str
):
    with pytest.raises(
        ValueError, match=exactly(f"{argument} must be a positive price, not {shown}")
    ):
        refused(client, http, name, **{argument: value})

    assert http.calls == []


# Whole cents, before any request


@pytest.mark.parametrize(("name", "argument"), price_arguments())
@pytest.mark.parametrize("value", ["0.355", "0.37733", "0.001"])
def test_a_price_finer_than_a_cent_is_refused_and_sends_nothing(
    client: Client, http: HttpMock, name: str, argument: str, value: str
):
    text = f"{argument} is {value}, but an option price is a whole number of cents ($0.01)"

    with pytest.raises(ValueError, match=exactly(text)):
        refused(client, http, name, **{argument: value})

    assert http.calls == []


# Choices, exact members only


CHOICES = [
    ("position_effect", "'open', 'close'", ["opened", "OPEN", " open", ""]),
    ("credit_or_debit", "'credit', 'debit'", ["both", "Debit", ""]),
    ("time_in_force", "'gtc', 'gfd', 'ioc', 'opg'", ["gtd", "GTC", "day", ""]),
]


@pytest.mark.parametrize("name", METHODS)
@pytest.mark.parametrize(
    ("argument", "accepted", "value"),
    [(argument, accepted, value) for argument, accepted, values in CHOICES for value in values],
)
def test_a_choice_outside_its_values_is_refused_listing_them_and_sends_nothing(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client, http: HttpMock, name: str, argument: str, accepted: str, value: str
):
    text = f"{argument} must be one of {accepted}, not {value!r}"

    with pytest.raises(ValueError, match=exactly(text)):
        refused(client, http, name, **{argument: value})

    assert http.calls == []


@pytest.mark.parametrize("name", MARKET_METHODS)
def test_a_market_order_given_gtc_is_refused_and_sends_nothing(
    client: Client, http: HttpMock, name: str
):
    text = (
        "time_in_force 'gtc' is refused for a market order, which takes 'gfd', 'ioc' or 'opg': "
        'pass time_in_force="gfd"'
    )

    with pytest.raises(ValueError, match=exactly(text)):
        refused(client, http, name, time_in_force="gtc")

    assert http.calls == []


@pytest.mark.parametrize("name", CONTRACT_METHODS)
@pytest.mark.parametrize("value", ["both", "CALL", "Put", "calls", ""])
def test_an_option_type_other_than_call_or_put_is_refused_and_sends_nothing(
    client: Client, http: HttpMock, name: str, value: str
):
    text = f"option_type must be one of 'call', 'put', not {value!r}"

    with pytest.raises(ValueError, match=exactly(text)):
        refused(client, http, name, option_type=value)

    assert http.calls == []


@pytest.mark.parametrize("name", METHODS)
@pytest.mark.parametrize("argument", ["position_effect", "credit_or_debit", "time_in_force"])
@pytest.mark.parametrize(
    ("value", "type_name"), [(1, "int"), (None, "NoneType"), (b"open", "bytes")]
)
def test_a_choice_that_isnt_a_str_raises_type_error_naming_it_and_sends_nothing(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client, http: HttpMock, name: str, argument: str, value: object, type_name: str
):
    with pytest.raises(TypeError, match=exactly(f"{argument} must be a str, not {type_name}")):
        refused(client, http, name, **{argument: value})

    assert http.calls == []


@pytest.mark.parametrize("name", CONTRACT_METHODS)
def test_an_option_type_that_isnt_a_str_raises_type_error_and_sends_nothing(
    client: Client, http: HttpMock, name: str
):
    with pytest.raises(TypeError, match=exactly("option_type must be a str, not NoneType")):
        refused(client, http, name, option_type=None)

    assert http.calls == []


# A buy pays a premium, a sell receives one

SIDE_RULE = "but a buy pays a premium ('debit') and a sell receives one ('credit')"


@pytest.mark.parametrize("name", BUYS)
def test_a_buy_marked_credit_is_refused_and_sends_nothing(
    client: Client, http: HttpMock, name: str
):
    with pytest.raises(ValueError, match=exactly(f"credit_or_debit is 'credit', {SIDE_RULE}")):
        refused(client, http, name, credit_or_debit="credit")

    assert http.calls == []


@pytest.mark.parametrize("name", SELLS)
def test_a_sell_marked_debit_is_refused_and_sends_nothing(
    client: Client, http: HttpMock, name: str
):
    with pytest.raises(ValueError, match=exactly(f"credit_or_debit is 'debit', {SIDE_RULE}")):
        refused(client, http, name, credit_or_debit="debit")

    assert http.calls == []


# account_number, checked before any request (selection's check)


@pytest.mark.parametrize("name", METHODS)
@pytest.mark.parametrize(
    ("value", "error"),
    [("", ValueError), ("../orders", ValueError), ("9000 0001", ValueError), (12345, TypeError)],
)
def test_a_refused_account_number_sends_nothing(
    client: Client, http: HttpMock, name: str, value: object, error: type[Exception]
):
    with pytest.raises(error, match=r"^account_number must be"):
        refused(client, http, name, account_number=value)

    assert http.calls == []


# Signature order, the first failure raised


@pytest.mark.parametrize("name", METHODS)
def test_a_bad_quantity_is_reported_before_a_bad_time_in_force(
    client: Client, http: HttpMock, name: str
):
    with pytest.raises(ValueError, match=r"^quantity "):
        refused(client, http, name, quantity=0, time_in_force="gtd")

    assert http.calls == []


@pytest.mark.parametrize("name", METHODS)
def test_a_bad_position_effect_is_reported_before_a_bad_direction_and_account(
    client: Client, http: HttpMock, name: str
):
    with pytest.raises(ValueError, match=r"^position_effect "):
        refused(client, http, name, position_effect="x", credit_or_debit="x", account_number="")

    assert http.calls == []


@pytest.mark.parametrize("name", CONTRACT_METHODS)
def test_a_bad_strike_is_refused_naming_strike_before_option_type(
    client: Client, http: HttpMock, name: str
):
    with pytest.raises(
        ValueError, match=exactly("strike must be a finite decimal number, not 'x'")
    ):
        refused(client, http, name, strike="x", option_type="both")

    assert http.calls == []


@pytest.mark.parametrize("name", STOP_LIMIT_METHODS)
def test_the_limit_price_is_checked_before_the_stop_price(
    client: Client, http: HttpMock, name: str
):
    with pytest.raises(ValueError, match=r"^limit_price "):
        refused(client, http, name, limit_price="0", stop_price="0")

    assert http.calls == []


# The option's tick, after the lookup's reads


def answer_ticked(http: HttpMock, name: str, min_ticks: object) -> None:
    """Serve the lookup with ``min_ticks`` on the option, the listing and the POST."""
    answer_lookup(http, name, min_ticks)
    answer_listing(http)
    answer_post(http)


def off_tick(argument: str, value: str, tick: str, band: str) -> str:
    return f"{argument} is {value}, not a multiple of the option's tick {tick} for prices {band}"


@pytest.mark.parametrize(("name", "argument"), price_arguments())
@pytest.mark.parametrize(
    ("value", "band"),
    [("0.37", "below 1.55"), ("1.62", "at or above 1.55"), ("1.56", "at or above 1.55")],
)
def test_a_price_off_the_committed_tick_is_refused_after_the_lookup_alone(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client, http: HttpMock, name: str, argument: str, value: str, band: str
):
    answer_ticked(http, name, COMMITTED_TICKS)

    with pytest.raises(ValueError, match=exactly(off_tick(argument, value, "0.05", band))):
        place(client, name, **{argument: value})

    assert requests(http) == lookup_requests(name)


@pytest.mark.parametrize(("name", "argument"), price_arguments())
@pytest.mark.parametrize("value", ["0.35", "1.60", "0.350", "1.55"])
def test_a_price_on_the_committed_tick_is_sent_as_given(
    client: Client, http: HttpMock, name: str, argument: str, value: str
):
    answer_ticked(http, name, COMMITTED_TICKS)

    place(client, name, **{argument: value})

    field = "stop_price" if argument == "stop_price" else "price"
    assert requests(http)[-1][3][field] == value


@pytest.mark.parametrize(("name", "argument"), price_arguments())
@pytest.mark.parametrize("value", ["0.37", "2.99", "3.00", "3.05"])
def test_the_split_schedule_accepts_cents_below_its_cutoff_and_nickels_at_or_above(
    client: Client, http: HttpMock, name: str, argument: str, value: str
):
    answer_ticked(http, name, SPLIT_TICKS)

    place(client, name, **{argument: value})

    assert requests(http)[-1][0] == "POST"


@pytest.mark.parametrize(("name", "argument"), price_arguments())
@pytest.mark.parametrize("value", ["3.01", "3.99"])
def test_the_split_schedule_refuses_a_price_at_or_above_its_cutoff_off_the_nickel(
    client: Client, http: HttpMock, name: str, argument: str, value: str
):
    answer_ticked(http, name, SPLIT_TICKS)

    with pytest.raises(
        ValueError, match=exactly(off_tick(argument, value, "0.05", "at or above 3.00"))
    ):
        place(client, name, **{argument: value})

    assert requests(http) == lookup_requests(name)


NO_TICK = [
    pytest.param(None, id="min_ticks-null"),
    pytest.param({"above_tick": "0.05", "cutoff_price": "1.55"}, id="below_tick-absent"),
    pytest.param(
        {"above_tick": "0.05", "below_tick": None, "cutoff_price": "1.55"}, id="below_tick-null"
    ),
    pytest.param({"above_tick": "0.05", "below_tick": "0.05"}, id="cutoff-absent-ticks-equal"),
    pytest.param({"above_tick": "0.05", "below_tick": "0.01"}, id="cutoff-absent-ticks-differ"),
]


@pytest.mark.parametrize(("name", "argument"), price_arguments())
@pytest.mark.parametrize("min_ticks", NO_TICK[:3] + NO_TICK[4:])
def test_where_no_tick_applies_a_whole_cent_is_accepted(
    client: Client, http: HttpMock, name: str, argument: str, min_ticks: object
):
    answer_ticked(http, name, min_ticks)

    place(client, name, **{argument: "0.37"})

    assert requests(http)[-1][0] == "POST"


@pytest.mark.parametrize(("name", "argument"), price_arguments())
def test_where_no_tick_applies_a_price_finer_than_a_cent_is_still_refused_before_any_request(
    client: Client, http: HttpMock, name: str, argument: str
):
    answer_ticked(http, name, None)

    with pytest.raises(ValueError, match="whole number of cents"):
        place(client, name, **{argument: "0.375"})

    assert http.calls == []


@pytest.mark.parametrize(("name", "argument"), price_arguments())
def test_equal_ticks_without_a_cutoff_still_apply(
    client: Client, http: HttpMock, name: str, argument: str
):
    answer_ticked(http, name, {"above_tick": "0.05", "below_tick": "0.05"})

    with pytest.raises(
        ValueError, match=exactly(f"{argument} is 0.37, not a multiple of the option's tick 0.05")
    ):
        place(client, name, **{argument: "0.37"})

    assert requests(http) == lookup_requests(name)


STOP_LIMIT_CASES = [
    # (ticks, limit_price, stop_price, the refused argument, the message's band)
    pytest.param(COMMITTED_TICKS, "0.40", "0.37", "stop_price", "below 1.55", id="stop-off"),
    pytest.param(COMMITTED_TICKS, "0.37", "0.40", "limit_price", "below 1.55", id="limit-off"),
    pytest.param(SPLIT_TICKS, "0.37", "3.01", "stop_price", "at or above 3.00", id="split-stop"),
    pytest.param(SPLIT_TICKS, "3.01", "0.37", "limit_price", "at or above 3.00", id="split-limit"),
]


@pytest.mark.parametrize("name", STOP_LIMIT_METHODS)
@pytest.mark.parametrize(
    ("ticks", "limit_price", "stop_price", "argument", "band"), STOP_LIMIT_CASES
)
def test_each_stop_limit_price_is_checked_against_its_own_band(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    name: str,
    ticks: dict[str, str],
    limit_price: str,
    stop_price: str,
    argument: str,
    band: str,
):
    answer_ticked(http, name, ticks)
    value = limit_price if argument == "limit_price" else stop_price

    with pytest.raises(ValueError, match=exactly(off_tick(argument, value, "0.05", band))):
        place(client, name, limit_price=limit_price, stop_price=stop_price)

    assert requests(http) == lookup_requests(name)


# An opening order on an option that isn't active, after the by-id read. The states other
# than "active" are synthetic: every captured option record is "active".


def without_state() -> dict[str, Any]:
    """The captured option record, without its ``state``."""
    return {name: value for name, value in option_record().items() if name != "state"}


def answer_inactive(http: HttpMock, record: dict[str, Any]) -> None:
    """Serve the by-id read of ``record``, the account listing and the POST."""
    answer_id_lookup(http, record)
    answer_listing(http)
    answer_post(http)


@pytest.mark.parametrize("value", ["inactive", "expired"])
@pytest.mark.parametrize("name", ID_METHODS)
def test_an_opening_order_by_id_on_an_inactive_option_is_refused_after_its_read(
    client: Client, http: HttpMock, name: str, value: str
):
    answer_inactive(http, {**option_record(), "state": value})

    with pytest.raises(InactiveOptionError) as raised:
        place(client, name, position_effect="open")

    assert (raised.value.option_id, raised.value.state) == (OPTION_ID, value)
    assert requests(http) == ID_LOOKUP


@pytest.mark.parametrize("name", ID_METHODS)
def test_an_opening_order_by_id_on_a_record_without_state_is_refused_after_its_read(
    client: Client, http: HttpMock, name: str
):
    answer_inactive(http, without_state())

    with pytest.raises(IncompleteResponseError) as raised:
        place(client, name, position_effect="open")

    assert raised.value.field == "state"
    assert requests(http) == ID_LOOKUP


@pytest.mark.parametrize(
    "record",
    [
        pytest.param(lambda: {**option_record(), "state": "inactive"}, id="inactive"),
        pytest.param(lambda: {**option_record(), "state": "expired"}, id="expired"),
        pytest.param(without_state, id="no-state"),
    ],
)
@pytest.mark.parametrize("name", ID_METHODS)
def test_a_closing_order_by_id_on_an_inactive_option_sends_its_post(
    client: Client, http: HttpMock, name: str, record: Callable[[], dict[str, Any]]
):
    # A buy keeps its "debit", which the side rule accepts with a close.
    answer_inactive(http, record())

    order = place(client, name, position_effect="close")

    assert isinstance(order, OptionOrder)
    sent = requests(http)
    assert sent[:-1] == [*ID_LOOKUP, LISTING]
    method, url, _, body = sent[-1]
    assert (method, url) == ("POST", ORDERS_URL)
    assert body["legs"][0]["position_effect"] == "close"
