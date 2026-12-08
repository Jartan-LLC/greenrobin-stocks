"""The account-record methods of ``Client`` and ``AsyncClient``.

Each is a thin pair over one routine.
"""

from collections.abc import Iterable, Sequence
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

    @requires_login
    def get_all_positions(
        self, *, account_number: str | Sequence[str] | None = None
    ) -> list[StockPosition]:
        """Read the default account's stock positions, or those of the account or accounts given.

        Zero-quantity positions are included, and every page is read.

        Args:
            account_number: The account or accounts to read (a ``str``, or a sequence of ``str``);
                ``None`` reads the default account.

        Returns:
            Every position, in the order of the accounts given, each account's records in
            Robinhood's order; ``[]`` when there is none.

        Raises:
            TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; a set or a
                generator raises it too.
            ValueError: A number in ``account_number`` isn't ASCII letters and digits, the sequence
                is empty, or a number isn't one the listing holds, or matches two listed numbers
                only when letter case is ignored; a sequence's entry is named ``account_number[i]``.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            UnreadableFieldError: A position holds a value its model can't read; or a listed
                entry isn't a JSON object, or, without ``account_number``, has an
                ``is_default`` that can't be read, or, given ``account_number``, has an
                ``account_number`` that isn't a string; or, without ``account_number``, the
                default account has no number or one that isn't ASCII letters and digits.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; or a position is of an account not asked for, or names
                none.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
        """
        return self._run(read_all_positions(self._state, account_number))

    @requires_login
    def get_open_stock_positions(
        self, *, account_number: str | Sequence[str] | None = None
    ) -> list[StockPosition]:
        """Read the default account's open stock positions, or those of the account or accounts given.

        An open position has a non-zero quantity. Every page is read.

        Args:
            account_number: The account or accounts to read (a ``str``, or a sequence of ``str``);
                ``None`` reads the default account.

        Returns:
            Every open position, in the order of the accounts given, each account's records
            in Robinhood's order; ``[]`` when there is none.

        Raises:
            TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; a set or a
                generator raises it too.
            ValueError: A number in ``account_number`` isn't ASCII letters and digits, the sequence
                is empty, or a number isn't one the listing holds, or matches two listed numbers
                only when letter case is ignored; a sequence's entry is named ``account_number[i]``.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            UnreadableFieldError: A position holds a value its model can't read; or a listed
                entry isn't a JSON object, or, without ``account_number``, has an
                ``is_default`` that can't be read, or, given ``account_number``, has an
                ``account_number`` that isn't a string; or, without ``account_number``, the
                default account has no number or one that isn't ASCII letters and digits.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; or a position is of an account not asked for, or names
                none.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
        """
        return self._run(read_open_positions(self._state, account_number))

    @requires_login
    def get_dividends(self, *, account_number: str | Sequence[str] | None = None) -> list[Dividend]:
        """Read the default account's dividends, or those of the account or accounts given.

        Dividends of every state are read, and every page.

        Args:
            account_number: The account or accounts to read (a ``str``, or a sequence of ``str``);
                ``None`` reads the default account.

        Returns:
            The dividends, in the order of the accounts given, each account's records in
            Robinhood's order; ``[]`` when there is none.

        Raises:
            TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; a set or a
                generator raises it too.
            ValueError: A number in ``account_number`` isn't ASCII letters and digits, the sequence
                is empty, or a number isn't one the listing holds, or matches two listed numbers
                only when letter case is ignored; a sequence's entry is named ``account_number[i]``.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            UnreadableFieldError: A dividend returned holds a value its model can't read, a
                dividend isn't a JSON object or its ``account`` isn't text, or a dividend
                names no account; or a listed entry isn't a JSON object, or, without
                ``account_number``, has an ``is_default`` that can't be read, or, given
                ``account_number``, has an ``account_number`` that isn't a string; or, without
                ``account_number``, the default account has no number or one that isn't ASCII
                letters and digits.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; or a dividend is of an account not asked for.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
        """
        return self._run(account_dividends(self._state, account_number))

    @requires_login
    def get_total_dividends(self, *, account_number: str | Sequence[str] | None = None) -> Decimal:
        """Add up the paid and reinvested dividends, exactly, reading every page.

        It totals the default account's dividends, or those of the account or accounts given.
        Other states, such as ``"pending"``, don't count, and nothing is rounded.

        Args:
            account_number: The account or accounts to read (a ``str``, or a sequence of ``str``);
                ``None`` reads the default account.

        Returns:
            The exact total; ``Decimal(0)`` when no dividend counts.

        Raises:
            TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; a set or a
                generator raises it too.
            ValueError: A number in ``account_number`` isn't ASCII letters and digits, the sequence
                is empty, or a number isn't one the listing holds, or matches two listed numbers
                only when letter case is ignored; a sequence's entry is named ``account_number[i]``.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            UnreadableFieldError: A dividend totalled holds a value its model can't read, a
                paid or reinvested one has no amount, a dividend isn't a JSON object or its
                ``account`` isn't text, or a dividend names no account; or a listed entry
                isn't a JSON object, or, without ``account_number``, has an ``is_default``
                that can't be read, or, given ``account_number``, has an ``account_number``
                that isn't a string; or, without ``account_number``, the default account has
                no number or one that isn't ASCII letters and digits.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; or a dividend is of an account not asked for.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
        """
        return self._run(account_dividend_total(self._state, account_number))

    @requires_login
    def get_dividends_by_instrument(
        self, instrument: str, dividend_data: Iterable[Dividend]
    ) -> DividendSummary | None:
        """Compute one stock's dividend figures from the dividends ``get_dividends`` read.

        It sends no request. ``DividendSummary`` says how each figure is computed.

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

        Args:
            account_number: The account's number, or ``None`` for the default account.

        Returns:
            The account's summary; ``AccountSummary`` says where each figure comes from.

        Raises:
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            TypeError: ``account_number`` isn't a ``str``.
            ValueError: ``account_number`` isn't ASCII letters and digits only, isn't one of
                the listed accounts, or matches two of them only when letter case is ignored.
            UnreadableFieldError: A value can't be read, a dividend isn't a JSON object or its
                ``account`` isn't text, a dividend names no account, or a paid or reinvested
                dividend has no amount; or a listed entry isn't a JSON object, or, without
                ``account_number``, has an ``is_default`` that can't be read, or, given
                ``account_number``, has an ``account_number`` that isn't a string; or, without
                ``account_number``, the default account has no number or one that isn't ASCII
                letters and digits; or the account's entry holds a value its model can't read.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts, or a dividend is of another account.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
        """
        return self._run(account_summary(self._state, account_number))

    @requires_login
    def get_day_trades(self, *, account_number: str | None = None) -> DayTradeHistory:
        """Read one account's recent day trades, stocks and options apart.

        Args:
            account_number: The account's number, or ``None`` for the default account.

        Returns:
            The account's recent day trades.

        Raises:
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            TypeError: ``account_number`` isn't a ``str``.
            ValueError: ``account_number`` isn't ASCII letters and digits only, isn't one of
                the listed accounts, or matches two of them only when letter case is ignored.
            UnreadableFieldError: The day-trade record holds a value its model can't read; or a
                listed entry isn't a JSON object, or, without ``account_number``, has an
                ``is_default`` that can't be read, or, given ``account_number``, has an
                ``account_number`` that isn't a string; or, without ``account_number``, the
                default account has no number or one that isn't ASCII letters and digits.
            UnexpectedResponseError: A page of the account listing isn't a page of results,
                or links off Robinhood's hosts.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
        """
        return self._run(read_day_trades(self._state, account_number))

    @requires_login
    def get_margin_calls(self, *, symbol: str | None = None) -> list[MarginCall]:
        """Read every margin call, or one stock's, reading every page.

        Args:
            symbol: The stock's symbol, or ``None`` for every stock; trimmed and
                upper-cased.

        Returns:
            Every margin call, in Robinhood's order; ``[]`` when there is none.

        Raises:
            UnknownSymbolError: Robinhood doesn't know ``symbol``.
            IncompleteResponseError: The symbol's instrument has no id.
            TypeError: ``symbol`` isn't a ``str``.
            ValueError: ``symbol`` is empty after trimming or holds a comma.
            UnreadableFieldError: A margin call isn't an object.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; or the instrument lookup's answer has no ``results`` list,
                more than one instrument, or a result that isn't an object.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
        """
        return self._run(read_margin_calls(self._state, symbol))

    @requires_login
    def get_tax_lots(
        self, symbol: str, *, account_number: str | Sequence[str] | None = None
    ) -> list[TaxLot]:
        """Read one stock's open tax lots in the default account, or the account or accounts given.

        It reads the account listing, then the stock's instrument, once, then every page of each
        account's lots.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            account_number: The account or accounts to read (a ``str``, or a sequence of ``str``);
                ``None`` reads the default account.

        Returns:
            Every open lot, in the order of the accounts given, each account's records in
            Robinhood's order; ``[]`` when there is none.

        Raises:
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            UnknownSymbolError: Robinhood doesn't know ``symbol``.
            IncompleteResponseError: The instrument has no id.
            TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; a set or a
                generator raises it too. Also when ``symbol`` isn't a ``str``.
            ValueError: A number in ``account_number`` isn't ASCII letters and digits, the sequence
                is empty, or a number isn't one the listing holds, or matches two listed numbers
                only when letter case is ignored; a sequence's entry is named ``account_number[i]``.
                Also when ``symbol`` is empty after trimming or holds a comma.
            UnreadableFieldError: A lot holds a value its model can't read; or a listed entry
                isn't a JSON object, or, without ``account_number``, has an ``is_default``
                that can't be read, or, given ``account_number``, has an ``account_number``
                that isn't a string; or, without ``account_number``, the default account has
                no number or one that isn't ASCII letters and digits.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; or the instrument lookup's answer has no ``results`` list,
                more than one instrument, or a result that isn't an object; or a lot is of an
                account not asked for, or names none.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
        """
        return self._run(read_open_lots(self._state, symbol, account_number))

    @requires_login
    def get_selected_tax_lots(
        self, order_id: str, *, account_number: str | None = None
    ) -> list[SelectedTaxLot]:
        """Read the tax lots one sell order selected, reading every page.

        Robinhood refuses it for an order whose lots weren't chosen: a ``StockOrder`` whose
        ``.raw["tax_lot_selection_type"]`` is ``"fifo"`` or ``None``.

        Args:
            order_id: The order's id.
            account_number: The account's number, or ``None`` for the default account.

        Returns:
            Every lot the order selected, in Robinhood's order; ``[]`` when there is none.

        Raises:
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            TypeError: ``order_id`` or ``account_number`` isn't a ``str``.
            ValueError: ``order_id`` is empty or holds a character other than an ASCII
                letter, a digit or ``-``, or ``account_number`` isn't ASCII letters and
                digits only, isn't one of the listed accounts, or matches two of them only
                when letter case is ignored.
            UnreadableFieldError: A lot holds a value its model can't read; or a listed entry
                isn't a JSON object, or, without ``account_number``, has an ``is_default`` that
                can't be read, or, given ``account_number``, has an ``account_number`` that
                isn't a string; or, without ``account_number``, the default account has no
                number or one that isn't ASCII letters and digits.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts.
            RequestFailedError: A request failed.
            RequestRefusedError: The order's lots were chosen first-in-first-out or not at
                all, which Robinhood refuses with status 400.
            LoginRequiredError: The client isn't logged in.
        """
        return self._run(read_order_lots(self._state, order_id, account_number, SelectedTaxLot))

    @requires_login
    def get_closed_tax_lots(
        self, order_id: str, *, account_number: str | None = None
    ) -> list[ClosedTaxLot]:
        """Read the tax lots one sell order closed, reading every page.

        Upstream robin_stocks PR 1648 reports that the closed lots are empty until the order
        settles, so a read before then may return ``[]``.

        Robinhood refuses it for an order whose lots weren't chosen: a ``StockOrder`` whose
        ``.raw["tax_lot_selection_type"]`` is ``"fifo"`` or ``None``.

        Args:
            order_id: The order's id.
            account_number: The account's number, or ``None`` for the default account.

        Returns:
            Every lot the order closed, in Robinhood's order; ``[]`` when there is none.

        Raises:
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            TypeError: ``order_id`` or ``account_number`` isn't a ``str``.
            ValueError: ``order_id`` is empty or holds a character other than an ASCII
                letter, a digit or ``-``, or ``account_number`` isn't ASCII letters and
                digits only, isn't one of the listed accounts, or matches two of them only
                when letter case is ignored.
            UnreadableFieldError: A lot holds a value its model can't read; or a listed entry
                isn't a JSON object, or, without ``account_number``, has an ``is_default`` that
                can't be read, or, given ``account_number``, has an ``account_number`` that
                isn't a string; or, without ``account_number``, the default account has no
                number or one that isn't ASCII letters and digits.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts.
            RequestFailedError: A request failed.
            RequestRefusedError: The order's lots were chosen first-in-first-out or not at
                all, which Robinhood refuses with status 400.
            LoginRequiredError: The client isn't logged in.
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

    @requires_login
    async def get_all_positions(
        self, *, account_number: str | Sequence[str] | None = None
    ) -> list[StockPosition]:
        """Read the default account's stock positions, or those of the account or accounts given.

        Zero-quantity positions are included, and every page is read.

        Args:
            account_number: The account or accounts to read (a ``str``, or a sequence of ``str``);
                ``None`` reads the default account.

        Returns:
            Every position, in the order of the accounts given, each account's records in
            Robinhood's order; ``[]`` when there is none.

        Raises:
            TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; a set or a
                generator raises it too.
            ValueError: A number in ``account_number`` isn't ASCII letters and digits, the sequence
                is empty, or a number isn't one the listing holds, or matches two listed numbers
                only when letter case is ignored; a sequence's entry is named ``account_number[i]``.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            UnreadableFieldError: A position holds a value its model can't read; or a listed
                entry isn't a JSON object, or, without ``account_number``, has an
                ``is_default`` that can't be read, or, given ``account_number``, has an
                ``account_number`` that isn't a string; or, without ``account_number``, the
                default account has no number or one that isn't ASCII letters and digits.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; or a position is of an account not asked for, or names
                none.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
        """
        return await self._run(read_all_positions(self._state, account_number))

    @requires_login
    async def get_open_stock_positions(
        self, *, account_number: str | Sequence[str] | None = None
    ) -> list[StockPosition]:
        """Read the default account's open stock positions, or those of the account or accounts given.

        An open position has a non-zero quantity. Every page is read.

        Args:
            account_number: The account or accounts to read (a ``str``, or a sequence of ``str``);
                ``None`` reads the default account.

        Returns:
            Every open position, in the order of the accounts given, each account's records
            in Robinhood's order; ``[]`` when there is none.

        Raises:
            TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; a set or a
                generator raises it too.
            ValueError: A number in ``account_number`` isn't ASCII letters and digits, the sequence
                is empty, or a number isn't one the listing holds, or matches two listed numbers
                only when letter case is ignored; a sequence's entry is named ``account_number[i]``.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            UnreadableFieldError: A position holds a value its model can't read; or a listed
                entry isn't a JSON object, or, without ``account_number``, has an
                ``is_default`` that can't be read, or, given ``account_number``, has an
                ``account_number`` that isn't a string; or, without ``account_number``, the
                default account has no number or one that isn't ASCII letters and digits.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; or a position is of an account not asked for, or names
                none.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
        """
        return await self._run(read_open_positions(self._state, account_number))

    @requires_login
    async def get_dividends(
        self, *, account_number: str | Sequence[str] | None = None
    ) -> list[Dividend]:
        """Read the default account's dividends, or those of the account or accounts given.

        Dividends of every state are read, and every page.

        Args:
            account_number: The account or accounts to read (a ``str``, or a sequence of ``str``);
                ``None`` reads the default account.

        Returns:
            The dividends, in the order of the accounts given, each account's records in
            Robinhood's order; ``[]`` when there is none.

        Raises:
            TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; a set or a
                generator raises it too.
            ValueError: A number in ``account_number`` isn't ASCII letters and digits, the sequence
                is empty, or a number isn't one the listing holds, or matches two listed numbers
                only when letter case is ignored; a sequence's entry is named ``account_number[i]``.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            UnreadableFieldError: A dividend returned holds a value its model can't read, a
                dividend isn't a JSON object or its ``account`` isn't text, or a dividend
                names no account; or a listed entry isn't a JSON object, or, without
                ``account_number``, has an ``is_default`` that can't be read, or, given
                ``account_number``, has an ``account_number`` that isn't a string; or, without
                ``account_number``, the default account has no number or one that isn't ASCII
                letters and digits.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; or a dividend is of an account not asked for.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
        """
        return await self._run(account_dividends(self._state, account_number))

    @requires_login
    async def get_total_dividends(
        self, *, account_number: str | Sequence[str] | None = None
    ) -> Decimal:
        """Add up the paid and reinvested dividends, exactly, reading every page.

        It totals the default account's dividends, or those of the account or accounts given.
        Other states, such as ``"pending"``, don't count, and nothing is rounded.

        Args:
            account_number: The account or accounts to read (a ``str``, or a sequence of ``str``);
                ``None`` reads the default account.

        Returns:
            The exact total; ``Decimal(0)`` when no dividend counts.

        Raises:
            TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; a set or a
                generator raises it too.
            ValueError: A number in ``account_number`` isn't ASCII letters and digits, the sequence
                is empty, or a number isn't one the listing holds, or matches two listed numbers
                only when letter case is ignored; a sequence's entry is named ``account_number[i]``.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            UnreadableFieldError: A dividend totalled holds a value its model can't read, a
                paid or reinvested one has no amount, a dividend isn't a JSON object or its
                ``account`` isn't text, or a dividend names no account; or a listed entry
                isn't a JSON object, or, without ``account_number``, has an ``is_default``
                that can't be read, or, given ``account_number``, has an ``account_number``
                that isn't a string; or, without ``account_number``, the default account has
                no number or one that isn't ASCII letters and digits.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; or a dividend is of an account not asked for.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
        """
        return await self._run(account_dividend_total(self._state, account_number))

    @requires_login
    async def get_dividends_by_instrument(
        self, instrument: str, dividend_data: Iterable[Dividend]
    ) -> DividendSummary | None:
        """Compute one stock's dividend figures from the dividends ``get_dividends`` read.

        It sends no request. ``DividendSummary`` says how each figure is computed.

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

        Args:
            account_number: The account's number, or ``None`` for the default account.

        Returns:
            The account's summary; ``AccountSummary`` says where each figure comes from.

        Raises:
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            TypeError: ``account_number`` isn't a ``str``.
            ValueError: ``account_number`` isn't ASCII letters and digits only, isn't one of
                the listed accounts, or matches two of them only when letter case is ignored.
            UnreadableFieldError: A value can't be read, a dividend isn't a JSON object or its
                ``account`` isn't text, a dividend names no account, or a paid or reinvested
                dividend has no amount; or a listed entry isn't a JSON object, or, without
                ``account_number``, has an ``is_default`` that can't be read, or, given
                ``account_number``, has an ``account_number`` that isn't a string; or, without
                ``account_number``, the default account has no number or one that isn't ASCII
                letters and digits; or the account's entry holds a value its model can't read.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts, or a dividend is of another account.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
        """
        return await self._run(account_summary(self._state, account_number))

    @requires_login
    async def get_day_trades(self, *, account_number: str | None = None) -> DayTradeHistory:
        """Read one account's recent day trades, stocks and options apart.

        Args:
            account_number: The account's number, or ``None`` for the default account.

        Returns:
            The account's recent day trades.

        Raises:
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            TypeError: ``account_number`` isn't a ``str``.
            ValueError: ``account_number`` isn't ASCII letters and digits only, isn't one of
                the listed accounts, or matches two of them only when letter case is ignored.
            UnreadableFieldError: The day-trade record holds a value its model can't read; or a
                listed entry isn't a JSON object, or, without ``account_number``, has an
                ``is_default`` that can't be read, or, given ``account_number``, has an
                ``account_number`` that isn't a string; or, without ``account_number``, the
                default account has no number or one that isn't ASCII letters and digits.
            UnexpectedResponseError: A page of the account listing isn't a page of results,
                or links off Robinhood's hosts.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
        """
        return await self._run(read_day_trades(self._state, account_number))

    @requires_login
    async def get_margin_calls(self, *, symbol: str | None = None) -> list[MarginCall]:
        """Read every margin call, or one stock's, reading every page.

        Args:
            symbol: The stock's symbol, or ``None`` for every stock; trimmed and
                upper-cased.

        Returns:
            Every margin call, in Robinhood's order; ``[]`` when there is none.

        Raises:
            UnknownSymbolError: Robinhood doesn't know ``symbol``.
            IncompleteResponseError: The symbol's instrument has no id.
            TypeError: ``symbol`` isn't a ``str``.
            ValueError: ``symbol`` is empty after trimming or holds a comma.
            UnreadableFieldError: A margin call isn't an object.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; or the instrument lookup's answer has no ``results`` list,
                more than one instrument, or a result that isn't an object.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
        """
        return await self._run(read_margin_calls(self._state, symbol))

    @requires_login
    async def get_tax_lots(
        self, symbol: str, *, account_number: str | Sequence[str] | None = None
    ) -> list[TaxLot]:
        """Read one stock's open tax lots in the default account, or the account or accounts given.

        It reads the account listing, then the stock's instrument, once, then every page of each
        account's lots.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            account_number: The account or accounts to read (a ``str``, or a sequence of ``str``);
                ``None`` reads the default account.

        Returns:
            Every open lot, in the order of the accounts given, each account's records in
            Robinhood's order; ``[]`` when there is none.

        Raises:
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            UnknownSymbolError: Robinhood doesn't know ``symbol``.
            IncompleteResponseError: The instrument has no id.
            TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; a set or a
                generator raises it too. Also when ``symbol`` isn't a ``str``.
            ValueError: A number in ``account_number`` isn't ASCII letters and digits, the sequence
                is empty, or a number isn't one the listing holds, or matches two listed numbers
                only when letter case is ignored; a sequence's entry is named ``account_number[i]``.
                Also when ``symbol`` is empty after trimming or holds a comma.
            UnreadableFieldError: A lot holds a value its model can't read; or a listed entry
                isn't a JSON object, or, without ``account_number``, has an ``is_default``
                that can't be read, or, given ``account_number``, has an ``account_number``
                that isn't a string; or, without ``account_number``, the default account has
                no number or one that isn't ASCII letters and digits.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; or the instrument lookup's answer has no ``results`` list,
                more than one instrument, or a result that isn't an object; or a lot is of an
                account not asked for, or names none.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
        """
        return await self._run(read_open_lots(self._state, symbol, account_number))

    @requires_login
    async def get_selected_tax_lots(
        self, order_id: str, *, account_number: str | None = None
    ) -> list[SelectedTaxLot]:
        """Read the tax lots one sell order selected, reading every page.

        Robinhood refuses it for an order whose lots weren't chosen: a ``StockOrder`` whose
        ``.raw["tax_lot_selection_type"]`` is ``"fifo"`` or ``None``.

        Args:
            order_id: The order's id.
            account_number: The account's number, or ``None`` for the default account.

        Returns:
            Every lot the order selected, in Robinhood's order; ``[]`` when there is none.

        Raises:
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            TypeError: ``order_id`` or ``account_number`` isn't a ``str``.
            ValueError: ``order_id`` is empty or holds a character other than an ASCII
                letter, a digit or ``-``, or ``account_number`` isn't ASCII letters and
                digits only, isn't one of the listed accounts, or matches two of them only
                when letter case is ignored.
            UnreadableFieldError: A lot holds a value its model can't read; or a listed entry
                isn't a JSON object, or, without ``account_number``, has an ``is_default`` that
                can't be read, or, given ``account_number``, has an ``account_number`` that
                isn't a string; or, without ``account_number``, the default account has no
                number or one that isn't ASCII letters and digits.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts.
            RequestFailedError: A request failed.
            RequestRefusedError: The order's lots were chosen first-in-first-out or not at
                all, which Robinhood refuses with status 400.
            LoginRequiredError: The client isn't logged in.
        """
        return await self._run(
            read_order_lots(self._state, order_id, account_number, SelectedTaxLot)
        )

    @requires_login
    async def get_closed_tax_lots(
        self, order_id: str, *, account_number: str | None = None
    ) -> list[ClosedTaxLot]:
        """Read the tax lots one sell order closed, reading every page.

        Upstream robin_stocks PR 1648 reports that the closed lots are empty until the order
        settles, so a read before then may return ``[]``.

        Robinhood refuses it for an order whose lots weren't chosen: a ``StockOrder`` whose
        ``.raw["tax_lot_selection_type"]`` is ``"fifo"`` or ``None``.

        Args:
            order_id: The order's id.
            account_number: The account's number, or ``None`` for the default account.

        Returns:
            Every lot the order closed, in Robinhood's order; ``[]`` when there is none.

        Raises:
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            TypeError: ``order_id`` or ``account_number`` isn't a ``str``.
            ValueError: ``order_id`` is empty or holds a character other than an ASCII
                letter, a digit or ``-``, or ``account_number`` isn't ASCII letters and
                digits only, isn't one of the listed accounts, or matches two of them only
                when letter case is ignored.
            UnreadableFieldError: A lot holds a value its model can't read; or a listed entry
                isn't a JSON object, or, without ``account_number``, has an ``is_default`` that
                can't be read, or, given ``account_number``, has an ``account_number`` that
                isn't a string; or, without ``account_number``, the default account has no
                number or one that isn't ASCII letters and digits.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts.
            RequestFailedError: A request failed.
            RequestRefusedError: The order's lots were chosen first-in-first-out or not at
                all, which Robinhood refuses with status 400.
            LoginRequiredError: The client isn't logged in.
        """
        return await self._run(read_order_lots(self._state, order_id, account_number, ClosedTaxLot))
