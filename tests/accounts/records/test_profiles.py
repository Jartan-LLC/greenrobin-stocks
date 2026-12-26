"""The profiles as models, one GET each.

Every case runs on ``Client`` and ``AsyncClient`` through the harness and asserts the exact
requests sent.
"""

import datetime
from collections.abc import Callable
from typing import Any, NamedTuple

import httpx2
import pytest

from greenrobin_stocks import (
    BasicProfile,
    Client,
    InvestmentProfile,
    RequestRefusedError,
    RequestTimeoutError,
    SecurityProfile,
    UnreadableFieldError,
    UserProfile,
    UserProfileOrigin,
)
from greenrobin_stocks._models.base import build
from tests.accounts.records.support import (
    ADDITIONAL_INFO,
    BASIC_INFO,
    INVESTMENT_PROFILE,
    USER,
    get,
    load,
    sent,
)
from tests.conftest import HttpMock
from tests.declared_keys import assert_kept_in_raw
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

UTC = datetime.UTC
MINUS_4 = datetime.timezone(datetime.timedelta(hours=-4))
UPDATED = datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)


class Profile(NamedTuple):
    method: str
    url: str
    fixture: str
    model: type


USER_PROFILE = Profile("load_user_profile", USER, "user_profile", UserProfile)
BASIC_PROFILE = Profile("load_basic_profile", BASIC_INFO, "basic_profile", BasicProfile)
PROFILES = [
    pytest.param(USER_PROFILE, id="user"),
    pytest.param(BASIC_PROFILE, id="basic"),
    pytest.param(
        Profile(
            "load_investment_profile", INVESTMENT_PROFILE, "investment_profile", InvestmentProfile
        ),
        id="investment",
    ),
    pytest.param(
        Profile("load_security_profile", ADDITIONAL_INFO, "security_profile", SecurityProfile),
        id="security",
    ),
]


def read(client: Client, http: HttpMock, method: str, url: str, payload: Any) -> Any:
    http.get(url, query={}, json=payload)
    reader: Callable[[], Any] = getattr(client, method)
    return reader()


def test_the_user_profile_reads_its_kinds_with_one_get(client: Client, http: HttpMock):
    record = load("user_profile")

    profile = read(client, http, "load_user_profile", USER, load("user_profile"))

    assert isinstance(profile, UserProfile)
    assert sent(http) == [get(USER)]
    assert profile.id == "facade15-0000-4000-8000-000000000001"
    for name in ("url", "id_info", "username", "email", "first_name", "last_name"):
        assert getattr(profile, name) == record[name], name
    assert profile.profile_name == record["profile_name"]
    assert profile.email_verified is True
    assert profile.moderation_removed is False
    assert profile.created_at == datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=MINUS_4)
    assert profile.created_at is not None
    assert profile.created_at.utcoffset() == datetime.timedelta(hours=-4)
    assert isinstance(profile.origin, UserProfileOrigin)
    assert profile.origin.locality == "xx"
    assert profile.origin.raw == record["origin"]
    assert profile.raw == record


def test_the_basic_profile_reads_its_kinds_with_one_get(client: Client, http: HttpMock):
    record = load("basic_profile")

    profile = read(client, http, "load_basic_profile", BASIC_INFO, load("basic_profile"))

    assert isinstance(profile, BasicProfile)
    assert sent(http) == [get(BASIC_INFO)]
    assert profile.date_of_birth == datetime.date(2026, 1, 2)
    assert type(profile.date_of_birth) is datetime.date
    assert profile.number_dependents == 1
    assert type(profile.number_dependents) is int
    assert profile.signup_as_rhs is True
    assert profile.updated_at == UPDATED
    for name in (
        "user",
        "address",
        "city",
        "state",
        "zipcode",
        "phone_number",
        "marital_status",
        "citizenship",
        "country_of_residence",
    ):
        assert getattr(profile, name) == record[name], name
    assert record["tax_id_ssn"] == ""
    assert profile.tax_id_ssn is None
    assert profile.raw == record


def test_the_basic_profile_keeps_leading_zeros(client: Client, http: HttpMock):
    payload = {**load("basic_profile"), "zipcode": "01234", "phone_number": "0123456789"}

    profile = read(client, http, "load_basic_profile", BASIC_INFO, payload)

    assert profile.zipcode == "01234"
    assert profile.phone_number == "0123456789"


def test_the_investment_profile_reads_its_kinds_with_one_get(client: Client, http: HttpMock):
    record = load("investment_profile")

    profile = read(
        client, http, "load_investment_profile", INVESTMENT_PROFILE, load("investment_profile")
    )

    assert isinstance(profile, InvestmentProfile)
    assert sent(http) == [get(INVESTMENT_PROFILE)]
    for name in ("total_net_worth", "annual_income", "liquid_net_worth"):
        assert getattr(profile, name) == "1_11111", name
    for name in (
        "tax_bracket",
        "source_of_funds",
        "investment_objective",
        "investment_experience",
        "risk_tolerance",
        "time_horizon",
        "liquidity_needs",
        "option_trading_experience",
    ):
        assert getattr(profile, name) == record[name], name
    assert profile.investment_experience_collected is True
    assert profile.suitability_verified is False
    assert profile.professional_trader is False
    assert profile.understand_option_spreads is False
    assert profile.updated_at == UPDATED
    assert profile.raw == record


def test_the_security_profile_reads_its_kinds_with_one_get(client: Client, http: HttpMock):
    record = load("security_profile")

    profile = read(client, http, "load_security_profile", ADDITIONAL_INFO, load("security_profile"))

    assert isinstance(profile, SecurityProfile)
    assert sent(http) == [get(ADDITIONAL_INFO)]
    for name in ("object_to_disclosure", "sweep_consent", "control_person"):
        assert getattr(profile, name) is False, name
    assert profile.security_affiliated_employee is False
    assert profile.agreed_to_rhs is True
    assert profile.agreed_to_rhs_margin is True
    for name in (
        "control_person_security_symbol",
        "security_affiliated_firm_relationship",
        "security_affiliated_firm_name",
        "security_affiliated_person_name",
        "security_affiliated_address",
    ):
        assert record[name] in ("", None), name
        assert getattr(profile, name) is None, name
    assert profile.stock_loan_consent_status == record["stock_loan_consent_status"]
    assert profile.rhs_stock_loan_consent_status == record["rhs_stock_loan_consent_status"]
    assert profile.updated_at == UPDATED
    assert profile.raw == record


@pytest.mark.parametrize("profile", PROFILES)
def test_an_extra_key_is_kept_in_raw_and_is_no_attribute(
    client: Client, http: HttpMock, profile: Profile
):
    extra = "brand_new_key"
    payload = {**load(profile.fixture), extra: "x1"}
    result = read(client, http, profile.method, profile.url, payload)

    assert isinstance(result, profile.model)
    assert result.raw[extra] == "x1"
    with pytest.raises(AttributeError):
        getattr(result, extra)


@pytest.mark.parametrize(
    ("profile", "field", "value"),
    [
        pytest.param(USER_PROFILE, "email_verified", "true", id="boolean"),
        pytest.param(BASIC_PROFILE, "date_of_birth", "01/02/2026", id="date"),
    ],
)
def test_an_unconvertible_value_raises_naming_the_model_and_field_without_the_value(
    client: Client, http: HttpMock, profile: Profile, field: str, value: str
):
    expected = {
        "email_verified": "UserProfile.email_verified: expected true or false",
        "date_of_birth": "BasicProfile.date_of_birth: expected a date (YYYY-MM-DD)",
    }[field]

    with pytest.raises(UnreadableFieldError) as raised:
        read(client, http, profile.method, profile.url, {**load(profile.fixture), field: value})

    assert str(raised.value) == f"{expected}; {ANSWER_CLAUSE}"
    assert raised.value.args == (f"{expected}; {ANSWER_CLAUSE}",)


@pytest.mark.parametrize("profile", PROFILES)
def test_a_refused_request_raises_its_status_and_returns_nothing(
    client: Client, http: HttpMock, profile: Profile
):
    http.get(profile.url, status=500, json={"detail": "boom"})

    with pytest.raises(RequestRefusedError) as raised:
        getattr(client, profile.method)()

    assert raised.value.status == 500
    assert sent(http) == [get(profile.url)]


@pytest.mark.parametrize("profile", PROFILES)
def test_a_timeout_raises_the_request_paths_timeout(
    client: Client, http: HttpMock, profile: Profile
):
    http.get(profile.url, body=httpx2.ReadTimeout("synthetic timeout"))

    with pytest.raises(RequestTimeoutError):
        getattr(client, profile.method)()


@pytest.mark.parametrize("profile", PROFILES)
def test_a_body_that_is_not_an_object_raises_naming_the_model(
    client: Client, http: HttpMock, profile: Profile
):
    http.get(profile.url, json=[load(profile.fixture)])

    with pytest.raises(UnreadableFieldError) as raised:
        getattr(client, profile.method)()

    assert str(raised.value) == f"{profile.model.__name__}: expected a JSON object; {ANSWER_CLAUSE}"


def test_the_profiles_null_only_keys_stay_in_raw_named_in_the_docstring():
    investment = {"interested_in_options": None}
    security = {
        "security_affiliated_address_subject": None,
        "security_affiliated_requires_duplicates": None,
    }

    assert_kept_in_raw(InvestmentProfile, build(InvestmentProfile, investment), investment)
    assert_kept_in_raw(SecurityProfile, build(SecurityProfile, security), security)
