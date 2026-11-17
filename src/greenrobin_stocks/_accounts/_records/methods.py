"""The account-record methods of ``Client`` and ``AsyncClient``, each a thin pair over one routine."""

from collections.abc import Iterable
from decimal import Decimal

from greenrobin_stocks._accounts._records.dividends import (
    Dividend,
    DividendSummary,
    account_dividend_total,
    account_dividends,
    instrument_summary,
)
from greenrobin_stocks._accounts._records.positions import (
    StockPosition,
    read_all_positions,
    read_open_positions,
)
from greenrobin_stocks._accounts._records.summary import AccountSummary, account_summary
from greenrobin_stocks._accounts._records.urls import (
    ADDITIONAL_INFO,
    BASIC_INFO,
    INVESTMENT_PROFILE,
    USER,
)
from greenrobin_stocks._accounts._records.user_profiles import (
    BasicProfile,
    InvestmentProfile,
    SecurityProfile,
    UserProfile,
    read_profile,
)
from greenrobin_stocks._core import AsyncCore, SyncCore, requires_login


class SyncMethods(SyncCore):
    """The account-record methods on ``Client``."""

    @requires_login
    def load_user_profile(self) -> UserProfile:
        """Read the login's user profile, with one request.

        Returns:
            The user profile.

        Raises:
            UnreadableFieldError: The answer isn't an object, or holds a value the model
                can't read.
            RequestFailedError: The request failed.
            LoginRequiredError: The client isn't logged in; nothing is sent.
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
            RequestFailedError: The request failed.
            LoginRequiredError: The client isn't logged in; nothing is sent.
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
            RequestFailedError: The request failed.
            LoginRequiredError: The client isn't logged in; nothing is sent.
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
            RequestFailedError: The request failed.
            LoginRequiredError: The client isn't logged in; nothing is sent.
        """
        return self._run(read_profile(self._state, ADDITIONAL_INFO, SecurityProfile))

    @requires_login
    def get_all_positions(self, *, account_number: str | None = None) -> list[StockPosition]:
        """Read every stock position, zero-quantity ones included, reading every page.

        With no account_number, it covers every account Robinhood returns positions for,
        and with one, that account only.

        Args:
            account_number: The account to read, or ``None`` for every account.

        Returns:
            Every position, in Robinhood's order; ``[]`` when there is none.

        Raises:
            TypeError: ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: ``account_number`` isn't ASCII letters and digits only; nothing is
                sent.
            UnreadableFieldError: A position holds a value its model can't read.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; no partial list is returned.
            RequestFailedError: A page's request failed; no partial list is returned.
            LoginRequiredError: The client isn't logged in; nothing is sent.
        """
        return self._run(read_all_positions(self._state, account_number))

    @requires_login
    def get_open_stock_positions(self, *, account_number: str | None = None) -> list[StockPosition]:
        """Read every open stock position (a non-zero quantity), reading every page.

        With no account_number, it covers every account Robinhood returns positions for,
        and with one, that account only.

        Args:
            account_number: The account to read, or ``None`` for every account.

        Returns:
            Every open position, in Robinhood's order; ``[]`` when there is none.

        Raises:
            TypeError: ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: ``account_number`` isn't ASCII letters and digits only; nothing is
                sent.
            UnreadableFieldError: A position holds a value its model can't read.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; no partial list is returned.
            RequestFailedError: A page's request failed; no partial list is returned.
            LoginRequiredError: The client isn't logged in; nothing is sent.
        """
        return self._run(read_open_positions(self._state, account_number))

    @requires_login
    def get_dividends(self, *, account_number: str | None = None) -> list[Dividend]:
        """Read every dividend, of every state, reading every page.

        With no account_number, it covers the dividends of every account Robinhood returns
        them for, and with one, that account only, told by each dividend's own account.
        Every state is returned; only paid and reinvested dividends count toward a total,
        and nothing is rounded.

        Args:
            account_number: The account to keep, or ``None`` for every account.

        Returns:
            The dividends, in Robinhood's order; ``[]`` when there is none.

        Raises:
            TypeError: ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: ``account_number`` isn't ASCII letters and digits only; nothing is
                sent.
            UnreadableFieldError: A dividend holds a value its model can't read or, with
                ``account_number``, names no account.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; no partial list is returned.
            RequestFailedError: A page's request failed; no partial list is returned.
            LoginRequiredError: The client isn't logged in; nothing is sent.
        """
        return self._run(account_dividends(self._state, account_number))

    @requires_login
    def get_total_dividends(self, *, account_number: str | None = None) -> Decimal:
        """Add up the dividends paid, exactly, reading every page.

        With no account_number, it covers the dividends of every account Robinhood returns
        them for, and with one, that account only. Only paid and reinvested dividends
        count, and nothing is rounded: the total is the exact sum of their amounts.

        Args:
            account_number: The account to total, or ``None`` for every account.

        Returns:
            The exact total; ``Decimal(0)`` when no dividend counts.

        Raises:
            TypeError: ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: ``account_number`` isn't ASCII letters and digits only; nothing is
                sent.
            UnreadableFieldError: A dividend holds a value its model can't read, a paid or
                reinvested one has no amount or, with ``account_number``, one names no
                account.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; no partial list is returned.
            RequestFailedError: A page's request failed; no partial list is returned.
            LoginRequiredError: The client isn't logged in; nothing is sent.
        """
        return self._run(account_dividend_total(self._state, account_number))

    @requires_login
    def get_dividends_by_instrument(
        self, instrument: str, dividend_data: Iterable[Dividend]
    ) -> DividendSummary | None:
        """Compute one stock's dividend figures from the dividends ``get_dividends`` read.

        It sends no request. dividend_rate and total_dividend are the rate and amount of
        the stock's first dividend in dividend_data, whatever its state.
        amount_paid_to_date is the sum of the stock's dividends: only paid and reinvested
        dividends count, and nothing is rounded.

        Args:
            instrument: The stock's instrument URL.
            dividend_data: What ``get_dividends()`` returns.

        Returns:
            The stock's figures; ``None`` when no dividend in ``dividend_data`` is the
            stock's.

        Raises:
            TypeError: ``dividend_data`` isn't an iterable of ``Dividend`` models.
            UnreadableFieldError: A paid or reinvested dividend of the stock has no amount.
            LoginRequiredError: The client isn't logged in.
        """
        return self._run(instrument_summary(instrument, dividend_data))

    @requires_login
    def build_user_profile(self, *, account_number: str | None = None) -> AccountSummary:
        """Summarize one account: its equity, cash and dividend total.

        With no account_number, the call summarizes the account Robinhood marks as the
        default, wherever it is listed, and raises DefaultAccountError when none or several
        are marked. With one, it summarizes that account. Every figure belongs to that one
        account: the account is resolved once, then its portfolio and dividends are read.
        Only paid and reinvested dividends count, and nothing is rounded.

        Args:
            account_number: The account's number, or ``None`` for the default account.

        Returns:
            The account's summary.

        Raises:
            DefaultAccountError: Without ``account_number``, none or several accounts are
                marked as the default; nothing more is sent.
            TypeError: ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: ``account_number`` isn't ASCII letters and digits only; nothing is
                sent.
            UnreadableFieldError: A value can't be read, or a dividend names no account.
            RequestFailedError: A request failed, a 404 for an unknown number included.
            LoginRequiredError: The client isn't logged in; nothing is sent.
        """
        return self._run(account_summary(self._state, account_number))


class AsyncMethods(AsyncCore):
    """The account-record methods on ``AsyncClient``, as coroutines."""

    @requires_login
    async def load_user_profile(self) -> UserProfile:
        """Read the login's user profile, with one request.

        Returns:
            The user profile.

        Raises:
            UnreadableFieldError: The answer isn't an object, or holds a value the model
                can't read.
            RequestFailedError: The request failed.
            LoginRequiredError: The client isn't logged in; nothing is sent.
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
            RequestFailedError: The request failed.
            LoginRequiredError: The client isn't logged in; nothing is sent.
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
            RequestFailedError: The request failed.
            LoginRequiredError: The client isn't logged in; nothing is sent.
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
            RequestFailedError: The request failed.
            LoginRequiredError: The client isn't logged in; nothing is sent.
        """
        return await self._run(read_profile(self._state, ADDITIONAL_INFO, SecurityProfile))

    @requires_login
    async def get_all_positions(self, *, account_number: str | None = None) -> list[StockPosition]:
        """Read every stock position, zero-quantity ones included, reading every page.

        With no account_number, it covers every account Robinhood returns positions for,
        and with one, that account only.

        Args:
            account_number: The account to read, or ``None`` for every account.

        Returns:
            Every position, in Robinhood's order; ``[]`` when there is none.

        Raises:
            TypeError: ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: ``account_number`` isn't ASCII letters and digits only; nothing is
                sent.
            UnreadableFieldError: A position holds a value its model can't read.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; no partial list is returned.
            RequestFailedError: A page's request failed; no partial list is returned.
            LoginRequiredError: The client isn't logged in; nothing is sent.
        """
        return await self._run(read_all_positions(self._state, account_number))

    @requires_login
    async def get_open_stock_positions(
        self, *, account_number: str | None = None
    ) -> list[StockPosition]:
        """Read every open stock position (a non-zero quantity), reading every page.

        With no account_number, it covers every account Robinhood returns positions for,
        and with one, that account only.

        Args:
            account_number: The account to read, or ``None`` for every account.

        Returns:
            Every open position, in Robinhood's order; ``[]`` when there is none.

        Raises:
            TypeError: ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: ``account_number`` isn't ASCII letters and digits only; nothing is
                sent.
            UnreadableFieldError: A position holds a value its model can't read.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; no partial list is returned.
            RequestFailedError: A page's request failed; no partial list is returned.
            LoginRequiredError: The client isn't logged in; nothing is sent.
        """
        return await self._run(read_open_positions(self._state, account_number))

    @requires_login
    async def get_dividends(self, *, account_number: str | None = None) -> list[Dividend]:
        """Read every dividend, of every state, reading every page.

        With no account_number, it covers the dividends of every account Robinhood returns
        them for, and with one, that account only, told by each dividend's own account.
        Every state is returned; only paid and reinvested dividends count toward a total,
        and nothing is rounded.

        Args:
            account_number: The account to keep, or ``None`` for every account.

        Returns:
            The dividends, in Robinhood's order; ``[]`` when there is none.

        Raises:
            TypeError: ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: ``account_number`` isn't ASCII letters and digits only; nothing is
                sent.
            UnreadableFieldError: A dividend holds a value its model can't read or, with
                ``account_number``, names no account.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; no partial list is returned.
            RequestFailedError: A page's request failed; no partial list is returned.
            LoginRequiredError: The client isn't logged in; nothing is sent.
        """
        return await self._run(account_dividends(self._state, account_number))

    @requires_login
    async def get_total_dividends(self, *, account_number: str | None = None) -> Decimal:
        """Add up the dividends paid, exactly, reading every page.

        With no account_number, it covers the dividends of every account Robinhood returns
        them for, and with one, that account only. Only paid and reinvested dividends
        count, and nothing is rounded: the total is the exact sum of their amounts.

        Args:
            account_number: The account to total, or ``None`` for every account.

        Returns:
            The exact total; ``Decimal(0)`` when no dividend counts.

        Raises:
            TypeError: ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: ``account_number`` isn't ASCII letters and digits only; nothing is
                sent.
            UnreadableFieldError: A dividend holds a value its model can't read, a paid or
                reinvested one has no amount or, with ``account_number``, one names no
                account.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; no partial list is returned.
            RequestFailedError: A page's request failed; no partial list is returned.
            LoginRequiredError: The client isn't logged in; nothing is sent.
        """
        return await self._run(account_dividend_total(self._state, account_number))

    @requires_login
    async def get_dividends_by_instrument(
        self, instrument: str, dividend_data: Iterable[Dividend]
    ) -> DividendSummary | None:
        """Compute one stock's dividend figures from the dividends ``get_dividends`` read.

        It sends no request. dividend_rate and total_dividend are the rate and amount of
        the stock's first dividend in dividend_data, whatever its state.
        amount_paid_to_date is the sum of the stock's dividends: only paid and reinvested
        dividends count, and nothing is rounded.

        Args:
            instrument: The stock's instrument URL.
            dividend_data: What ``get_dividends()`` returns.

        Returns:
            The stock's figures; ``None`` when no dividend in ``dividend_data`` is the
            stock's.

        Raises:
            TypeError: ``dividend_data`` isn't an iterable of ``Dividend`` models.
            UnreadableFieldError: A paid or reinvested dividend of the stock has no amount.
            LoginRequiredError: The client isn't logged in.
        """
        return await self._run(instrument_summary(instrument, dividend_data))

    @requires_login
    async def build_user_profile(self, *, account_number: str | None = None) -> AccountSummary:
        """Summarize one account: its equity, cash and dividend total.

        With no account_number, the call summarizes the account Robinhood marks as the
        default, wherever it is listed, and raises DefaultAccountError when none or several
        are marked. With one, it summarizes that account. Every figure belongs to that one
        account: the account is resolved once, then its portfolio and dividends are read.
        Only paid and reinvested dividends count, and nothing is rounded.

        Args:
            account_number: The account's number, or ``None`` for the default account.

        Returns:
            The account's summary.

        Raises:
            DefaultAccountError: Without ``account_number``, none or several accounts are
                marked as the default; nothing more is sent.
            TypeError: ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: ``account_number`` isn't ASCII letters and digits only; nothing is
                sent.
            UnreadableFieldError: A value can't be read, or a dividend names no account.
            RequestFailedError: A request failed, a 404 for an unknown number included.
            LoginRequiredError: The client isn't logged in; nothing is sent.
        """
        return await self._run(account_summary(self._state, account_number))
