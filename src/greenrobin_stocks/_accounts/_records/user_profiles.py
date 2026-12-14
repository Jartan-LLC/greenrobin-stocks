"""The login's profiles as response models, and the one routine that reads any of them.

It also holds the methods of both clients that read the profiles.
"""

import datetime
from typing import TypeVar

from greenrobin_stocks._accounts._records.urls import (
    ADDITIONAL_INFO,
    BASIC_INFO,
    INVESTMENT_PROFILE,
    USER,
)
from greenrobin_stocks._core import AsyncCore, ClientState, Routine, SyncCore, requires_login
from greenrobin_stocks._models.base import (
    Model,
    boolean_field,
    build,
    count_field,
    date_field,
    id_field,
    model_field,
    text_field,
    timestamp_field,
)
from greenrobin_stocks._request import request

_M = TypeVar("_M", bound=Model)


class UserProfileOrigin(Model):
    """Where the login's user signed up from: a ``UserProfile``'s ``origin``.

    It declares the field below; every other key is in ``.raw``. The field may be ``None``
    when Robinhood leaves it out, sends it null or sends an empty string.

    Attributes:
        locality: The locality the user signed up from.
    """

    locality: str | None = text_field()


class UserProfile(Model):
    """The login's user: its name, username and email.

    It declares the fields below; every other key is in ``.raw``. Every field may be
    ``None`` when Robinhood leaves it out, sends it null or sends an empty string.

    Attributes:
        id: The user's id.
        url: The user's URL.
        id_info: The URL of the user's identity record.
        username: The login's username.
        email: The login's email address.
        first_name: The user's first name.
        last_name: The user's last name.
        profile_name: The user's profile name.
        email_verified: Whether the email address is verified.
        moderation_removed: Whether moderation removed the profile.
        created_at: When the user was created.
        origin: Where the user signed up from.
    """

    id: str | None = id_field()
    url: str | None = text_field()
    id_info: str | None = text_field()
    username: str | None = text_field()
    email: str | None = text_field()
    first_name: str | None = text_field()
    last_name: str | None = text_field()
    profile_name: str | None = text_field()
    email_verified: bool | None = boolean_field()
    moderation_removed: bool | None = boolean_field()
    created_at: datetime.datetime | None = timestamp_field()
    origin: UserProfileOrigin | None = model_field(UserProfileOrigin)


class BasicProfile(Model):
    """The login's basic profile: address, phone number, date of birth and citizenship.

    It declares the fields below; every other key is in ``.raw``. Every field may be
    ``None`` when Robinhood leaves it out, sends it null or sends an empty string. Text is
    kept as sent, so a zip code or phone number keeps its leading zeros.

    Attributes:
        user: The URL of the profile's user.
        address: The street address.
        city: The city.
        state: The state.
        zipcode: The zip code, as sent.
        phone_number: The phone number, as sent.
        marital_status: The marital status.
        citizenship: The citizenship.
        country_of_residence: The country of residence.
        tax_id_ssn: The account holder's tax id, when Robinhood sends one. It is sensitive:
            keep it out of logs and files.
        date_of_birth: The date of birth.
        number_dependents: The number of dependents.
        signup_as_rhs: Whether the user signed up through Robinhood Securities.
        updated_at: When the profile last changed.
    """

    user: str | None = text_field()
    address: str | None = text_field()
    city: str | None = text_field()
    state: str | None = text_field()
    zipcode: str | None = text_field()
    phone_number: str | None = text_field()
    marital_status: str | None = text_field()
    citizenship: str | None = text_field()
    country_of_residence: str | None = text_field()
    tax_id_ssn: str | None = text_field()
    date_of_birth: datetime.date | None = date_field()
    number_dependents: int | None = count_field()
    signup_as_rhs: bool | None = boolean_field()
    updated_at: datetime.datetime | None = timestamp_field()


class InvestmentProfile(Model):
    """The login's investment profile: income, net worth, objectives and experience.

    It declares the fields below; every other key is in ``.raw``. Every field may be
    ``None`` when Robinhood leaves it out, sends it null or sends an empty string. The
    income and net worth fields are ranges, such as ``"1_11111"``, so they are text, kept
    as sent. This field came back ``null`` in every live read, so it stays in ``.raw``:
    ``interested_in_options``.

    Attributes:
        user: The URL of the profile's user.
        total_net_worth: The total net worth range.
        annual_income: The annual income range.
        liquid_net_worth: The liquid net worth range.
        tax_bracket: The tax bracket.
        source_of_funds: Where the invested money comes from.
        investment_objective: The investment objective.
        investment_experience: The investment experience.
        risk_tolerance: The risk tolerance.
        time_horizon: The time horizon.
        liquidity_needs: The liquidity needs.
        option_trading_experience: The option trading experience.
        investment_experience_collected: Whether the experience was collected.
        suitability_verified: Whether suitability was verified.
        professional_trader: Whether the user is a professional trader.
        understand_option_spreads: Whether the user understands option spreads.
        updated_at: When the profile last changed.
    """

    user: str | None = text_field()
    total_net_worth: str | None = text_field()
    annual_income: str | None = text_field()
    liquid_net_worth: str | None = text_field()
    tax_bracket: str | None = text_field()
    source_of_funds: str | None = text_field()
    investment_objective: str | None = text_field()
    investment_experience: str | None = text_field()
    risk_tolerance: str | None = text_field()
    time_horizon: str | None = text_field()
    liquidity_needs: str | None = text_field()
    option_trading_experience: str | None = text_field()
    investment_experience_collected: bool | None = boolean_field()
    suitability_verified: bool | None = boolean_field()
    professional_trader: bool | None = boolean_field()
    understand_option_spreads: bool | None = boolean_field()
    updated_at: datetime.datetime | None = timestamp_field()


class SecurityProfile(Model):
    """The login's security profile: disclosures, affiliations and consents.

    It declares the fields below; every other key is in ``.raw``. Every field may be
    ``None`` when Robinhood leaves it out, sends it null or sends an empty string. These
    fields came back ``null`` in every live read, so they stay in ``.raw``:
    ``security_affiliated_address_subject`` and ``security_affiliated_requires_duplicates``.

    Attributes:
        user: The URL of the profile's user.
        control_person_security_symbol: The symbol of the company the user controls.
        security_affiliated_firm_relationship: The relationship to an affiliated firm.
        security_affiliated_firm_name: The affiliated firm's name.
        security_affiliated_person_name: The affiliated person's name.
        security_affiliated_address: The affiliated firm's address.
        stock_loan_consent_status: The stock loan consent status.
        rhs_stock_loan_consent_status: The Robinhood Securities stock loan consent status.
        object_to_disclosure: Whether the user objects to disclosure to issuers.
        sweep_consent: Whether the user consents to cash sweep.
        control_person: Whether the user controls a public company.
        security_affiliated_employee: Whether the user works for an affiliated firm.
        agreed_to_rhs: Whether the user agreed to Robinhood Securities' terms.
        agreed_to_rhs_margin: Whether the user agreed to its margin terms.
        updated_at: When the profile last changed.
    """

    user: str | None = text_field()
    control_person_security_symbol: str | None = text_field()
    security_affiliated_firm_relationship: str | None = text_field()
    security_affiliated_firm_name: str | None = text_field()
    security_affiliated_person_name: str | None = text_field()
    security_affiliated_address: str | None = text_field()
    stock_loan_consent_status: str | None = text_field()
    rhs_stock_loan_consent_status: str | None = text_field()
    object_to_disclosure: bool | None = boolean_field()
    sweep_consent: bool | None = boolean_field()
    control_person: bool | None = boolean_field()
    security_affiliated_employee: bool | None = boolean_field()
    agreed_to_rhs: bool | None = boolean_field()
    agreed_to_rhs_margin: bool | None = boolean_field()
    updated_at: datetime.datetime | None = timestamp_field()


def read_profile(state: ClientState, url: str, model: type[_M]) -> Routine[_M]:
    """Read one profile with one GET of its fixed URL.

    Args:
        state: The client's state.
        url: The profile's fixed URL.
        model: The profile's model.

    Returns:
        The profile.

    Raises:
        UnreadableFieldError: The answer isn't an object, or holds a value the model can't
            read.
    """
    value = yield from request(state, "GET", url)
    return build(model, value)


class SyncMethods(SyncCore):
    """The profile methods on ``Client``."""

    @requires_login
    def load_user_profile(self) -> UserProfile:
        """Read the login's user profile, with one request.

        Returns:
            The user profile.

        Raises:
            UnreadableFieldError: The answer isn't an object, or holds a value the model
                can't read.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
        """
        return self._run(read_profile(self._state, USER, UserProfile))

    @requires_login
    def load_basic_profile(self) -> BasicProfile:
        """Read the login's basic profile, with one request.

        Returns:
            The basic profile.

        Raises:
            UnreadableFieldError: The answer isn't an object, or holds a value the model
                can't read.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
        """
        return self._run(read_profile(self._state, BASIC_INFO, BasicProfile))

    @requires_login
    def load_investment_profile(self) -> InvestmentProfile:
        """Read the login's investment profile, with one request.

        Returns:
            The investment profile.

        Raises:
            UnreadableFieldError: The answer isn't an object, or holds a value the model
                can't read.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
        """
        return self._run(read_profile(self._state, INVESTMENT_PROFILE, InvestmentProfile))

    @requires_login
    def load_security_profile(self) -> SecurityProfile:
        """Read the login's security profile, with one request.

        Returns:
            The security profile.

        Raises:
            UnreadableFieldError: The answer isn't an object, or holds a value the model
                can't read.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
        """
        return self._run(read_profile(self._state, ADDITIONAL_INFO, SecurityProfile))


class AsyncMethods(AsyncCore):
    """The profile methods on ``AsyncClient``, as coroutines."""

    @requires_login
    async def load_user_profile(self) -> UserProfile:
        """Read the login's user profile, with one request.

        Returns:
            The user profile.

        Raises:
            UnreadableFieldError: The answer isn't an object, or holds a value the model
                can't read.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
        """
        return await self._run(read_profile(self._state, USER, UserProfile))

    @requires_login
    async def load_basic_profile(self) -> BasicProfile:
        """Read the login's basic profile, with one request.

        Returns:
            The basic profile.

        Raises:
            UnreadableFieldError: The answer isn't an object, or holds a value the model
                can't read.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
        """
        return await self._run(read_profile(self._state, BASIC_INFO, BasicProfile))

    @requires_login
    async def load_investment_profile(self) -> InvestmentProfile:
        """Read the login's investment profile, with one request.

        Returns:
            The investment profile.

        Raises:
            UnreadableFieldError: The answer isn't an object, or holds a value the model
                can't read.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
        """
        return await self._run(read_profile(self._state, INVESTMENT_PROFILE, InvestmentProfile))

    @requires_login
    async def load_security_profile(self) -> SecurityProfile:
        """Read the login's security profile, with one request.

        Returns:
            The security profile.

        Raises:
            UnreadableFieldError: The answer isn't an object, or holds a value the model
                can't read.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
        """
        return await self._run(read_profile(self._state, ADDITIONAL_INFO, SecurityProfile))
