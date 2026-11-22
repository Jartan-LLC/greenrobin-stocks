"""The account-record methods of ``Client`` and ``AsyncClient``.

Each is a thin pair over one routine.
"""

from collections.abc import Iterable
from decimal import Decimal

from greenrobin_stocks._accounts._records.day_trades import DayTradeHistory, read_day_trades
from greenrobin_stocks._accounts._records.dividends import (
    Dividend,
    DividendSummary,
    account_dividend_total,
    account_dividends,
    instrument_summary,
)
from greenrobin_stocks._accounts._records.margin_calls import MarginCall, read_margin_calls
from greenrobin_stocks._accounts._records.positions import (
    StockPosition,
    read_all_positions,
    read_open_positions,
)
from greenrobin_stocks._accounts._records.summary import AccountSummary, account_summary
from greenrobin_stocks._accounts._records.tax_lots import (
    ClosedTaxLot,
    SelectedTaxLot,
    TaxLot,
    read_open_lots,
    read_order_lots,
)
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

        With no ``account_number``, it covers every account Robinhood returns positions for,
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

        With no ``account_number``, it covers every account Robinhood returns positions for,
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

        With no ``account_number``, it covers the dividends of every account Robinhood
        returns them for, and with one, that account only, told by each dividend's own
        account: another account's dividend holding a value its model can't read doesn't
        fail the call, but one whose account can't be told does. Every state is returned;
        only paid and reinvested dividends count toward a total, and nothing is rounded.

        Args:
            account_number: The account to keep, or ``None`` for every account.

        Returns:
            The dividends, in Robinhood's order; ``[]`` when there is none. A well-formed
            ``account_number`` that no dividend names, a mistyped one included, also gives
            ``[]``: the number isn't checked against the account listing. It is matched
            exactly, so one in another letter case than Robinhood writes it names no dividend.

        Raises:
            TypeError: ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: ``account_number`` isn't ASCII letters and digits only; nothing is
                sent.
            UnreadableFieldError: A dividend returned holds a value its model can't read
                or, with ``account_number``, any dividend names no account.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; no partial list is returned.
            RequestFailedError: A page's request failed; no partial list is returned.
            LoginRequiredError: The client isn't logged in; nothing is sent.
        """
        return self._run(account_dividends(self._state, account_number))

    @requires_login
    def get_total_dividends(self, *, account_number: str | None = None) -> Decimal:
        """Add up the dividends paid, exactly, reading every page.

        With no ``account_number``, it covers the dividends of every account Robinhood
        returns them for, and with one, that account only. Only paid and reinvested
        dividends count, and nothing is rounded: the total is the exact sum of their
        amounts. With one, another account's dividend holding a value its model can't read
        doesn't fail the call, but one whose account can't be told does.

        Args:
            account_number: The account to total, or ``None`` for every account.

        Returns:
            The exact total; ``Decimal(0)`` when no dividend counts. A well-formed
            ``account_number`` that no dividend names, a mistyped one included, also gives
            ``Decimal(0)``: the number isn't checked against the account listing. It is matched
            exactly, so one in another letter case than Robinhood writes it names no dividend.

        Raises:
            TypeError: ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: ``account_number`` isn't ASCII letters and digits only; nothing is
                sent.
            UnreadableFieldError: A dividend totalled holds a value its model can't read, a
                paid or reinvested one has no amount or, with ``account_number``, any
                dividend names no account.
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

        It sends no request. ``dividend_rate`` and ``total_dividend`` are the rate and
        amount of the stock's first dividend in ``dividend_data``, whatever its state.
        ``amount_paid_to_date`` is the sum of the stock's dividends: only paid and
        reinvested dividends count, and nothing is rounded.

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

        With no ``account_number``, the call summarizes the account Robinhood marks as the
        default, wherever it is listed, and raises ``DefaultAccountError`` when none or
        several are marked. With one, it summarizes that account. Every figure belongs to
        that one account: the account is resolved once, then its portfolio and dividends are
        read. Only paid and reinvested dividends count, and nothing is rounded.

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
            UnreadableFieldError: A value can't be read, the account's record has no number
                or one that isn't ASCII letters and digits, even with ``account_number``
                given (nothing more is sent), or a dividend names no account.
            RequestFailedError: A request failed, a 404 for an unknown number included.
            LoginRequiredError: The client isn't logged in; nothing is sent.
        """
        return self._run(account_summary(self._state, account_number))

    @requires_login
    def get_day_trades(self, *, account_number: str | None = None) -> DayTradeHistory:
        """Read one account's recent day trades, stocks and options apart.

        With no ``account_number``, the call reads the account Robinhood marks as the
        default, wherever it is listed, and raises ``DefaultAccountError`` when none or
        several are marked. With one, it reads that account. The account is resolved once,
        then its day trades are read with one request.

        Args:
            account_number: The account's number, or ``None`` for the default account.

        Returns:
            The account's recent day trades.

        Raises:
            DefaultAccountError: Without ``account_number``, none or several accounts are
                marked as the default; no day-trade request is sent.
            TypeError: ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: ``account_number`` isn't ASCII letters and digits only; nothing is
                sent.
            UnreadableFieldError: A value can't be read, or, without ``account_number``, the
                default account has no number or one that isn't ASCII letters and digits; no
                day-trade request is sent for that.
            RequestFailedError: A request failed, a 404 for an unknown number included.
            LoginRequiredError: The client isn't logged in; nothing is sent.
        """
        return self._run(read_day_trades(self._state, account_number))

    @requires_login
    def get_margin_calls(self, *, symbol: str | None = None) -> list[MarginCall]:
        """Read every margin call, or one stock's, reading every page.

        It covers every account. With a symbol, the symbol is looked up once, and the call
        raises ``UnknownSymbolError`` for an unknown symbol, sending no margin-call request.

        Args:
            symbol: The stock's symbol, or ``None`` for every stock; trimmed and
                upper-cased.

        Returns:
            Every margin call, in Robinhood's order; ``[]`` when there is none.

        Raises:
            UnknownSymbolError: Robinhood doesn't know ``symbol``; no margin-call request
                is sent.
            TypeError: ``symbol`` isn't a ``str``; nothing is sent.
            ValueError: ``symbol`` is empty after trimming; nothing is sent.
            UnreadableFieldError: A margin call isn't an object.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; no partial list is returned.
            RequestFailedError: A request failed; no partial list is returned.
            LoginRequiredError: The client isn't logged in; nothing is sent.
        """
        return self._run(read_margin_calls(self._state, symbol))

    @requires_login
    def get_tax_lots(self, symbol: str, *, account_number: str | None = None) -> list[TaxLot]:
        """Read one stock's open tax lots in one account, reading every page.

        With no ``account_number``, the call reads the account Robinhood marks as the
        default, wherever it is listed, and raises ``DefaultAccountError`` when none or
        several are marked. With one, it reads that account. It sends the stock's latest
        price, which Robinhood requires: written with 2 decimal places at or above $1 and 4
        below, rounded half up. The account is resolved, then the symbol's instrument and
        latest price are read, then the lots.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            account_number: The account's number, or ``None`` for the default account.

        Returns:
            Every open lot, in Robinhood's order; ``[]`` when there is none.

        Raises:
            DefaultAccountError: Without ``account_number``, none or several accounts are
                marked as the default; no tax-lot request is sent.
            UnknownSymbolError: Robinhood doesn't know ``symbol``; no tax-lot request is
                sent.
            IncompleteResponseError: The quote has no price; no tax-lot request is sent.
            TypeError: ``symbol`` or ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: ``symbol`` is empty after trimming, or ``account_number`` isn't
                ASCII letters and digits only; nothing is sent.
            UnreadableFieldError: A lot holds a value its model can't read, or, without
                ``account_number``, the default account has no number or one that isn't ASCII
                letters and digits; no tax-lot request is sent for that.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; no partial list is returned.
            RequestFailedError: A request failed; no partial list is returned.
            LoginRequiredError: The client isn't logged in; nothing is sent.
        """
        return self._run(read_open_lots(self._state, symbol, account_number))

    @requires_login
    def get_selected_tax_lots(
        self, order_id: str, *, account_number: str | None = None
    ) -> list[SelectedTaxLot]:
        r"""Read the tax lots one sell order selected, reading every page.

        With no ``account_number``, the call reads the account Robinhood marks as the
        default, wherever it is listed, and raises ``DefaultAccountError`` when none or
        several are marked. With one, it reads that account.

        Args:
            order_id: The order's id.
            account_number: The account's number, or ``None`` for the default account.

        Returns:
            Every lot the order selected, in Robinhood's order; ``[]`` when there is none.

        Raises:
            DefaultAccountError: Without ``account_number``, none or several accounts are
                marked as the default; no tax-lot request is sent.
            TypeError: ``order_id`` or ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: ``order_id`` is empty, holds ``/``, ``\``, ``?``, ``#``, whitespace or a
                non-printable character, or is ``.`` or ``..``, or ``account_number`` isn't
                ASCII letters and digits only; nothing is sent.
            UnreadableFieldError: A lot holds a value its model can't read, or, without
                ``account_number``, the default account has no number or one that isn't ASCII
                letters and digits; no tax-lot request is sent for that.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; no partial list is returned.
            RequestFailedError: A request failed; no partial list is returned.
            LoginRequiredError: The client isn't logged in; nothing is sent.
        """
        return self._run(read_order_lots(self._state, order_id, account_number, SelectedTaxLot))

    @requires_login
    def get_closed_tax_lots(
        self, order_id: str, *, account_number: str | None = None
    ) -> list[ClosedTaxLot]:
        r"""Read the tax lots one sell order closed, reading every page.

        With no ``account_number``, the call reads the account Robinhood marks as the
        default, wherever it is listed, and raises ``DefaultAccountError`` when none or
        several are marked. With one, it reads that account. Upstream robin_stocks PR 1648
        reports that the closed lots are empty until the order settles. No response from
        this endpoint has been checked yet.

        Args:
            order_id: The order's id.
            account_number: The account's number, or ``None`` for the default account.

        Returns:
            Every lot the order closed, in Robinhood's order; ``[]`` when there is none.

        Raises:
            DefaultAccountError: Without ``account_number``, none or several accounts are
                marked as the default; no tax-lot request is sent.
            TypeError: ``order_id`` or ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: ``order_id`` is empty, holds ``/``, ``\``, ``?``, ``#``, whitespace or a
                non-printable character, or is ``.`` or ``..``, or ``account_number`` isn't
                ASCII letters and digits only; nothing is sent.
            UnreadableFieldError: A lot holds a value its model can't read, or, without
                ``account_number``, the default account has no number or one that isn't ASCII
                letters and digits; no tax-lot request is sent for that.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; no partial list is returned.
            RequestFailedError: A request failed; no partial list is returned.
            LoginRequiredError: The client isn't logged in; nothing is sent.
        """
        return self._run(read_order_lots(self._state, order_id, account_number, ClosedTaxLot))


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

        With no ``account_number``, it covers every account Robinhood returns positions for,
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

        With no ``account_number``, it covers every account Robinhood returns positions for,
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

        With no ``account_number``, it covers the dividends of every account Robinhood
        returns them for, and with one, that account only, told by each dividend's own
        account: another account's dividend holding a value its model can't read doesn't
        fail the call, but one whose account can't be told does. Every state is returned;
        only paid and reinvested dividends count toward a total, and nothing is rounded.

        Args:
            account_number: The account to keep, or ``None`` for every account.

        Returns:
            The dividends, in Robinhood's order; ``[]`` when there is none. A well-formed
            ``account_number`` that no dividend names, a mistyped one included, also gives
            ``[]``: the number isn't checked against the account listing. It is matched
            exactly, so one in another letter case than Robinhood writes it names no dividend.

        Raises:
            TypeError: ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: ``account_number`` isn't ASCII letters and digits only; nothing is
                sent.
            UnreadableFieldError: A dividend returned holds a value its model can't read
                or, with ``account_number``, any dividend names no account.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; no partial list is returned.
            RequestFailedError: A page's request failed; no partial list is returned.
            LoginRequiredError: The client isn't logged in; nothing is sent.
        """
        return await self._run(account_dividends(self._state, account_number))

    @requires_login
    async def get_total_dividends(self, *, account_number: str | None = None) -> Decimal:
        """Add up the dividends paid, exactly, reading every page.

        With no ``account_number``, it covers the dividends of every account Robinhood
        returns them for, and with one, that account only. Only paid and reinvested
        dividends count, and nothing is rounded: the total is the exact sum of their
        amounts. With one, another account's dividend holding a value its model can't read
        doesn't fail the call, but one whose account can't be told does.

        Args:
            account_number: The account to total, or ``None`` for every account.

        Returns:
            The exact total; ``Decimal(0)`` when no dividend counts. A well-formed
            ``account_number`` that no dividend names, a mistyped one included, also gives
            ``Decimal(0)``: the number isn't checked against the account listing. It is matched
            exactly, so one in another letter case than Robinhood writes it names no dividend.

        Raises:
            TypeError: ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: ``account_number`` isn't ASCII letters and digits only; nothing is
                sent.
            UnreadableFieldError: A dividend totalled holds a value its model can't read, a
                paid or reinvested one has no amount or, with ``account_number``, any
                dividend names no account.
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

        It sends no request. ``dividend_rate`` and ``total_dividend`` are the rate and
        amount of the stock's first dividend in ``dividend_data``, whatever its state.
        ``amount_paid_to_date`` is the sum of the stock's dividends: only paid and
        reinvested dividends count, and nothing is rounded.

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

        With no ``account_number``, the call summarizes the account Robinhood marks as the
        default, wherever it is listed, and raises ``DefaultAccountError`` when none or
        several are marked. With one, it summarizes that account. Every figure belongs to
        that one account: the account is resolved once, then its portfolio and dividends are
        read. Only paid and reinvested dividends count, and nothing is rounded.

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
            UnreadableFieldError: A value can't be read, the account's record has no number
                or one that isn't ASCII letters and digits, even with ``account_number``
                given (nothing more is sent), or a dividend names no account.
            RequestFailedError: A request failed, a 404 for an unknown number included.
            LoginRequiredError: The client isn't logged in; nothing is sent.
        """
        return await self._run(account_summary(self._state, account_number))

    @requires_login
    async def get_day_trades(self, *, account_number: str | None = None) -> DayTradeHistory:
        """Read one account's recent day trades, stocks and options apart.

        With no ``account_number``, the call reads the account Robinhood marks as the
        default, wherever it is listed, and raises ``DefaultAccountError`` when none or
        several are marked. With one, it reads that account. The account is resolved once,
        then its day trades are read with one request.

        Args:
            account_number: The account's number, or ``None`` for the default account.

        Returns:
            The account's recent day trades.

        Raises:
            DefaultAccountError: Without ``account_number``, none or several accounts are
                marked as the default; no day-trade request is sent.
            TypeError: ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: ``account_number`` isn't ASCII letters and digits only; nothing is
                sent.
            UnreadableFieldError: A value can't be read, or, without ``account_number``, the
                default account has no number or one that isn't ASCII letters and digits; no
                day-trade request is sent for that.
            RequestFailedError: A request failed, a 404 for an unknown number included.
            LoginRequiredError: The client isn't logged in; nothing is sent.
        """
        return await self._run(read_day_trades(self._state, account_number))

    @requires_login
    async def get_margin_calls(self, *, symbol: str | None = None) -> list[MarginCall]:
        """Read every margin call, or one stock's, reading every page.

        It covers every account. With a symbol, the symbol is looked up once, and the call
        raises ``UnknownSymbolError`` for an unknown symbol, sending no margin-call request.

        Args:
            symbol: The stock's symbol, or ``None`` for every stock; trimmed and
                upper-cased.

        Returns:
            Every margin call, in Robinhood's order; ``[]`` when there is none.

        Raises:
            UnknownSymbolError: Robinhood doesn't know ``symbol``; no margin-call request
                is sent.
            TypeError: ``symbol`` isn't a ``str``; nothing is sent.
            ValueError: ``symbol`` is empty after trimming; nothing is sent.
            UnreadableFieldError: A margin call isn't an object.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; no partial list is returned.
            RequestFailedError: A request failed; no partial list is returned.
            LoginRequiredError: The client isn't logged in; nothing is sent.
        """
        return await self._run(read_margin_calls(self._state, symbol))

    @requires_login
    async def get_tax_lots(self, symbol: str, *, account_number: str | None = None) -> list[TaxLot]:
        """Read one stock's open tax lots in one account, reading every page.

        With no ``account_number``, the call reads the account Robinhood marks as the
        default, wherever it is listed, and raises ``DefaultAccountError`` when none or
        several are marked. With one, it reads that account. It sends the stock's latest
        price, which Robinhood requires: written with 2 decimal places at or above $1 and 4
        below, rounded half up. The account is resolved, then the symbol's instrument and
        latest price are read, then the lots.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            account_number: The account's number, or ``None`` for the default account.

        Returns:
            Every open lot, in Robinhood's order; ``[]`` when there is none.

        Raises:
            DefaultAccountError: Without ``account_number``, none or several accounts are
                marked as the default; no tax-lot request is sent.
            UnknownSymbolError: Robinhood doesn't know ``symbol``; no tax-lot request is
                sent.
            IncompleteResponseError: The quote has no price; no tax-lot request is sent.
            TypeError: ``symbol`` or ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: ``symbol`` is empty after trimming, or ``account_number`` isn't
                ASCII letters and digits only; nothing is sent.
            UnreadableFieldError: A lot holds a value its model can't read, or, without
                ``account_number``, the default account has no number or one that isn't ASCII
                letters and digits; no tax-lot request is sent for that.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; no partial list is returned.
            RequestFailedError: A request failed; no partial list is returned.
            LoginRequiredError: The client isn't logged in; nothing is sent.
        """
        return await self._run(read_open_lots(self._state, symbol, account_number))

    @requires_login
    async def get_selected_tax_lots(
        self, order_id: str, *, account_number: str | None = None
    ) -> list[SelectedTaxLot]:
        r"""Read the tax lots one sell order selected, reading every page.

        With no ``account_number``, the call reads the account Robinhood marks as the
        default, wherever it is listed, and raises ``DefaultAccountError`` when none or
        several are marked. With one, it reads that account.

        Args:
            order_id: The order's id.
            account_number: The account's number, or ``None`` for the default account.

        Returns:
            Every lot the order selected, in Robinhood's order; ``[]`` when there is none.

        Raises:
            DefaultAccountError: Without ``account_number``, none or several accounts are
                marked as the default; no tax-lot request is sent.
            TypeError: ``order_id`` or ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: ``order_id`` is empty, holds ``/``, ``\``, ``?``, ``#``, whitespace or a
                non-printable character, or is ``.`` or ``..``, or ``account_number`` isn't
                ASCII letters and digits only; nothing is sent.
            UnreadableFieldError: A lot holds a value its model can't read, or, without
                ``account_number``, the default account has no number or one that isn't ASCII
                letters and digits; no tax-lot request is sent for that.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; no partial list is returned.
            RequestFailedError: A request failed; no partial list is returned.
            LoginRequiredError: The client isn't logged in; nothing is sent.
        """
        return await self._run(
            read_order_lots(self._state, order_id, account_number, SelectedTaxLot)
        )

    @requires_login
    async def get_closed_tax_lots(
        self, order_id: str, *, account_number: str | None = None
    ) -> list[ClosedTaxLot]:
        r"""Read the tax lots one sell order closed, reading every page.

        With no ``account_number``, the call reads the account Robinhood marks as the
        default, wherever it is listed, and raises ``DefaultAccountError`` when none or
        several are marked. With one, it reads that account. Upstream robin_stocks PR 1648
        reports that the closed lots are empty until the order settles. No response from
        this endpoint has been checked yet.

        Args:
            order_id: The order's id.
            account_number: The account's number, or ``None`` for the default account.

        Returns:
            Every lot the order closed, in Robinhood's order; ``[]`` when there is none.

        Raises:
            DefaultAccountError: Without ``account_number``, none or several accounts are
                marked as the default; no tax-lot request is sent.
            TypeError: ``order_id`` or ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: ``order_id`` is empty, holds ``/``, ``\``, ``?``, ``#``, whitespace or a
                non-printable character, or is ``.`` or ``..``, or ``account_number`` isn't
                ASCII letters and digits only; nothing is sent.
            UnreadableFieldError: A lot holds a value its model can't read, or, without
                ``account_number``, the default account has no number or one that isn't ASCII
                letters and digits; no tax-lot request is sent for that.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; no partial list is returned.
            RequestFailedError: A request failed; no partial list is returned.
            LoginRequiredError: The client isn't logged in; nothing is sent.
        """
        return await self._run(read_order_lots(self._state, order_id, account_number, ClosedTaxLot))
