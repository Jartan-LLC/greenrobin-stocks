"""The historicals arguments: the accepted intervals, spans and bounds, any other value refused.

The option rule is the shared historicals check's: a value that isn't a ``str`` raises
``TypeError``, a ``str`` outside its list ``ValueError``, and ``bounds="trading"`` needs
``span="day"``.
"""

import re
from typing import Any

import pytest

from greenrobin_stocks import Client, RequestRefusedError
from greenrobin_stocks._market_data import INTERVALS, check_historicals_arguments
from greenrobin_stocks._options._positions.history import BOUNDS, HISTORICALS_RULE, SPANS
from tests.conftest import HttpMock
from tests.options.positions.fixtures import (
    CONTRACT,
    DEFAULT_HISTORY_QUERY,
    HISTORY_URL,
    answer_history,
    sent,
)

pytestmark = pytest.mark.unit

ACCEPTED = {
    "interval": ("5minute", "10minute", "hour", "day", "week"),
    "span": ("day", "week", "year", "5year"),
    "bounds": ("extended", "regular", "trading"),
}
REFUSED = ["month", "3month", "minute", "Hour", ""]
NOT_STR: list[tuple[object, str]] = [(None, "NoneType"), (5, "int"), (["hour"], "list")]
DEFAULTS = {"interval": "hour", "span": "week", "bounds": "regular"}
# The method's lead on each argument refusal, before the rule's own message.
METHOD_LEAD = "get_option_historicals(): "


def accepted_text(name: str) -> str:
    return ", ".join(repr(value) for value in ACCEPTED[name])


def historicals(client: Client, **options: Any) -> object:
    return client.get_option_historicals("AAPL", *CONTRACT, **options)


def test_the_lists_are_3_4_16s_in_order():
    assert (
        ACCEPTED["interval"],
        ACCEPTED["span"],
        ACCEPTED["bounds"],
    ) == (INTERVALS, SPANS, BOUNDS)


def test_the_rule_checks_the_lists_and_each_default_is_in_its_list():
    assert (HISTORICALS_RULE.intervals, HISTORICALS_RULE.spans, HISTORICALS_RULE.bounds) == (
        ACCEPTED["interval"],
        ACCEPTED["span"],
        ACCEPTED["bounds"],
    )
    assert all(DEFAULTS[name] in ACCEPTED[name] for name in ACCEPTED)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        (name, value)
        for name, values in ACCEPTED.items()
        for value in values
        if (name, value) != ("bounds", "trading")
    ],
)
def test_each_listed_value_is_sent_with_the_other_defaults(
    name: str, value: str, client: Client, http: HttpMock
):
    answer_history(http)

    historicals(client, **{name: value})

    assert sent(http)[-1] == ("GET", HISTORY_URL, {**DEFAULT_HISTORY_QUERY, name: value})
    assert len(http.calls) == 3


@pytest.mark.parametrize("value", REFUSED, ids=repr)
@pytest.mark.parametrize("name", ACCEPTED)
def test_a_value_outside_the_list_raises_naming_it_before_any_request(
    name: str, value: object, client: Client, http: HttpMock
):
    message = f"{METHOD_LEAD}{name} must be one of {accepted_text(name)}, not {value!r}"

    with pytest.raises(ValueError, match=re.escape(message)) as raised:
        historicals(client, **{name: value})

    assert str(raised.value) == message
    assert http.calls == []


@pytest.mark.parametrize(("value", "type_name"), NOT_STR, ids=repr)
@pytest.mark.parametrize("name", ACCEPTED)
def test_a_value_that_isnt_a_str_raises_type_error_naming_it_before_any_request(
    name: str, value: object, type_name: str, client: Client, http: HttpMock
):
    with pytest.raises(TypeError) as raised:
        historicals(client, **{name: value})

    assert str(raised.value) == f"{METHOD_LEAD}{name} must be a str, not {type_name}"
    assert http.calls == []


@pytest.mark.parametrize("key", ["info", "interval2"])
def test_an_unknown_keyword_raises_type_error_naming_it(key: str, client: Client, http: HttpMock):
    with pytest.raises(TypeError) as raised:
        historicals(client, **{key: "x"})

    assert re.search(
        rf"get_option_historicals\(\) got an unexpected keyword argument {key!r}",
        str(raised.value),
    )
    assert http.calls == []


def test_an_unknown_keyword_is_reported_before_a_bad_value(client: Client, http: HttpMock):
    with pytest.raises(TypeError, match="'info'"):
        historicals(client, interval="Hour", info="x")

    assert http.calls == []


def test_interval_is_reported_before_span(client: Client, http: HttpMock):
    with pytest.raises(ValueError, match=rf"^{re.escape(METHOD_LEAD)}interval must be one of"):
        historicals(client, span="month", interval="Hour")

    assert http.calls == []


def test_bounds_is_reported_after_span(client: Client, http: HttpMock):
    with pytest.raises(ValueError, match=rf"^{re.escape(METHOD_LEAD)}span must be one of"):
        historicals(client, bounds="x", span="month")


def test_extended_bounds_are_sent_with_a_span_beyond_a_day(client: Client, http: HttpMock):
    answer_history(http)

    historicals(client, bounds="extended", span="week")

    assert sent(http)[-1] == (
        "GET",
        HISTORY_URL,
        {"interval": "hour", "span": "week", "bounds": "extended"},
    )


def test_trading_bounds_are_sent_with_a_day(client: Client, http: HttpMock):
    answer_history(http)

    historicals(client, bounds="trading", span="day")

    assert sent(http)[-1] == (
        "GET",
        HISTORY_URL,
        {"interval": "hour", "span": "day", "bounds": "trading"},
    )


def test_trading_bounds_with_the_default_span_are_refused(client: Client, http: HttpMock):
    message = f"{METHOD_LEAD}bounds='trading' needs span='day', not span='week'"

    with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
        historicals(client, bounds="trading")

    assert http.calls == []


def test_a_combination_robinhood_refuses_raises_the_request_paths_error(
    client: Client, http: HttpMock
):
    answer_history(http, status=400, json={"detail": "x"})

    with pytest.raises(RequestRefusedError) as raised:
        historicals(client, bounds="extended", span="week")

    assert raised.value.status == 400


# The check itself, with no client


def test_the_rule_answers_trading_for_a_day_only_and_extended_for_every_span():
    for span in ACCEPTED["span"]:
        check_historicals_arguments("day", span, "extended", HISTORICALS_RULE)
    check_historicals_arguments("day", "day", "trading", HISTORICALS_RULE)
    with pytest.raises(ValueError, match=r"^bounds='trading' needs span='day', not span='5year'$"):
        check_historicals_arguments("day", "5year", "trading", HISTORICALS_RULE)
