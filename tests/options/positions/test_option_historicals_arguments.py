"""``get_option_historicals``' explicit arguments and the option rule the shared check applies.

The three arguments are keyword-only with defaults, on both clients. The option rule is
Robinhood's as read live: ``bounds="trading"`` needs ``span="day"``, while ``"extended"`` is
answered for every span. A refused combination raises before the option is looked up.
"""

import ast
import inspect
from inspect import Parameter
from pathlib import Path
from typing import Any, get_type_hints

import pytest

import greenrobin_stocks
from greenrobin_stocks import AsyncClient, Client
from greenrobin_stocks._market_data import Interval, check_historicals_arguments
from greenrobin_stocks._options import _positions
from greenrobin_stocks._options._positions import history
from tests.conftest import HttpMock
from tests.options.positions.fixtures import CONTRACT, HISTORY_URL, answer_history, sent

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("cls", [Client, AsyncClient])
def test_the_three_arguments_are_keyword_only_with_their_defaults_and_aliases(cls: type[Any]):
    method = cls.get_option_historicals
    parameters = inspect.signature(method).parameters
    hints = get_type_hints(method)

    assert [
        (name, parameter.kind, parameter.default)
        for name, parameter in parameters.items()
        if name in ("interval", "span", "bounds")
    ] == [
        ("interval", Parameter.KEYWORD_ONLY, "hour"),
        ("span", Parameter.KEYWORD_ONLY, "week"),
        ("bounds", Parameter.KEYWORD_ONLY, "regular"),
    ]
    assert not any(p.kind is Parameter.VAR_KEYWORD for p in parameters.values())
    assert (hints["interval"], hints["span"], hints["bounds"]) == (
        Interval,
        history.Span,
        history.Bounds,
    )


def test_an_unknown_keyword_raises_type_error_and_sends_nothing(client: Client, http: HttpMock):
    method: Any = client.get_option_historicals

    with pytest.raises(TypeError, match="info"):
        method("AAPL", *CONTRACT, info="x")

    assert http.calls == []


@pytest.mark.parametrize("span", ["week", "year", "5year"])
def test_trading_bounds_beyond_a_day_are_refused_before_the_lookup(
    client: Client, http: HttpMock, span: str
):
    with pytest.raises(ValueError) as raised:  # noqa: PT011 -- the message is compared whole
        client.get_option_historicals("AAPL", *CONTRACT, span=span, bounds="trading")  # pyright: ignore[reportArgumentType]

    assert str(raised.value) == (
        f"get_option_historicals(): bounds='trading' needs span='day', not span={span!r}"
    )
    assert http.calls == []


@pytest.mark.parametrize(
    ("span", "bounds"),
    [("week", "extended"), ("year", "extended"), ("5year", "extended"), ("day", "trading")],
)
def test_extended_with_any_span_and_trading_with_a_day_are_sent(
    client: Client, http: HttpMock, span: str, bounds: str
):
    answer_history(http)

    client.get_option_historicals("AAPL", *CONTRACT, span=span, bounds=bounds)  # pyright: ignore[reportArgumentType]

    assert sent(http)[-1] == (
        "GET",
        HISTORY_URL,
        {"interval": "hour", "span": span, "bounds": bounds},
    )


def test_the_option_history_holds_no_checker_of_its_own():
    tree = ast.parse(Path(history.__file__).read_text(encoding="utf-8"))
    defined = {
        node.name
        for node in tree.body
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef)
    }

    assert defined == {"history_bars", "option_history"}
    assert history.check_historicals_arguments is check_historicals_arguments
    assert history.HISTORICALS_RULE.day_only_bounds == ("trading",)


def test_the_keyword_class_is_no_longer_exported():
    assert "OptionHistoricalsKeywords" not in greenrobin_stocks.__all__
    assert "OptionHistoricalsKeywords" not in _positions.__all__
    assert not hasattr(_positions, "OptionHistoricalsKeywords")
