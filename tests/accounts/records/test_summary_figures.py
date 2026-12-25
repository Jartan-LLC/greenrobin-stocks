"""The account and dividend summaries, and the helper that builds a model from typed figures.

The account summary runs on both clients through the harness; the dividend summary and the
helper run directly. Each pins the values, ``.raw`` and messages: a figure whose exponent
is positive reads as its plain form, one past the number kind's exponent bound can't be read,
and ``build_from_figures`` gives what writing a figure out and reading it back gives.
"""

import decimal
import re
from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import Client, Dividend, StockHolding, UnreadableFieldError
from greenrobin_stocks._accounts._records import figures, summarize_dividends
from greenrobin_stocks._accounts._records.dividends import DividendSummary
from greenrobin_stocks._accounts._records.figures import written
from greenrobin_stocks._models.base import build
from tests.accounts.records.support import (
    DIVIDENDS,
    FIRST,
    PORTFOLIOS,
    answer_listing,
    answer_pages,
    default_last,
    dividends,
    portfolio,
    two_account_dividends,
)
from tests.conftest import HttpMock
from tests.support import ANSWER_CLAUSE, edited

pytestmark = pytest.mark.unit

PAST_BOUND = "9E+1000"
CLAUSE = re.escape(ANSWER_CLAUSE)


def summarize(client: Client, http: HttpMock, *, equity: str, amounts: tuple[str, str]) -> Any:
    """``build_account_summary`` of ``FIRST``, its equity and its two paid dividends' amounts given."""
    answer_listing(http, default_last())
    http.get(f"{PORTFOLIOS}{FIRST}/", json={**portfolio(FIRST), "equity": equity})
    paid = [
        edited(entry, state="paid", amount=amount)
        for entry, amount in zip(two_account_dividends()[:2], amounts, strict=True)
    ]
    answer_pages(http, DIVIDENDS, paid, account_numbers=FIRST)
    return client.build_account_summary()


def paid_dividends(*amounts: str, rate: str | None = "1E+2") -> list[Dividend]:
    """Paid dividends of one stock, of ``amounts``, the first at ``rate``."""
    entry = dividends()[0]
    entries = [edited(entry, state="paid", amount=amount, rate=rate) for amount in amounts]
    return [build(Dividend, one) for one in entries]


def instrument() -> str:
    return dividends()[0]["instrument"]


# The account summary


def test_an_account_figure_with_a_positive_exponent_reads_as_its_plain_form(
    client: Client, http: HttpMock
):
    summary = summarize(client, http, equity="1E+3", amounts=("0.10", "0.01"))

    assert repr(summary.equity) == "Decimal('1000')"
    assert summary.raw["equity"] == "1000"


def test_an_account_figure_past_the_exponent_bound_is_refused_naming_the_field(
    client: Client, http: HttpMock
):
    message = rf"^AccountSummary\.dividend_total: expected a decimal number; {CLAUSE}$"

    with pytest.raises(UnreadableFieldError, match=message):
        summarize(client, http, equity="1.00", amounts=(PAST_BOUND, PAST_BOUND))


# The dividend summary


def test_dividend_figures_with_a_positive_exponent_read_as_their_plain_form():
    summary = summarize_dividends(instrument(), paid_dividends("12E+3"))

    assert summary is not None
    assert (
        repr(summary.dividend_rate),
        repr(summary.first_dividend_amount),
        repr(summary.amount_paid_to_date),
    ) == ("Decimal('100')", "Decimal('12000')", "Decimal('12000')")
    assert summary.raw == {
        "dividend_rate": "100",
        "first_dividend_amount": "12000",
        "amount_paid_to_date": "12000",
    }


def test_a_dividend_total_past_the_exponent_bound_is_refused_naming_the_field():
    message = rf"^DividendSummary\.amount_paid_to_date: expected a decimal number; {CLAUSE}$"

    with pytest.raises(UnreadableFieldError, match=message):
        summarize_dividends(instrument(), paid_dividends(PAST_BOUND, PAST_BOUND))


def test_an_absent_dividend_rate_keeps_its_key_in_the_raw():
    summary = summarize_dividends(instrument(), paid_dividends("0.25", rate=None))

    assert summary is not None
    assert summary.dividend_rate is None
    assert summary.raw == {
        "dividend_rate": None,
        "first_dividend_amount": "0.25",
        "amount_paid_to_date": "0.25",
    }


# build_from_figures


@pytest.mark.parametrize("precision", [None, 2], ids=["default", "precision-2"])
@pytest.mark.parametrize(
    "figure",
    [
        "1E+2",
        "-0E+2",
        "12E+3",
        "1.50",
        "-0.00",
        "0E-3",
        "1E-7",
        "1E+1000",
        "9.9E+999",
        "123",
        "0",
    ],
)
def test_a_figure_reads_as_its_written_form_read_back(figure: str, precision: int | None):
    value = Decimal(figure)
    expected = Decimal(written(value))

    with decimal.localcontext(prec=precision):
        result = figures.build_from_figures(DividendSummary, {"dividend_rate": value})

    assert repr(result.dividend_rate) == repr(expected)
    assert result.raw == {"dividend_rate": written(value)}


@pytest.mark.parametrize("figure", ["1.50", "100", "1E-7", "0", "-0.00"])
def test_a_figure_whose_exponent_is_not_positive_is_the_object_given(figure: str):
    value = Decimal(figure)

    result = figures.build_from_figures(DividendSummary, {"first_dividend_amount": value})

    assert result.first_dividend_amount is value


def test_text_and_absent_values_pass_through_in_the_order_given():
    symbol = "ABCD"
    values: dict[str, str | Decimal | None] = {
        "quantity": Decimal(2),
        "symbol": symbol,
        "name": None,
    }

    result = figures.build_from_figures(StockHolding, values)

    assert result.symbol is symbol
    assert result.name is None
    assert list(result.raw.items()) == [("quantity", "2"), ("symbol", "ABCD"), ("name", None)]


@pytest.mark.parametrize("figure", ["NaN", "Infinity", "-Infinity"])
def test_a_figure_that_is_not_finite_is_refused_naming_the_field(figure: str):
    message = rf"^DividendSummary\.dividend_rate: expected a decimal number; {CLAUSE}$"

    with pytest.raises(UnreadableFieldError, match=message):
        figures.build_from_figures(DividendSummary, {"dividend_rate": Decimal(figure)})
