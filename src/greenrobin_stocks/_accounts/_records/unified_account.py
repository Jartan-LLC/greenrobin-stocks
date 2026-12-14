"""One account's unified record from Robinhood's bonfire host, its models and its routine.

It also holds the method of both clients that reads the record.
"""

import datetime
from typing import Final

from greenrobin_stocks._accounts._selection import (
    asked_account_number,
    check_account_number,
    entry_field,
    read_accounts_asked,
)
from greenrobin_stocks._core import AsyncCore, ClientState, Routine, SyncCore, requires_login
from greenrobin_stocks._models.base import (
    Model,
    boolean_field,
    build,
    model_field,
    text_field,
    timestamp_field,
)
from greenrobin_stocks._request import JSONValue, UnexpectedResponseError, request


class UnifiedAccountMoney(Model):
    """One money figure of a unified account record: an amount and its currency.

    It declares the fields below; every other key is in ``.raw``. Every field may be ``None``
    when Robinhood leaves it out, sends it null or sends an empty string. ``amount`` is the
    decimal text as Robinhood sends it, not converted to a number.

    Attributes:
        amount: The amount, as Robinhood's text, such as ``"1250.00"``.
        currency_code: The currency's code, such as ``"USD"``.
        currency_id: The id of the currency.
    """

    amount: str | None = text_field()
    currency_code: str | None = text_field()
    currency_id: str | None = text_field()


class UnifiedAccountCrypto(Model):
    """The crypto part of a unified account record.

    It declares the fields below; every other key is in ``.raw``. Every field may be ``None``
    when Robinhood leaves it out, sends it null or sends an empty string.

    Attributes:
        equity: The crypto equity.
        market_value: The crypto market value.
        opened_at: When the crypto account was opened.
    """

    equity: UnifiedAccountMoney | None = model_field(UnifiedAccountMoney)
    market_value: UnifiedAccountMoney | None = model_field(UnifiedAccountMoney)
    opened_at: datetime.datetime | None = timestamp_field()


class UnifiedAccountEquities(Model):
    """The stock part of a unified account record.

    It declares the fields below; every other key is in ``.raw``. Every field may be ``None``
    when Robinhood leaves it out, sends it null or sends an empty string. These fields came
    back ``null`` in every live read, so they stay in ``.raw``: ``apex_account_number`` and
    ``available_margin``.

    Attributes:
        active_subscription_id: The id of the account's active subscription.
        equity: The stock equity.
        margin_maintenance: The margin maintenance requirement.
        market_value: The stock market value.
        opened_at: When the stock account was opened.
        rhs_account_number: The account's Robinhood Securities number.
        total_margin: The total margin.
    """

    active_subscription_id: str | None = text_field()
    equity: UnifiedAccountMoney | None = model_field(UnifiedAccountMoney)
    margin_maintenance: UnifiedAccountMoney | None = model_field(UnifiedAccountMoney)
    market_value: UnifiedAccountMoney | None = model_field(UnifiedAccountMoney)
    opened_at: datetime.datetime | None = timestamp_field()
    rhs_account_number: str | None = text_field()
    total_margin: UnifiedAccountMoney | None = model_field(UnifiedAccountMoney)


class UnifiedAccountMarginHealth(Model):
    """The margin health of a unified account record.

    It declares the fields below; every other key is in ``.raw``. Every field may be ``None``
    when Robinhood leaves it out, sends it null or sends an empty string. This field came back
    ``null`` in every live read, so it stays in ``.raw``: ``margin_buffer_amount``.

    Attributes:
        margin_buffer: The margin buffer, as Robinhood's text.
        margin_health_state: The margin health state, as Robinhood's word.
    """

    margin_buffer: str | None = text_field()
    margin_health_state: str | None = text_field()


class UnifiedAccount(Model):
    """One account's unified record: buying power, cash held, equity, market values and margin.

    It declares the fields below; every other key is in ``.raw``. Every field may be ``None``
    when Robinhood leaves it out, sends it null or sends an empty string. These fields came
    back ``null`` in every live read, so they stay in ``.raw``: ``advisory_account_variant``,
    ``buying_power_display_currency`` and ``off_intraday_account_buying_power``.

    Attributes:
        account_buying_power: The account's buying power.
        account_number: The account's number.
        agentic_allowed: Whether agentic trading is allowed on the account.
        agentic_audience: The account's agentic audience, as Robinhood's word.
        brokerage_account_type: The account's brokerage type, as Robinhood's word.
        cash_available_from_instant_deposits: Cash available from instant deposits.
        cash_held_for_currency_orders: Cash held for currency orders.
        cash_held_for_dividends: Cash held for dividends.
        cash_held_for_equity_orders: Cash held for stock orders.
        cash_held_for_options_collateral: Cash held as collateral for options.
        cash_held_for_orders: Cash held for open orders.
        cash_held_for_restrictions: Cash held for restrictions.
        created_at: When the account was created.
        crypto: The crypto part of the account.
        crypto_buying_power: The crypto buying power.
        equities: The stock part of the account.
        extended_hours_portfolio_equity: The portfolio equity in extended hours.
        has_futures_account: Whether the login has a futures account.
        instant_allocated: The instant deposit amount allocated.
        is_original: Whether this is the login's original account.
        levered_amount: The levered amount.
        management_type: How the account is managed, as Robinhood's word.
        margin_health: The account's margin health.
        near_margin_call: Whether the account is near a margin call.
        nickname: The account's nickname.
        options_buying_power: The options buying power.
        portfolio_equity: The portfolio equity.
        portfolio_previous_close: The portfolio's value at the previous close.
        previous_close: The value at the previous close.
        regular_hours_portfolio_equity: The portfolio equity in regular hours.
        rhs_account_number: The account's Robinhood Securities number.
        sbloc_enabled: Whether securities-backed lending is enabled.
        total_absolute_market_value: The total absolute market value.
        total_equity: The total equity.
        total_extended_hours_equity: The total equity in extended hours.
        total_extended_hours_market_value: The total market value in extended hours.
        total_market_value: The total market value.
        total_regular_hours_equity: The total equity in regular hours.
        total_regular_hours_market_value: The total market value in regular hours.
        uninvested_cash: The uninvested cash.
        withdrawable_cash: The cash that can be withdrawn.
    """

    account_buying_power: UnifiedAccountMoney | None = model_field(UnifiedAccountMoney)
    account_number: str | None = text_field()
    agentic_allowed: bool | None = boolean_field()
    agentic_audience: str | None = text_field()
    brokerage_account_type: str | None = text_field()
    cash_available_from_instant_deposits: UnifiedAccountMoney | None = model_field(
        UnifiedAccountMoney
    )
    cash_held_for_currency_orders: UnifiedAccountMoney | None = model_field(UnifiedAccountMoney)
    cash_held_for_dividends: UnifiedAccountMoney | None = model_field(UnifiedAccountMoney)
    cash_held_for_equity_orders: UnifiedAccountMoney | None = model_field(UnifiedAccountMoney)
    cash_held_for_options_collateral: UnifiedAccountMoney | None = model_field(UnifiedAccountMoney)
    cash_held_for_orders: UnifiedAccountMoney | None = model_field(UnifiedAccountMoney)
    cash_held_for_restrictions: UnifiedAccountMoney | None = model_field(UnifiedAccountMoney)
    created_at: datetime.datetime | None = timestamp_field()
    crypto: UnifiedAccountCrypto | None = model_field(UnifiedAccountCrypto)
    crypto_buying_power: UnifiedAccountMoney | None = model_field(UnifiedAccountMoney)
    equities: UnifiedAccountEquities | None = model_field(UnifiedAccountEquities)
    extended_hours_portfolio_equity: UnifiedAccountMoney | None = model_field(UnifiedAccountMoney)
    has_futures_account: bool | None = boolean_field()
    instant_allocated: UnifiedAccountMoney | None = model_field(UnifiedAccountMoney)
    is_original: bool | None = boolean_field()
    levered_amount: UnifiedAccountMoney | None = model_field(UnifiedAccountMoney)
    management_type: str | None = text_field()
    margin_health: UnifiedAccountMarginHealth | None = model_field(UnifiedAccountMarginHealth)
    near_margin_call: bool | None = boolean_field()
    nickname: str | None = text_field()
    options_buying_power: UnifiedAccountMoney | None = model_field(UnifiedAccountMoney)
    portfolio_equity: UnifiedAccountMoney | None = model_field(UnifiedAccountMoney)
    portfolio_previous_close: UnifiedAccountMoney | None = model_field(UnifiedAccountMoney)
    previous_close: UnifiedAccountMoney | None = model_field(UnifiedAccountMoney)
    regular_hours_portfolio_equity: UnifiedAccountMoney | None = model_field(UnifiedAccountMoney)
    rhs_account_number: str | None = text_field()
    sbloc_enabled: bool | None = boolean_field()
    total_absolute_market_value: UnifiedAccountMoney | None = model_field(UnifiedAccountMoney)
    total_equity: UnifiedAccountMoney | None = model_field(UnifiedAccountMoney)
    total_extended_hours_equity: UnifiedAccountMoney | None = model_field(UnifiedAccountMoney)
    total_extended_hours_market_value: UnifiedAccountMoney | None = model_field(UnifiedAccountMoney)
    total_market_value: UnifiedAccountMoney | None = model_field(UnifiedAccountMoney)
    total_regular_hours_equity: UnifiedAccountMoney | None = model_field(UnifiedAccountMoney)
    total_regular_hours_market_value: UnifiedAccountMoney | None = model_field(UnifiedAccountMoney)
    uninvested_cash: UnifiedAccountMoney | None = model_field(UnifiedAccountMoney)
    withdrawable_cash: UnifiedAccountMoney | None = model_field(UnifiedAccountMoney)


UNIFIED_ACCOUNTS_URL: Final[str] = "https://bonfire.robinhood.com/accounts/unified/"


def _unanswered(answer: JSONValue, detail: str) -> UnexpectedResponseError:
    """Return the error for an answer that gives no one item for the account asked."""
    return UnexpectedResponseError(
        method="GET", url=UNIFIED_ACCOUNTS_URL, body=answer, detail=f"the unified-account {detail}"
    )


def read_unified_account(state: ClientState, account_number: str | None) -> Routine[UnifiedAccount]:
    """Read one account's unified record: the one given, or the default account.

    The account is matched against one read of the listing, then the one bonfire answer's
    items are matched against it, as a given number is matched. No ``next`` link is followed.

    Args:
        state: The client's state.
        account_number: The account's number, or ``None`` for the default; checked before
            anything is sent.

    Returns:
        The account's record, from one request after the account is resolved; its ``.raw`` is
        the item as received.

    Raises:
        TypeError: ``account_number`` isn't a ``str``; nothing is sent.
        ValueError: ``account_number`` isn't ASCII letters and digits, with nothing sent; or
            it isn't one of the listed accounts, or matches two of them only when letter
            case is ignored, with no bonfire request sent.
        DefaultAccountError: Without a number, Robinhood lists no account, or lists several and
            marks none or several as the default; no bonfire request is sent.
        UnexpectedResponseError: A page of the account listing isn't a page of results, or
            links off Robinhood's hosts; or the answer isn't an object holding a ``results``
            list, or holds no item, or several, for the account. The message names no account.
        UnreadableFieldError: An item isn't an object, or its ``account_number`` isn't text;
            the account's item holds a value its model can't read; or the listing can't be
            read, as ``read_accounts_asked`` raises it.
    """
    number = None if account_number is None else check_account_number(account_number)
    asked = yield from read_accounts_asked(state, number)
    answer = yield from request(state, "GET", UNIFIED_ACCOUNTS_URL)
    results = answer.get("results") if isinstance(answer, dict) else None
    if not isinstance(results, list):
        raise _unanswered(answer, "answer isn't an object holding a results list")
    matches = [
        item
        for item in results
        if isinstance(found := entry_field(UnifiedAccount, item, "account_number"), str)
        and asked_account_number(found, asked.asked, asked.listed) is not None
    ]
    if not matches:
        raise _unanswered(answer, "answer holds no item for the account asked")
    if len(matches) > 1:
        raise _unanswered(answer, "answer holds several items for the account asked")
    return build(UnifiedAccount, matches[0])


class SyncMethods(SyncCore):
    """The unified account method on ``Client``."""

    @requires_login
    def load_phoenix_account(self, *, account_number: str | None = None) -> UnifiedAccount:
        """Read one account's unified record from Robinhood's bonfire host.

        The record holds the account's buying power, the cash held for orders and other
        uses, its equity and market values, and its margin health, with the stock and crypto
        parts apart.

        Args:
            account_number: The account's number, or ``None`` for the default account.

        Returns:
            The account's unified record.

        Raises:
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            TypeError: ``account_number`` isn't a ``str``.
            ValueError: ``account_number`` isn't ASCII letters and digits only, isn't one of
                the listed accounts, or matches two of them only when letter case is ignored.
            UnreadableFieldError: An item of bonfire's answer isn't a JSON object, or has an
                ``account_number`` that isn't a string; or the account's item holds a value its
                model can't read; or a listed entry isn't a JSON object, or, without
                ``account_number``, has an ``is_default`` other than ``true``, ``false``,
                ``null`` or ``""``, or, given ``account_number``, has an ``account_number``
                that isn't a string; or, without ``account_number``, the default account has
                no number or one that isn't ASCII letters and digits.
            UnexpectedResponseError: A page of the account listing isn't a page of results,
                or links off Robinhood's hosts; or bonfire's answer isn't an object holding a
                ``results`` list, or holds no item, or several, for the account.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
        """
        return self._run(read_unified_account(self._state, account_number))


class AsyncMethods(AsyncCore):
    """The unified account method on ``AsyncClient``, as coroutines."""

    @requires_login
    async def load_phoenix_account(self, *, account_number: str | None = None) -> UnifiedAccount:
        """Read one account's unified record from Robinhood's bonfire host.

        The record holds the account's buying power, the cash held for orders and other
        uses, its equity and market values, and its margin health, with the stock and crypto
        parts apart.

        Args:
            account_number: The account's number, or ``None`` for the default account.

        Returns:
            The account's unified record.

        Raises:
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            TypeError: ``account_number`` isn't a ``str``.
            ValueError: ``account_number`` isn't ASCII letters and digits only, isn't one of
                the listed accounts, or matches two of them only when letter case is ignored.
            UnreadableFieldError: An item of bonfire's answer isn't a JSON object, or has an
                ``account_number`` that isn't a string; or the account's item holds a value its
                model can't read; or a listed entry isn't a JSON object, or, without
                ``account_number``, has an ``is_default`` other than ``true``, ``false``,
                ``null`` or ``""``, or, given ``account_number``, has an ``account_number``
                that isn't a string; or, without ``account_number``, the default account has
                no number or one that isn't ASCII letters and digits.
            UnexpectedResponseError: A page of the account listing isn't a page of results,
                or links off Robinhood's hosts; or bonfire's answer isn't an object holding a
                ``results`` list, or holds no item, or several, for the account.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
        """
        return await self._run(read_unified_account(self._state, account_number))
