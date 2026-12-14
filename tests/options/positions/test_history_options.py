"""The historicals keywords: the accepted intervals, spans and bounds, any other value refused."""

import re
from typing import Any

import pytest

from greenrobin_stocks import Client, RequestRefusedError
from greenrobin_stocks._market_data import INTERVALS
from greenrobin_stocks._options._positions.history import (
    _ACCEPTED,
    _DEFAULTS,
    BOUNDS,
    SPANS,
    OptionHistoricalsKeywords,
    check_history_options,
)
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
REFUSED: list[object] = ["month", "3month", "minute", "Hour", "", None, 5, ["hour"]]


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


def test_the_typed_keywords_are_the_ones_checked_and_defaulted_in_order():
    keys = list(OptionHistoricalsKeywords.__annotations__)
    assert keys == list(_ACCEPTED) == list(_DEFAULTS) == ["interval", "span", "bounds"]
    assert all(_DEFAULTS[key] in _ACCEPTED[key] for key in keys)


@pytest.mark.parametrize(
    ("name", "value"),
    [(name, value) for name, values in ACCEPTED.items() for value in values],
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
    message = f"{name} must be one of {accepted_text(name)}, not {value!r}"

    with pytest.raises(ValueError, match=re.escape(message)) as raised:
        historicals(client, **{name: value})

    assert str(raised.value) == message
    assert http.calls == []


@pytest.mark.parametrize("key", ["info", "interval2"])
def test_an_unknown_keyword_raises_type_error_naming_it(key: str, client: Client, http: HttpMock):
    with pytest.raises(TypeError) as raised:
        historicals(client, **{key: "x"})

    assert str(raised.value) == (
        f"get_option_historicals() got an unexpected keyword argument {key!r}"
    )
    assert http.calls == []


def test_an_unknown_keyword_is_reported_before_a_bad_value(client: Client, http: HttpMock):
    with pytest.raises(TypeError, match="'info'"):
        historicals(client, interval="Hour", info="x")

    assert http.calls == []


def test_interval_is_reported_before_span(client: Client, http: HttpMock):
    with pytest.raises(ValueError, match=r"^interval must be one of"):
        historicals(client, span="month", interval="Hour")

    assert http.calls == []


def test_bounds_is_reported_after_span(client: Client, http: HttpMock):
    with pytest.raises(ValueError, match=r"^span must be one of"):
        historicals(client, bounds="x", span="month")


def test_no_span_and_bounds_combination_is_refused(client: Client, http: HttpMock):
    answer_history(http)

    historicals(client, bounds="extended", span="week")

    assert sent(http)[-1] == (
        "GET",
        HISTORY_URL,
        {"interval": "hour", "span": "week", "bounds": "extended"},
    )


def test_a_combination_robinhood_refuses_raises_the_request_paths_error(
    client: Client, http: HttpMock
):
    answer_history(http, status=400, json={"detail": "x"})

    with pytest.raises(RequestRefusedError) as raised:
        historicals(client, bounds="extended", span="week")

    assert raised.value.status == 400


# The check itself, with no client


class Text(str):
    """A ``str`` subclass, accepted and returned as given."""

    __slots__ = ()


def test_the_check_applies_the_defaults_to_omitted_keys_only():
    assert check_history_options({}) == ("hour", "week", "regular")
    assert check_history_options({"span": "year"}) == ("hour", "year", "regular")
    with pytest.raises(ValueError, match=r"^interval must be one of"):
        check_history_options({"interval": None})


def test_the_check_returns_the_values_as_given():
    interval = Text("day")

    checked = check_history_options({"interval": interval, "span": "5year", "bounds": "trading"})

    assert checked == ("day", "5year", "trading")
    assert checked[0] is interval
