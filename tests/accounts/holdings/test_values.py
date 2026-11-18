"""Each holding's computed values, exact, unrounded and independent of the caller's context.

The public cases run on both clients through the harness. The hostile-context cases set the
caller's decimal precision to 2 and prove, with a control routine run through each client's
``_run``, that the hostile context reached the routine on both drivers.
"""

import decimal
from collections.abc import Iterator, Mapping
from decimal import Decimal

import pytest

from greenrobin_stocks import Client, Holding
from greenrobin_stocks._accounts._holdings import figures
from greenrobin_stocks._core import Routine
from tests.accounts.holdings.support import (
    ABSENT,
    A,
    account,
    answer_fundamentals,
    answer_instruments,
    answer_listing,
    answer_portfolio,
    answer_positions,
    answer_quotes,
    by_state,
    edited,
    fundamentals_for,
    portfolio,
    position,
    quote_for,
)
from tests.conftest import HttpMock

pytestmark = pytest.mark.unit

RECORD = by_state("active")[0]
# The formula case's figures, field by field.
POSITION = {"quantity": "2", "average_buy_price": "4.00", "intraday_average_buy_price": "5.00"}
PORTFOLIO = {"equity": "1200.00", "extended_hours_equity": "1000.00"}
ACCOUNT = {"cash": "150.00", "uncleared_deposits": "50.00"}
# The uneven case's: 3 shares at 1.00, total equity less cash 7.00.
UNEVEN_POSITION = {
    "quantity": "3",
    "average_buy_price": "1.00",
    "intraday_average_buy_price": "1.00",
}
UNEVEN_PORTFOLIO = {"equity": "7.00", "extended_hours_equity": None}
NO_CASH = {"cash": "0", "uncleared_deposits": "0"}
MARKET_VALUES = ("price", "equity", "equity_change", "percent_change", "intraday_percent_change")


def one_holding(  # noqa: PLR0913 -- the client and mock, then the case's figures by record
    client: Client,
    http: HttpMock,
    *,
    position_fields: Mapping[str, object],
    portfolio_fields: Mapping[str, object],
    account_fields: Mapping[str, object],
    price: str = "5.00",
) -> Holding:
    """``build_holdings`` of ``A`` holding one position over ``RECORD``, priced at ``price``."""
    answer_listing(http, [edited(account(A), **account_fields)])
    answer_positions(http, A, [position(RECORD, A, **position_fields)])
    answer_portfolio(http, A, portfolio(A, **portfolio_fields))
    answer_instruments(http, [RECORD])
    quote = edited(
        quote_for(RECORD),
        last_trade_price=price,
        last_extended_hours_trade_price=None,
        last_non_reg_trade_price=None,
    )
    answer_quotes(http, [RECORD], [quote])
    answer_fundamentals(http, [RECORD], [edited(fundamentals_for(RECORD), pe_ratio=ABSENT)])
    [result] = client.build_holdings().values()
    return result


def quotient(numerator: int, denominator: int) -> Decimal:
    """The quotient at the full precision of ``Decimal`` division."""
    with decimal.localcontext(figures.QUOTIENT):
        return Decimal(numerator) / Decimal(denominator)


def standard(client: Client, http: HttpMock) -> Holding:
    return one_holding(
        client, http, position_fields=POSITION, portfolio_fields=PORTFOLIO, account_fields=ACCOUNT
    )


def uneven(client: Client, http: HttpMock) -> Holding:
    return one_holding(
        client,
        http,
        position_fields=UNEVEN_POSITION,
        portfolio_fields=UNEVEN_PORTFOLIO,
        account_fields=NO_CASH,
        price="1.00",
    )


def assert_standard_figures(result: Holding) -> None:
    assert result.price == Decimal("5.00")
    assert result.equity == Decimal("10.00")
    assert result.equity_change == Decimal("2.00")
    assert result.percent_change == Decimal(25)
    assert result.intraday_percent_change == Decimal(0)
    assert result.percentage == Decimal(1)
    for name in (*MARKET_VALUES, "percentage"):
        assert isinstance(getattr(result, name), Decimal), name


# 3.4.16's formulas on Decimals


def test_the_figures_follow_3_4_16s_formulas(client: Client, http: HttpMock):
    assert_standard_figures(standard(client, http))


# A quotient that doesn't divide evenly isn't rounded to two places


def test_an_uneven_percentage_keeps_the_full_precision_of_division(client: Client, http: HttpMock):
    result = uneven(client, http)

    assert result.percentage == quotient(300, 7)
    assert str(result.percentage) == "42.85714285714285714285714286"


# A zero cost gives a zero change, as in 3.4.16


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("average_buy_price", "percent_change"),
        ("intraday_average_buy_price", "intraday_percent_change"),
    ],
)
def test_a_zero_cost_gives_a_zero_change(client: Client, http: HttpMock, field: str, value: str):
    result = one_holding(
        client,
        http,
        position_fields={**POSITION, field: "0"},
        portfolio_fields=PORTFOLIO,
        account_fields=ACCOUNT,
    )

    change = getattr(result, value)
    assert isinstance(change, Decimal)
    assert change == 0


# Without extended-hours equity, the equity alone is the total


def test_an_absent_extended_hours_equity_leaves_the_equity_as_the_total(
    client: Client, http: HttpMock
):
    result = one_holding(
        client,
        http,
        position_fields=POSITION,
        portfolio_fields={"equity": "1000.00", "extended_hours_equity": ABSENT},
        account_fields=NO_CASH,
    )

    assert result.percentage == Decimal(1)


# A percentage its inputs can't give is absent, nothing else


@pytest.mark.parametrize(
    ("portfolio_fields", "account_fields"),
    [
        pytest.param({"equity": "200.00", "extended_hours_equity": None}, ACCOUNT, id="zero"),
        pytest.param({"equity": None, "extended_hours_equity": "1000.00"}, ACCOUNT, id="no-equity"),
        pytest.param(PORTFOLIO, {"cash": None, "uncleared_deposits": "50.00"}, id="no-cash"),
    ],
)
def test_an_uncomputable_percentage_is_absent_and_the_rest_kept(
    client: Client,
    http: HttpMock,
    portfolio_fields: Mapping[str, object],
    account_fields: Mapping[str, object],
):
    result = one_holding(
        client,
        http,
        position_fields=POSITION,
        portfolio_fields=portfolio_fields,
        account_fields=account_fields,
    )

    assert result.percentage is None
    assert result.equity == Decimal("10.00")
    assert result.percent_change == Decimal(25)


# A hostile caller context changes no figure


@pytest.fixture
def hostile_precision() -> Iterator[None]:
    """Set the caller's own decimal context to a precision of 2, as a caller's program would.

    The context object is changed in place, not replaced, so the ``AsyncClient`` run's event
    loop, which copied the contextvars when the harness built it, sees the same object.
    """
    context = decimal.getcontext()
    saved = context.prec
    context.prec = 2
    yield
    context.prec = saved


def precision() -> Routine[int]:
    """A control routine: the decimal precision the driver runs routines under."""
    yield from ()
    return decimal.getcontext().prec


@pytest.mark.usefixtures("hostile_precision")
def test_the_figures_are_the_same_under_the_callers_precision_of_2(client: Client, http: HttpMock):
    assert client._run(precision()) == 2
    assert_standard_figures(standard(client, http))


@pytest.mark.usefixtures("hostile_precision")
def test_an_uneven_percentage_is_the_same_under_the_callers_precision_of_2(
    client: Client, http: HttpMock
):
    assert client._run(precision()) == 2
    assert str(uneven(client, http).percentage) == "42.85714285714285714285714286"


def test_the_pure_figures_are_exact_under_a_precision_of_2():
    long = Decimal("123456789012345678901234567890.000000001")

    with decimal.localcontext(prec=2):
        product = figures.equity(Decimal(3), long)
        change = figures.equity_change(Decimal(2), long, Decimal("0.5"))
        total = figures.account_cash(long, Decimal("0.0000001"))
        share = figures.percentage(Decimal(3), Decimal("1.00"), Decimal("7.00"), Decimal(0))
        rise = figures.percent_change(Decimal("5.00"), Decimal("3.00"))

    assert str(product) == "370370367037037036703703703670.000000003"
    assert str(change) == "246913578024691357802469135779.000000002"
    assert str(total) == "123456789012345678901234567890.000000101"
    assert str(share) == "42.85714285714285714285714286"
    assert rise == quotient(200, 3)


def test_the_formulas_give_none_for_an_absent_input_and_never_raise():
    one = Decimal(1)

    assert figures.equity(None, one) is None
    assert figures.equity_change(one, one, None) is None
    assert figures.percent_change(None, one) is None
    assert figures.total_equity(None, one) is None
    assert figures.account_cash(one, None) is None
    assert figures.percentage(one, one, None, one) is None
    assert figures.percentage(one, one, one, one) is None


# ``.raw`` is the composed mapping


def test_the_raw_mapping_holds_the_present_values_as_written_strings(
    client: Client, http: HttpMock
):
    result = standard(client, http)

    assert dict(result.raw) == {
        "symbol": RECORD["symbol"],
        "account_number": A,
        "instrument_state": "active",
        "name": RECORD.get("simple_name") or RECORD["name"],
        "type": RECORD["type"],
        "id": RECORD["id"],
        "quantity": "2",
        "average_buy_price": "4.00",
        "price": "5.00",
        "equity": "10.00",
        "equity_change": "2.00",
        "percent_change": "25",
        "intraday_percent_change": "0",
        "percentage": "1",
    }
    assert result.pe_ratio is None
    assert result.dividend_rate is None


def test_a_large_figure_is_written_without_an_exponent():
    assert figures.written(Decimal("1E+3")) == "1000"
    assert figures.written(Decimal("1E-7")) == "0.0000001"
