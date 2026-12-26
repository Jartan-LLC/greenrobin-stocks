"""The option vocabulary on its own: input rules, match rule, pick, URLs and exceptions.

No client and no request: each name is called directly.
"""

import dataclasses
import datetime
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import (
    AmbiguousOptionError,
    GreenrobinStocksError,
    InactiveOptionError,
    NoTradableChainError,
    OptionNotFoundError,
)
from greenrobin_stocks._models.base import build
from greenrobin_stocks._options._lookups import (
    OPTION_CHAINS,
    OPTION_INSTRUMENTS,
    ChainRef,
    CheckedContract,
    OptionFilters,
    OptionInstrument,
    check_contract,
    check_filters,
    led_by,
    option_instrument_url,
    pick_chain,
    refuse_none,
    was_asked,
)
from tests.client.exceptions_support import ROUND_TRIPS
from tests.options.lookups.fixtures import CHAIN_ID, OPTION_ID, OTHER_CHAIN_ID, option

pytestmark = pytest.mark.unit

FLOAT_HINT = r"^strike_price must be a Decimal, a str or an int, not float; to pass"
TWO_IDS = ("11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222")


# The expiration date


@pytest.mark.parametrize(
    "value",
    ["2026-01-02", type("Text", (str,), {})("2026-01-02"), datetime.date(2026, 1, 2)],
    ids=["str", "str-subclass", "date"],
)
def test_an_expiration_date_reads_as_its_day(value: object):
    assert check_filters(expiration_date=value).expiration_date == datetime.date(2026, 1, 2)
    assert check_contract(value, "1", "call").expiration_date == datetime.date(2026, 1, 2)


@pytest.mark.parametrize(
    ("value", "type_name"),
    [(datetime.datetime(2026, 1, 2, 9, 30, tzinfo=datetime.UTC), "datetime"), (20260102, "int")],
    ids=["datetime", "int"],
)
def test_an_expiration_date_of_another_type_is_a_type_error_naming_it(
    value: object, type_name: str
):
    message = (
        rf"^expiration_date must be a datetime\.date or a str written YYYY-MM-DD, not {type_name}"
    )
    with pytest.raises(TypeError, match=message):
        check_filters(expiration_date=value)
    with pytest.raises(TypeError, match=message):
        check_contract(value, "1", "call")


@pytest.mark.parametrize(
    "value",
    ["2026-1-2", "2026-02-30", " 2026-01-02", "2026-01-02\n", "\uff12\uff10\uff12\uff16-01-02"],
    ids=["short", "no-such-day", "space", "newline", "non-ascii"],
)
def test_a_malformed_expiration_date_is_a_value_error_naming_it(value: str):
    message = r"^expiration_date must be a calendar day written YYYY-MM-DD"
    with pytest.raises(ValueError, match=message) as raised:
        check_filters(expiration_date=value)
    assert raised.value.__context__ is None
    with pytest.raises(ValueError, match=message):
        check_contract(value, "1", "call")


# check_filters and check_contract


def test_no_filter_gives_empty_filters():
    assert check_filters() == OptionFilters(None, None, None)


def test_each_filter_reads_exactly():
    filters = check_filters(
        expiration_date="2026-01-02", strike_price="122.50", option_type=" Call "
    )
    assert filters == OptionFilters(datetime.date(2026, 1, 2), Decimal("122.50"), "call")
    assert str(filters.strike_price) == "122.50"


def test_the_contract_reads_as_a_checked_contract():
    contract = check_contract("2026-01-02", "122.50", " Call ")
    assert contract == CheckedContract(datetime.date(2026, 1, 2), Decimal("122.50"), "call")


@pytest.mark.parametrize(
    ("given", "read"),
    [("122.50", "122.50"), (Decimal("122.5555"), "122.5555"), (5, "5")],
)
def test_a_strike_reads_as_its_exact_decimal(given: object, read: str):
    assert str(check_filters(strike_price=given).strike_price) == read
    assert str(check_contract("2026-01-02", given, "put").strike_price) == read


@pytest.mark.parametrize(
    ("arguments", "error", "message"),
    [
        ({"strike_price": 122.5}, TypeError, FLOAT_HINT),
        ({"strike_price": True}, TypeError, r"^strike_price must be a Decimal, a str or an int"),
        ({"strike_price": "abc"}, ValueError, r"^strike_price must be a finite decimal number"),
        ({"strike_price": "nan"}, ValueError, r"^strike_price must be a finite decimal number"),
        ({"option_type": "both"}, ValueError, r"^option_type must be 'call' or 'put', not 'both'$"),
        ({"option_type": 1}, TypeError, r"^option_type must be a str, 'call' or 'put', not int$"),
        (
            {"expiration_date": "2026-1-2"},
            ValueError,
            r"^expiration_date must be a calendar day written YYYY-MM-DD",
        ),
        (
            {"expiration_date": datetime.datetime(2026, 1, 2, 9, 30, tzinfo=datetime.UTC)},
            TypeError,
            r"^expiration_date must be a datetime\.date or a str .*not datetime",
        ),
    ],
    ids=["float", "bool", "abc", "nan", "type-both", "type-int", "date-short", "date-datetime"],
)
def test_a_refused_filter_raises_naming_it(
    arguments: dict[str, Any], error: type[Exception], message: str
):
    with pytest.raises(error, match=message):
        check_filters(**arguments)
    contract: dict[str, Any] = {
        "expiration_date": "2026-01-02",
        "strike_price": "1",
        "option_type": "call",
    }
    contract.update(arguments)
    with pytest.raises(error, match=message):
        check_contract(**contract)


@pytest.mark.parametrize(
    ("contract", "named"),
    [
        ((None, "1", "call"), "expiration_date"),
        (("2026-01-02", None, "call"), "strike_price"),
        (("2026-01-02", "1", None), "option_type"),
    ],
)
def test_the_contract_refuses_none_naming_the_argument(contract: tuple[Any, ...], named: str):
    with pytest.raises(TypeError, match=rf"^{named} must"):
        check_contract(*contract)


def test_with_several_bad_arguments_the_first_in_signature_order_is_reported():
    with pytest.raises(TypeError, match=r"^expiration_date"):
        check_contract(None, 1.5, "both")
    with pytest.raises(TypeError, match=r"^strike_price"):
        check_contract("2026-01-02", 1.5, "both")
    with pytest.raises(ValueError, match=r"^expiration_date"):
        check_filters(expiration_date="x", strike_price=1.5, option_type="both")


def test_the_option_type_rule_names_the_argument_and_no_method():
    with pytest.raises(TypeError, match=r"^option_type must be a str\b.*not int$"):
        check_filters(option_type=5)
    with pytest.raises(TypeError, match=r"^option_type must be a str\b.*not NoneType$"):
        check_contract("2026-01-02", "1", None)
    with pytest.raises(ValueError, match=r"^option_type must be 'call' or 'put', not 'both'$"):
        check_filters(option_type="both")


def test_refuse_none_returns_a_value_given():
    assert refuse_none(0, "strike_price") == 0


def test_refuse_none_names_the_argument():
    with pytest.raises(TypeError, match=r"^strike_price is required, not None$"):
        refuse_none(None, "strike_price")


# The boundary that leads a method's refusals


@pytest.mark.parametrize(
    "error",
    [TypeError("x must be a str, not int"), ValueError("x is empty after trimming")],
    ids=["type-error", "value-error"],
)
def test_the_boundary_leads_a_refusal_once_and_raises_the_same_object(
    error: TypeError | ValueError,
):
    # GIVEN a refusal with a cause and a note, raised from its own frame
    message = str(error)
    cause = LookupError("the cause")
    error.__cause__ = cause
    error.add_note("a note")

    def refuse() -> None:
        raise error

    # WHEN it is raised inside the boundary
    with pytest.raises(type(error)) as raised, led_by("find_x"):
        refuse()

    # THEN the same object comes out, led once, its cause, note and traceback kept
    assert raised.value is error
    assert raised.value.args == (f"find_x(): {message}",)
    assert raised.value.__cause__ is cause
    assert raised.value.__notes__ == ["a note"]
    assert raised.traceback[-1].name == "refuse"


def test_the_boundary_passes_another_exception_unchanged():
    error = LookupError("not a refusal")

    with pytest.raises(LookupError) as raised, led_by("find_x"):
        raise error

    assert raised.value is error
    assert raised.value.args == ("not a refusal",)


def test_the_boundary_changes_nothing_when_nothing_is_raised():
    with led_by("find_x"):
        filters = check_filters(option_type=" Call ")

    assert filters == OptionFilters(None, None, "call")


# Matches

REF = ChainRef(CHAIN_ID, "AAPL")
ASKED = CheckedContract(datetime.date(2026, 1, 2), Decimal("122.5555"), "call")


def record(**changes: Any) -> OptionInstrument:
    payload = option()
    payload.update(changes)
    return build(OptionInstrument, payload)


def test_the_committed_option_matches_its_contract():
    assert was_asked(record(), REF, ASKED)


def test_a_strike_written_with_trailing_zeros_matches():
    asked = CheckedContract(datetime.date(2026, 1, 2), Decimal("122.5"), "call")
    assert was_asked(record(strike_price="122.50"), REF, asked)


def test_a_chain_id_in_upper_case_matches():
    assert was_asked(record(chain_id=CHAIN_ID.upper()), REF, ASKED)


@pytest.mark.parametrize(
    "changes",
    [
        {"expiration_date": "2026-01-09"},
        {"strike_price": "122.5556"},
        {"type": "put"},
        {"chain_id": OTHER_CHAIN_ID},
        {"state": "inactive"},
        {"expiration_date": None},
        {"strike_price": None},
        {"type": None},
        {"chain_id": None},
        {"state": None},
    ],
    ids=[
        "date",
        "strike",
        "type",
        "chain",
        "state",
        "no-date",
        "no-strike",
        "no-type",
        "no-chain",
        "no-state",
    ],
)
def test_a_record_differing_in_one_field_or_lacking_it_does_not_match(changes: dict[str, Any]):
    assert not was_asked(record(**changes), REF, ASKED)


# pick_chain


def test_the_only_chain_is_picked():
    assert pick_chain("AAPL", [REF]) is REF


def test_two_chains_are_ambiguous_with_no_contract():
    refs = [ChainRef(TWO_IDS[0], "SPXW"), ChainRef(TWO_IDS[1], "SPXQ")]
    with pytest.raises(AmbiguousOptionError) as raised:
        pick_chain("SPX", refs)
    error = raised.value
    assert error.candidate_ids == TWO_IDS
    assert (error.expiration_date, error.strike_price, error.option_type) == (None, None, None)


def test_no_chain_is_no_tradable_chain():
    with pytest.raises(NoTradableChainError) as raised:
        pick_chain("SPX", [])
    assert raised.value.symbol == "SPX"


# URLs and frozen values


def test_the_endpoints():
    assert OPTION_INSTRUMENTS == "https://api.robinhood.com/options/instruments/"
    assert OPTION_CHAINS == "https://api.robinhood.com/options/chains/"
    assert option_instrument_url(OPTION_ID) == (
        f"https://api.robinhood.com/options/instruments/{OPTION_ID}/"
    )


def test_the_chain_reference_and_the_filters_are_frozen():
    with pytest.raises(dataclasses.FrozenInstanceError):
        REF.id = OTHER_CHAIN_ID  # pyright: ignore[reportAttributeAccessIssue] -- frozen
    with pytest.raises(dataclasses.FrozenInstanceError):
        ASKED.option_type = "put"  # pyright: ignore[reportAttributeAccessIssue] -- frozen
    assert REF.record is None


# Exceptions


@pytest.mark.parametrize(
    "cls", [NoTradableChainError, OptionNotFoundError, AmbiguousOptionError, InactiveOptionError]
)
def test_each_exception_derives_from_the_library_base(cls: type[Exception]):
    assert issubclass(cls, GreenrobinStocksError)


def test_no_tradable_chain_names_the_symbol():
    error = NoTradableChainError("AAPL")
    assert error.symbol == "AAPL"
    assert error.args == ("no tradable option chain for symbol 'AAPL'",)


def test_a_contract_not_found_names_the_four_contract_attributes():
    error = OptionNotFoundError(
        symbol="AAPL",
        expiration_date=datetime.date(2026, 1, 2),
        strike_price=Decimal("122.5"),
        option_type="call",
    )
    assert (error.symbol, error.expiration_date, error.strike_price, error.option_type) == (
        "AAPL",
        datetime.date(2026, 1, 2),
        Decimal("122.5"),
        "call",
    )
    assert error.option_id is None
    assert error.args == (
        "no option matches symbol='AAPL', expiration_date='2026-01-02', "
        "strike_price='122.5', option_type='call'",
    )
    assert error.__cause__ is None


def test_a_strike_is_named_in_plain_decimal_form():
    error = OptionNotFoundError(symbol="AAPL", strike_price=Decimal("1E+3"))
    assert str(error) == "no option matches symbol='AAPL', strike_price='1000'"


def test_a_by_id_not_found_names_the_id_only():
    error = OptionNotFoundError(option_id=OPTION_ID)
    assert (error.symbol, error.expiration_date, error.strike_price, error.option_type) == (
        None,
        None,
        None,
        None,
    )
    assert error.option_id == OPTION_ID
    assert error.args == (f"no option matches option_id='{OPTION_ID}'",)


def test_option_not_found_takes_keyword_arguments_only():
    with pytest.raises(TypeError):
        OptionNotFoundError("AAPL")  # pyright: ignore[reportCallIssue] -- refused call shape


def test_an_ambiguous_match_over_two_options_names_the_contract_and_each_candidate():
    error = AmbiguousOptionError(
        "AAPL",
        [(TWO_IDS[0], "AAPL"), (TWO_IDS[1], "AAPL")],
        expiration_date=datetime.date(2026, 1, 2),
        strike_price=Decimal("122.5555"),
        option_type="call",
    )
    assert error.symbol == "AAPL"
    assert (error.expiration_date, error.strike_price, error.option_type) == (
        datetime.date(2026, 1, 2),
        Decimal("122.5555"),
        "call",
    )
    assert error.candidate_ids == TWO_IDS
    assert error.candidate_symbols == ("AAPL", "AAPL")
    assert error.args == (
        "several candidates match symbol='AAPL', expiration_date='2026-01-02', "
        f"strike_price='122.5555', option_type='call': '{TWO_IDS[0]}' ('AAPL'), "
        f"'{TWO_IDS[1]}' ('AAPL')",
    )


def test_an_ambiguous_match_over_two_chains_names_the_symbol_and_each_chain():
    error = AmbiguousOptionError("SPX", iter([(TWO_IDS[0], "SPX"), (TWO_IDS[1], None)]))
    assert error.candidate_ids == TWO_IDS
    assert error.candidate_symbols == ("SPX", None)
    assert (error.expiration_date, error.strike_price, error.option_type) == (None, None, None)
    assert error.args == (
        f"several candidates match symbol='SPX': '{TWO_IDS[0]}' ('SPX'), "
        f"'{TWO_IDS[1]}' (no chain symbol)",
    )


def test_an_inactive_option_names_its_id_and_state():
    # "expired" is synthetic: every captured option record is "active".
    error = InactiveOptionError(OPTION_ID, "expired")
    assert error.option_id == OPTION_ID
    assert error.state == "expired"
    assert error.args == (
        f"option_id='{OPTION_ID}' names an option that isn't active; "
        "an order that opens a position on it is not sent",
    )
    assert "expired" not in str(error)


@pytest.mark.parametrize("round_trip", ROUND_TRIPS)
def test_an_inactive_option_comes_back_whole(
    round_trip: Callable[[BaseException], BaseException],
):
    error = InactiveOptionError(OPTION_ID, "expired")  # a synthetic state

    rebuilt = round_trip(error)

    assert type(rebuilt) is type(error)
    assert rebuilt.args == error.args
    assert str(rebuilt) == str(error)
    assert vars(rebuilt) == vars(error)
