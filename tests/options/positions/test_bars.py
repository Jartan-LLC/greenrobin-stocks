"""ST-002's historical bars on both clients: models carrying the symbol asked (AC-002-1b to AC-002-1d)."""

import datetime
from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    IncompleteResponseError,
    OptionHistoricalBar,
    UnreadableFieldError,
)
from tests.conftest import HttpMock
from tests.options.positions.fixtures import CONTRACT, answer_history, history

pytestmark = pytest.mark.unit

PRICES = ("open_price", "close_price", "high_price", "low_price")


def with_points(*points: Any) -> dict[str, Any]:
    answer = history()
    answer["data_points"] = list(points)
    return answer


def point(n: int) -> dict[str, Any]:
    data = history()["data_points"][0]
    data["begins_at"] = f"2026-01-02T0{n}:00:00Z"
    return data


# AC-002-1b


def test_the_bar_reads_every_field_and_carries_the_symbol_asked(client: Client, http: HttpMock):
    answer_history(http)

    bars = client.get_option_historicals("aapl", *CONTRACT)

    assert len(bars) == 1
    bar = bars[0]
    assert isinstance(bar, OptionHistoricalBar)
    assert bar.begins_at == datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=datetime.UTC)
    for name in PRICES:
        assert getattr(bar, name) == Decimal("1.555555"), name
    assert bar.volume == 1
    assert type(bar.volume) is int
    assert bar.session == "xxx"
    assert bar.interpolated is False
    # The symbol comes from the call, while .raw stays the data point as received.
    assert bar.symbol == "AAPL"
    assert bar.raw == history()["data_points"][0]
    assert "symbol" not in bar.raw


def test_the_answers_own_fields_are_on_no_bar(client: Client, http: HttpMock):
    answer = history()
    answer["symbol"] = "XXXX"
    answer_history(http, answer)

    bar = client.get_option_historicals("AAPL", *CONTRACT)[0]

    assert bar.symbol == "AAPL"
    for name in ("occ_symbol", "previous_close_price"):
        assert not hasattr(bar, name)


def test_an_undeclared_point_key_is_reachable_through_raw_only(client: Client, http: HttpMock):
    data = point(3)
    data["synthetic_extra"] = "x"
    answer_history(http, with_points(data))

    bar = client.get_option_historicals("AAPL", *CONTRACT)[0]

    assert bar.raw["synthetic_extra"] == "x"
    assert not hasattr(bar, "synthetic_extra")


# AC-002-1c


def test_several_points_give_one_bar_each_in_order(client: Client, http: HttpMock):
    points = [point(1), point(2), point(3)]
    answer_history(http, with_points(*points))

    bars = client.get_option_historicals("AAPL", *CONTRACT)

    assert [bar.raw for bar in bars] == points
    assert [bar.symbol for bar in bars] == ["AAPL"] * 3


def test_no_data_point_gives_an_empty_list(client: Client, http: HttpMock):
    answer_history(http, with_points())

    assert client.get_option_historicals("AAPL", *CONTRACT) == []


# AC-002-1d


def without_points() -> dict[str, Any]:
    answer = history()
    del answer["data_points"]
    return answer


@pytest.mark.parametrize(
    "answer",
    [without_points(), {**history(), "data_points": None}, {**history(), "data_points": ""}],
    ids=["absent", "null", "empty string"],
)
def test_a_missing_data_points_list_raises_naming_it(
    answer: dict[str, Any], client: Client, http: HttpMock
):
    answer_history(http, answer)

    with pytest.raises(IncompleteResponseError) as raised:
        client.get_option_historicals("aapl", *CONTRACT)

    assert (raised.value.field, raised.value.subject) == ("data_points", "AAPL")


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        ({**history(), "data_points": "abc"}, r"OptionHistoricalSeries\.data_points"),
        ({**history(), "data_points": [None]}, r"OptionHistoricalSeries\.data_points"),
        ([None], r"OptionHistoricalSeries"),
    ],
    ids=["a string", "a null point", "a list body"],
)
def test_an_unreadable_answer_raises(answer: Any, message: str, client: Client, http: HttpMock):
    answer_history(http, answer)

    with pytest.raises(UnreadableFieldError, match=message):
        client.get_option_historicals("AAPL", *CONTRACT)
