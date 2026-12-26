"""The profitability finder's keywords, checks and range.

Every case runs on ``Client`` and ``AsyncClient`` through the harness. The bounds and the
chosen chance of profit compare as ``Decimal``s, both bounds included.
"""

import datetime
import re
from decimal import Decimal
from typing import Any, get_args

import pytest

from greenrobin_stocks import Client, OptionQuote, ProfitabilityKeywords, UnreadableFieldError
from greenrobin_stocks._options._quotes.profitability import (
    _CHANCES,
    _HIGHEST_CHANCE,
    _KEYWORDS,
    _LOWEST_CHANCE,
    TypeProfit,
)
from tests.conftest import HttpMock
from tests.docstring_raises import entries
from tests.options.quotes.fixtures import (
    OPTION_ID,
    answer_instrument,
    answer_market_data,
    answer_search,
    batch,
    entry,
    instrument_request,
    load,
    market_data_requests,
    option,
    page,
    search_request,
    sent,
)
from tests.options.quotes.profitability_support import (
    DATE,
    FIXTURE,
    answer_committed,
    committed_entry,
    ids_of,
)

pytestmark = pytest.mark.unit


def profitable(client: Client, **options: Any) -> list[Any]:
    return client.find_options_by_specific_profitability("AAPL", **options)


def test_the_typed_keywords_and_chances_are_the_ones_checked_in_order():
    assert list(ProfitabilityKeywords.__annotations__) == list(_KEYWORDS)
    assert get_args(TypeProfit) == tuple(_CHANCES)


@pytest.mark.parametrize(
    ("floor", "ceiling", "kept"),
    [
        ("0.555555", "0.6", True),
        ("0.5", "0.555555", True),
        ("0.5555551", "0.6", False),
        ("0.5", "0.5555549", False),
    ],
    ids=["floor-equal", "ceiling-equal", "above-floor", "below-ceiling"],
)
def test_both_bounds_are_included_and_compared_exactly(
    client: Client, http: HttpMock, floor: str, ceiling: str, kept: bool
):
    answer_committed(http, committed_entry(chance_of_profit_short="0.555555"))

    results = profitable(
        client, expiration_date="2026-01-02", profit_floor=floor, profit_ceiling=ceiling
    )

    assert ids_of(results) == ([OPTION_ID] if kept else [])
    assert len(results) == (1 if kept else 0)
    assert sent(http)[:2] == [instrument_request(), search_request(**DATE)]
    assert len(market_data_requests(http)) == 1


def test_a_date_expiration_is_searched_as_its_text_and_matched(client: Client, http: HttpMock):
    answer_committed(http, committed_entry(chance_of_profit_short="0.5"))

    results = profitable(client, expiration_date=datetime.date(2026, 1, 2))

    assert ids_of(results) == [OPTION_ID]
    assert sent(http)[:2] == [instrument_request(), search_request(**DATE)]


@pytest.mark.parametrize(
    ("type_profit", "kept"),
    [("chance_of_profit_long", True), ("chance_of_profit_short", False)],
)
def test_type_profit_chooses_the_chance_compared(
    client: Client, http: HttpMock, type_profit: str, kept: bool
):
    answer_committed(
        http, committed_entry(chance_of_profit_short="0.9", chance_of_profit_long="0.3")
    )

    results = profitable(
        client,
        expiration_date="2026-01-02",
        type_profit=type_profit,
        profit_floor="0.2",
        profit_ceiling="0.4",
    )

    assert ids_of(results) == ([OPTION_ID] if kept else [])


@pytest.mark.parametrize(
    ("type_profit", "shown"),
    [("chance", "'chance'"), ("CHANCE_OF_PROFIT_LONG", "'CHANCE_OF_PROFIT_LONG'")],
)
def test_another_type_profit_is_refused_before_any_request(
    client: Client, http: HttpMock, type_profit: object, shown: str
):
    with pytest.raises(ValueError) as raised:  # noqa: PT011 -- the message is compared whole
        profitable(client, type_profit=type_profit)

    assert str(raised.value) == (
        "find_options_by_specific_profitability(): type_profit must be "
        f"'chance_of_profit_short' or 'chance_of_profit_long', not {shown}"
    )
    assert http.calls == []


@pytest.mark.parametrize("name", ["profit_floor", "profit_ceiling"])
@pytest.mark.parametrize(
    ("value", "error"),
    [(0.5, TypeError), (True, TypeError), (None, TypeError), ("abc", ValueError)],
    ids=["float", "bool", "none", "abc"],
)
def test_a_refused_bound_raises_naming_it_before_any_request(
    client: Client, http: HttpMock, name: str, value: object, error: type[Exception]
):
    with pytest.raises(error, match=name):
        profitable(client, **{name: value})

    assert http.calls == []


@pytest.mark.parametrize(("floor", "ceiling"), [("0.6", "0.5")], ids=["both"])
def test_a_floor_above_the_ceiling_is_refused_before_any_request(
    client: Client, http: HttpMock, floor: str, ceiling: str
):
    with pytest.raises(
        ValueError,
        match=r"^find_options_by_specific_profitability\(\): "
        r"profit_floor 0\.6 must not be above profit_ceiling 0\.5$",
    ):
        profitable(client, profit_floor=floor, profit_ceiling=ceiling)

    assert http.calls == []


@pytest.mark.parametrize("name", ["profit_floor", "profit_ceiling"])
@pytest.mark.parametrize("value", ["-0.1", "1.5", 50, -3])
def test_a_bound_outside_zero_to_one_is_refused_naming_it_before_any_request(
    client: Client, http: HttpMock, name: str, value: object
):
    with pytest.raises(
        ValueError,
        match=rf"^find_options_by_specific_profitability\(\): {name} must be from "
        rf"{_LOWEST_CHANCE} to {_HIGHEST_CHANCE}, not ",
    ) as raised:
        profitable(client, **{name: value})

    assert str(raised.value).endswith(f"not {value}")
    assert http.calls == []


def test_a_float_bound_gets_the_numeric_input_hint(client: Client, http: HttpMock):
    with pytest.raises(TypeError, match=r"Decimal|str") as raised:
        profitable(client, profit_floor=0.5)

    assert "profit_floor" in str(raised.value)


@pytest.mark.parametrize(
    ("floor", "ceiling"),
    [(Decimal("0.555555"), Decimal("0.555555")), ("0.555555", "0.555555"), (0, 1)],
    ids=["decimal", "string", "int"],
)
def test_decimal_string_and_int_bounds_compare_exactly(
    client: Client, http: HttpMock, floor: object, ceiling: object
):
    answer_committed(http, committed_entry(chance_of_profit_short="0.555555"))

    results = profitable(
        client, expiration_date="2026-01-02", profit_floor=floor, profit_ceiling=ceiling
    )

    assert ids_of(results) == [OPTION_ID]


def test_the_committed_fixtures_whose_chances_are_null_give_nothing(client: Client, http: HttpMock):
    answer_committed(http, load(FIXTURE, 5)["results"][0])

    assert profitable(client, expiration_date="2026-01-02") == []
    assert len(market_data_requests(http)) == 1


@pytest.mark.parametrize("absent", ["removed", ""], ids=["removed", "empty"])
def test_an_absent_chance_leaves_the_option_out(client: Client, http: HttpMock, absent: str):
    market = committed_entry(chance_of_profit_short="0.5")
    if absent == "removed":
        del market["chance_of_profit_short"]
    else:
        market["chance_of_profit_short"] = ""
    answer_committed(http, market)

    assert profitable(client, expiration_date="2026-01-02") == []


def test_an_option_with_no_market_data_is_left_out(client: Client, http: HttpMock):
    first, unquoted, last = option(0), option(1), option(2)
    answer_instrument(http)
    answer_search(http, page(first, unquoted, last), **DATE)
    answer_market_data(
        http,
        [first["id"], unquoted["id"], last["id"]],
        json=batch(
            entry(first["id"], chance_of_profit_short="0.4"),
            None,
            entry(last["id"], chance_of_profit_short="0.5"),
        ),
    )

    results = profitable(client, expiration_date="2026-01-02")

    assert ids_of(results) == [first["id"], last["id"]]


def test_an_unreadable_chance_raises_naming_it(client: Client, http: HttpMock):
    answer_committed(http, committed_entry(chance_of_profit_short="x"))

    with pytest.raises(UnreadableFieldError, match="chance_of_profit_short"):
        profitable(client, expiration_date="2026-01-02")


def test_without_date_or_strike_every_option_is_searched_and_ranged(client: Client, http: HttpMock):
    first = option(0)
    later = option(1, expiration_date="2026-01-09")
    out_of_range = option(2)
    answer_instrument(http)
    answer_search(http, page(first, later, out_of_range))
    answer_market_data(
        http,
        [first["id"], later["id"], out_of_range["id"]],
        json=batch(
            entry(first["id"], chance_of_profit_short="0.4"),
            entry(later["id"], chance_of_profit_short="0.5"),
            entry(out_of_range["id"], chance_of_profit_short="0.7"),
        ),
    )

    results = profitable(client, profit_floor="0.4", profit_ceiling="0.5")

    assert ids_of(results) == [first["id"], later["id"]]
    assert sent(http)[1] == search_request()


def test_strike_and_type_are_searched_when_given(client: Client, http: HttpMock):
    answer_instrument(http)
    answer_search(http, page(), strike_price="122.50", type="put")

    assert profitable(client, strike_price=Decimal("122.50"), option_type="PUT") == []
    assert sent(http)[1] == search_request(strike_price="122.50", type="put")


# The stated scale

# A range a docstring states, such as "a fraction from 0 to 1".
STATED_RANGE = re.compile(r"\bfrom (-?\d+(?:\.\d+)?) to (-?\d+(?:\.\d+)?)\b")


@pytest.mark.parametrize(
    ("owner", "section", "name", "least"),
    [
        (ProfitabilityKeywords, "Attributes", "profit_floor", 1),
        (ProfitabilityKeywords, "Attributes", "profit_ceiling", 1),
        (Client.find_options_by_specific_profitability, "Args", "**options", 2),
        (Client.find_options_by_specific_profitability, "Raises", "ValueError", 1),
        (OptionQuote, "Attributes", "chance_of_profit_long", 1),
        (OptionQuote, "Attributes", "chance_of_profit_short", 1),
    ],
    ids=lambda value: value if isinstance(value, str) else None,
)
def test_the_bounds_and_chances_are_documented_in_the_range_checked(
    owner: Any, section: str, name: str, least: int
):
    stated = STATED_RANGE.findall(entries(owner, section)[name])

    assert len(stated) >= least
    assert all(
        (Decimal(low), Decimal(high)) == (_LOWEST_CHANCE, _HIGHEST_CHANCE) for low, high in stated
    )


# Defaults


def test_without_profit_keywords_the_short_chance_is_kept_in_zero_to_one(
    client: Client, http: HttpMock
):
    records = [option(n) for n in range(4)]
    chances = ["0", "1", "1.0001", "-0.0001"]
    answer_instrument(http)
    answer_search(http, page(*records))
    answer_market_data(
        http,
        [r["id"] for r in records],
        json=batch(
            *(
                entry(r["id"], chance_of_profit_short=c, chance_of_profit_long="0.5")
                for r, c in zip(records, chances, strict=True)
            )
        ),
    )

    assert ids_of(profitable(client)) == [records[0]["id"], records[1]["id"]]


# Unknown keywords


@pytest.mark.parametrize("keyword", ["info", "bogus", "profit"])
def test_an_unknown_keyword_is_refused_naming_it_before_any_request(
    client: Client, http: HttpMock, keyword: str
):
    with pytest.raises(TypeError, match=f"unexpected keyword argument '{keyword}'"):
        profitable(client, **{keyword: "x"})

    assert http.calls == []


def test_of_two_unknown_keywords_the_first_given_is_named(client: Client, http: HttpMock):
    with pytest.raises(TypeError, match="'zeta'"):
        profitable(client, zeta=1, alpha=2)


# Order of checks


def test_an_unknown_keyword_is_reported_before_a_float_strike(client: Client, http: HttpMock):
    with pytest.raises(TypeError, match="'info'"):
        profitable(client, strike_price=122.5, info="ask_price")


def test_a_float_strike_is_reported_before_a_bad_type_profit(client: Client, http: HttpMock):
    with pytest.raises(TypeError, match="strike_price"):
        profitable(client, strike_price=122.5, type_profit="chance")
