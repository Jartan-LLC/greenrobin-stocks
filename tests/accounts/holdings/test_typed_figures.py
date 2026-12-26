"""Holdings figures at the edges of the written form, on both clients through the harness.

A figure whose exponent is positive reads as its plain form, in the model and in ``.raw``, and
one past the number kind's exponent bound can't be read, naming the field.
"""

import re

import pytest

from greenrobin_stocks import Client, UnreadableFieldError
from tests.accounts.holdings.support import ACCOUNT, PORTFOLIO, POSITION, one_holding
from tests.conftest import HttpMock
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit


def test_a_positive_exponent_reads_as_its_plain_form(client: Client, http: HttpMock):
    result = one_holding(
        client,
        http,
        position_fields={**POSITION, "quantity": "1E+2"},
        portfolio_fields=PORTFOLIO,
        account_fields=ACCOUNT,
        price="5",
    )

    assert repr(result.quantity) == "Decimal('100')"
    assert repr(result.equity) == "Decimal('500')"
    assert repr(result.equity_change) == "Decimal('100')"
    assert (result.raw["quantity"], result.raw["equity"], result.raw["equity_change"]) == (
        "100",
        "500",
        "100",
    )


def test_a_figure_past_the_exponent_bound_is_refused_naming_the_field(
    client: Client, http: HttpMock
):
    with pytest.raises(
        UnreadableFieldError,
        match=rf"^StockHolding\.equity: expected a decimal number; {re.escape(ANSWER_CLAUSE)}$",
    ):
        one_holding(
            client,
            http,
            position_fields={**POSITION, "quantity": "1E+600"},
            portfolio_fields=PORTFOLIO,
            account_fields=ACCOUNT,
            price="1E+600",
        )
