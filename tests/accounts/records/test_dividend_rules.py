"""The dividend rules holdings calls, and exact figures in any context.

The pure routines run directly on built models; ``read_dividends_of`` runs through the
harness's ``run_routine``, so both drivers run it. The public cases set the caller's decimal
precision to 2 and prove, with a control routine run through the harness's ``run_routine``,
that the hostile context reached the routine on both drivers.
"""

import decimal
import re
from collections.abc import Callable, Iterator
from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import Client, Dividend, UnexpectedResponseError, UnreadableFieldError
from greenrobin_stocks._accounts import _records
from greenrobin_stocks._accounts._records import summarize_dividends, total_dividends
from greenrobin_stocks._accounts._records.dividends import _entry_account_number
from greenrobin_stocks._accounts._records.figures import exact_sum, written
from greenrobin_stocks._accounts._selection import (
    AccountsAsked,
    account_url_number,
    not_an_account_url,
)
from greenrobin_stocks._core import Routine
from greenrobin_stocks._models.base import build
from tests.accounts.records.support import (
    ACCOUNTS,
    DIVIDENDS,
    FIRST,
    NUMBERS,
    PORTFOLIOS,
    account_url,
    accounts,
    answer_listing,
    answer_pages,
    default_last,
    dividends,
    four_state_dividends,
    portfolio,
)
from tests.conftest import HttpMock
from tests.harness import run_routine
from tests.support import ANSWER_CLAUSE, REMOVED, edited

pytestmark = pytest.mark.unit

UNATTRIBUTABLE = (
    rf"^unexpected answer: GET \S+: a dividend's account isn't an account URL; "
    rf"{re.escape(ANSWER_CLAUSE)}$"
)


def models(entries: list[dict[str, Any]]) -> list[Dividend]:
    return [build(Dividend, entry) for entry in entries]


def ids(result: list[Dividend]) -> list[str | None]:
    return [dividend.id for dividend in result]


def outcome(read: Callable[[], object]) -> tuple[str, object]:
    """What ``read`` returns, or the class, text and body of the error it raises."""
    try:
        return ("returned", read())
    except UnreadableFieldError as error:
        return ("raised", (type(error), str(error)))
    except UnexpectedResponseError as error:
        return ("raised", (type(error), str(error), error.body))


def with_account(value: object) -> dict[str, Any]:
    return edited(dividends()[0], account=value)


# read_dividends_of's reading of each dividend's account


def asked(number: str) -> AccountsAsked:
    return AccountsAsked(asked=(number,), listed=NUMBERS)


def model_reading(entry: Any) -> str:
    """The account number the built model's ``account`` gives, raising as the read does."""
    number = account_url_number(build(Dividend, entry).account)
    if number is None:
        raise not_an_account_url("a dividend", url=DIVIDENDS, body=entry)
    return number


def test_an_account_url_without_its_trailing_slash_is_the_accounts(client: Client, http: HttpMock):
    entry = edited(dividends()[0], account=f"{ACCOUNTS}{FIRST}")
    answer_pages(http, DIVIDENDS, [entry], account_numbers=FIRST)

    kept = run_routine(client, _records.read_dividends_of(client._state, asked(FIRST)))

    assert ids(kept) == [entry["id"]]


@pytest.mark.parametrize(
    "account",
    [
        pytest.param(REMOVED, id="absent"),
        pytest.param(None, id="null"),
        pytest.param(f"https://api.robinhood.com/x/{FIRST}/", id="other-path"),
        pytest.param(f"{ACCOUNTS}{FIRST}/extra/", id="longer-path"),
        pytest.param(f"{ACCOUNTS}8000-0001/", id="number-not-letters-and-digits"),
        pytest.param("https://api.robinhood.com:abc/accounts/1/", id="unparsable"),
    ],
)
def test_an_unattributable_dividend_raises_with_no_chain(
    client: Client, http: HttpMock, account: object
):
    first, second, _ = dividends()
    answer_pages(http, DIVIDENDS, [first, edited(second, account=account)], account_numbers=FIRST)

    with pytest.raises(UnexpectedResponseError, match=UNATTRIBUTABLE) as raised:
        run_routine(client, _records.read_dividends_of(client._state, asked(FIRST)))

    assert raised.value.__cause__ is None
    assert raised.value.__context__ is None


@pytest.mark.parametrize(
    "entry",
    [
        pytest.param(with_account(account_url(FIRST)), id="url"),
        pytest.param(with_account(f"{ACCOUNTS}{FIRST}"), id="url-without-slash"),
        pytest.param(with_account(None), id="null"),
        pytest.param(with_account(""), id="empty"),
        pytest.param(with_account(REMOVED), id="absent"),
        pytest.param(with_account(" "), id="blank"),
        pytest.param(with_account(f"https://api.robinhood.com/x/{FIRST}/"), id="other-path"),
        pytest.param(with_account(f"{ACCOUNTS}{FIRST}/extra/"), id="longer-path"),
        pytest.param(with_account(f"{ACCOUNTS}8000-0001/"), id="number-not-letters-and-digits"),
        pytest.param(with_account("https://api.robinhood.com:abc/accounts/1/"), id="unparsable"),
        pytest.param(with_account(5), id="number"),
        pytest.param(with_account(True), id="boolean"),
        pytest.param(with_account([]), id="list"),
        pytest.param(with_account({}), id="object"),
        pytest.param(None, id="entry-null"),
        pytest.param("dividend", id="entry-text"),
        pytest.param(1, id="entry-int"),
        pytest.param(["1"], id="entry-list"),
    ],
)
def test_the_account_number_is_read_as_the_dividend_model_reads_it(entry: Any):
    assert outcome(lambda: _entry_account_number(entry)) == outcome(lambda: model_reading(entry))


# total_dividends and summarize_dividends


def test_the_total_counts_paid_and_reinvested_only():
    assert str(total_dividends(models(four_state_dividends()))) == "0.1333"


def test_the_summary_figures():
    summary = summarize_dividends(dividends()[1]["instrument"], models(dividends()))

    assert summary is not None
    assert (summary.dividend_rate, summary.first_dividend_amount, summary.amount_paid_to_date) == (
        Decimal("0.6211111110"),
        Decimal("0.06"),
        Decimal("0.12"),
    )


def test_the_summary_of_no_match_is_none():
    assert summarize_dividends("https://api.robinhood.com/instruments/x/", models([])) is None


# exact_sum and written


def test_an_empty_sum_is_a_decimal_zero():
    assert exact_sum([]) == 0
    assert type(exact_sum([])) is Decimal


def test_written_never_uses_exponent_form():
    assert written(Decimal("1E-7")) == "0.0000001"
    assert written(Decimal("1.5E+3")) == "1500"


# A hostile caller context changes no figure


def test_the_pure_figures_are_exact_under_a_precision_of_2():
    long_sum = [
        Decimal("0.10"),
        Decimal("123456789012345678901234567890.000000001"),
        Decimal("0.0333"),
    ]

    with decimal.localcontext(prec=2):
        total = total_dividends(models(four_state_dividends()))
        summary = summarize_dividends(dividends()[1]["instrument"], models(dividends()))
        exact = exact_sum(long_sum)

    assert str(total) == "0.1333"
    assert summary is not None
    assert summary.raw["amount_paid_to_date"] == "0.12"
    assert str(exact) == "123456789012345678901234567890.133300001"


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
def test_the_total_is_exact_under_the_callers_precision_of_2(client: Client, http: HttpMock):
    answer_listing(http, accounts())
    answer_pages(http, DIVIDENDS, four_state_dividends(), account_numbers=FIRST)

    assert run_routine(client, precision()) == 2
    assert str(client.get_total_dividends()) == "0.1333"


@pytest.mark.usefixtures("hostile_precision")
def test_the_summary_is_exact_under_the_callers_precision_of_2(client: Client):
    entries = [
        edited(entry, instrument=dividends()[1]["instrument"]) for entry in four_state_dividends()
    ]

    assert run_routine(client, precision()) == 2
    summary = client.get_dividends_by_instrument(entries[0]["instrument"], models(entries))

    assert summary is not None
    assert str(summary.amount_paid_to_date) == "0.1333"


@pytest.mark.usefixtures("hostile_precision")
def test_the_user_profile_summary_is_exact_under_the_callers_precision_of_2(
    client: Client, http: HttpMock
):
    answer_listing(http, default_last())
    http.get(f"{PORTFOLIOS}{FIRST}/", json=portfolio())
    entries = [edited(entry, account=account_url(FIRST)) for entry in four_state_dividends()]
    answer_pages(http, DIVIDENDS, entries, account_numbers=FIRST)

    assert run_routine(client, precision()) == 2
    summary = client.build_account_summary()

    assert str(summary.dividend_total) == "0.1333"
    assert summary.raw["dividend_total"] == "0.1333"
    assert str(summary.cash) == "122.5555"
