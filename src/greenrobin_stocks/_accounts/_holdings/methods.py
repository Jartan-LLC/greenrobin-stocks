"""The holdings methods of ``Client`` and ``AsyncClient``, each a thin pair over one routine."""

from greenrobin_stocks._accounts._holdings.models import StockHolding
from greenrobin_stocks._accounts._holdings.routines import (
    holdings_of_account,
    holdings_of_every_account,
)
from greenrobin_stocks._core import AsyncCore, SyncCore, requires_login


class SyncMethods(SyncCore):
    """The holdings methods on ``Client``."""

    @requires_login
    def build_holdings(
        self, *, account_number: str | None = None, with_dividends: bool = False
    ) -> dict[str, StockHolding]:
        """Build one account's holdings, each measured against that account's portfolio and cash.

        It sends a few requests, more past a page or a batch.

        An inactive holding has no ``price``, ``equity``, ``equity_change``, ``percent_change``,
        ``intraday_percent_change``, ``percentage`` or ``pe_ratio``, and neither has one with no
        symbol or one whose quote names another instrument, as when another stock takes a
        delisted stock's ticker. A holding whose quote has no trade price or no instrument id, or
        whose quote Robinhood reports unknown, lacks the same values but ``pe_ratio``.
        ``percentage`` is absent from every holding of an account whose ``cash``,
        ``uncleared_deposits`` or portfolio ``equity`` is absent, or whose total equity less cash
        is ``0``. ``percent_change`` is absent from a holding whose ``average_buy_price`` is
        ``0``, and ``intraday_percent_change`` from one whose average price paid today is ``0``.
        Sums, differences and products are exact; ``percent_change``, ``intraday_percent_change``
        and ``percentage`` are rounded to 28 significant digits.

        Args:
            account_number: The account's number, or ``None`` for the default account.
            with_dividends: Whether to read the account's dividends, for each holding's
                ``dividend_rate``, ``first_dividend_amount`` and ``amount_paid_to_date``.

        Returns:
            The holdings keyed by symbol, in position order, one per open position; a holding
            with no symbol, or whose symbol an earlier holding has, is keyed by its instrument
            id. ``{}`` when the account holds no open position.

        Raises:
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            TypeError: ``account_number`` isn't a ``str``, or ``with_dividends`` isn't a
                ``bool`` (``0`` and ``1`` included); nothing is sent.
            ValueError: ``account_number`` isn't ASCII letters and digits only, isn't one of
                the listed accounts, or matches two of them only when letter case is ignored.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts; or an answer doesn't match what was asked one to one, or two of the
                account's open positions name one instrument, or a position or the portfolio is of
                another account, or names none; or, with ``with_dividends=True``, a dividend is of
                another account, or names none.
            RequestFailedError: A request failed.
            UnreadableFieldError: A value can't be read, a position has no instrument id, or two
                holdings would be keyed alike; or a listed entry isn't a JSON object, or,
                without ``account_number``, has an ``is_default`` other than ``true``,
                ``false``, ``null`` or ``""``, or, given ``account_number``, has an
                ``account_number`` that isn't a string; or, without ``account_number``, the
                default account has no number or one that isn't ASCII letters and digits; or the
                account's entry holds a value its model can't read; or, with
                ``with_dividends=True``, a paid or reinvested dividend has no amount, or a
                dividend isn't a JSON object or its ``account`` isn't text.
            LoginRequiredError: The client isn't logged in.
        """
        return self._run(holdings_of_account(self._state, account_number, with_dividends))

    @requires_login
    def build_all_holdings(self, *, with_dividends: bool = False) -> list[StockHolding]:
        """Build the holdings of every account, in one call.

        Every listed account is covered, deactivated ones included. Each holding names its
        account in ``account_number`` and is measured against that account's own portfolio and
        cash; no total across accounts is computed. It sends a few requests, more with each
        account and past a page or a batch.

        An inactive holding has no ``price``, ``equity``, ``equity_change``, ``percent_change``,
        ``intraday_percent_change``, ``percentage`` or ``pe_ratio``, and neither has one with no
        symbol or one whose quote names another instrument, as when another stock takes a
        delisted stock's ticker. A holding whose quote has no trade price or no instrument id, or
        whose quote Robinhood reports unknown, lacks the same values but ``pe_ratio``.
        ``percentage`` is absent from every holding of an account whose ``cash``,
        ``uncleared_deposits`` or portfolio ``equity`` is absent, or whose total equity less cash
        is ``0``. ``percent_change`` is absent from a holding whose ``average_buy_price`` is
        ``0``, and ``intraday_percent_change`` from one whose average price paid today is ``0``.
        Sums, differences and products are exact; ``percent_change``, ``intraday_percent_change``
        and ``percentage`` are rounded to 28 significant digits.

        Args:
            with_dividends: Whether to read the dividends, for each holding's ``dividend_rate``,
                ``first_dividend_amount`` and ``amount_paid_to_date`` from its own account's
                dividends.

        Returns:
            Every account's holdings, each account's in position order, accounts in listing
            order; a stock held in two accounts appears once for each. ``[]`` when no account
            holds an open position.

        Raises:
            TypeError: ``with_dividends`` isn't a ``bool`` (``0`` and ``1`` included); nothing
                is sent.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts; or an answer doesn't match what was asked one to one, or two of one
                account's open positions name one instrument, or a position or a portfolio read for
                one account is of another, or names none; or, with ``with_dividends=True``, a
                dividend read for one account is of another, or names none.
            RequestFailedError: A request failed.
            UnreadableFieldError: A value can't be read, a listed account has no number or one
                that isn't ASCII letters and digits, or a position has no instrument id; or,
                with ``with_dividends=True``, a paid or reinvested dividend has no amount, or a
                dividend isn't a JSON object or its ``account`` isn't text.
            LoginRequiredError: The client isn't logged in.
        """
        return self._run(holdings_of_every_account(self._state, with_dividends))


class AsyncMethods(AsyncCore):
    """The holdings methods on ``AsyncClient``, as coroutines."""

    @requires_login
    async def build_holdings(
        self, *, account_number: str | None = None, with_dividends: bool = False
    ) -> dict[str, StockHolding]:
        """Build one account's holdings, each measured against that account's portfolio and cash.

        It sends a few requests, more past a page or a batch.

        An inactive holding has no ``price``, ``equity``, ``equity_change``, ``percent_change``,
        ``intraday_percent_change``, ``percentage`` or ``pe_ratio``, and neither has one with no
        symbol or one whose quote names another instrument, as when another stock takes a
        delisted stock's ticker. A holding whose quote has no trade price or no instrument id, or
        whose quote Robinhood reports unknown, lacks the same values but ``pe_ratio``.
        ``percentage`` is absent from every holding of an account whose ``cash``,
        ``uncleared_deposits`` or portfolio ``equity`` is absent, or whose total equity less cash
        is ``0``. ``percent_change`` is absent from a holding whose ``average_buy_price`` is
        ``0``, and ``intraday_percent_change`` from one whose average price paid today is ``0``.
        Sums, differences and products are exact; ``percent_change``, ``intraday_percent_change``
        and ``percentage`` are rounded to 28 significant digits.

        Args:
            account_number: The account's number, or ``None`` for the default account.
            with_dividends: Whether to read the account's dividends, for each holding's
                ``dividend_rate``, ``first_dividend_amount`` and ``amount_paid_to_date``.

        Returns:
            The holdings keyed by symbol, in position order, one per open position; a holding
            with no symbol, or whose symbol an earlier holding has, is keyed by its instrument
            id. ``{}`` when the account holds no open position.

        Raises:
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            TypeError: ``account_number`` isn't a ``str``, or ``with_dividends`` isn't a
                ``bool`` (``0`` and ``1`` included); nothing is sent.
            ValueError: ``account_number`` isn't ASCII letters and digits only, isn't one of
                the listed accounts, or matches two of them only when letter case is ignored.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts; or an answer doesn't match what was asked one to one, or two of the
                account's open positions name one instrument, or a position or the portfolio is of
                another account, or names none; or, with ``with_dividends=True``, a dividend is of
                another account, or names none.
            RequestFailedError: A request failed.
            UnreadableFieldError: A value can't be read, a position has no instrument id, or two
                holdings would be keyed alike; or a listed entry isn't a JSON object, or,
                without ``account_number``, has an ``is_default`` other than ``true``,
                ``false``, ``null`` or ``""``, or, given ``account_number``, has an
                ``account_number`` that isn't a string; or, without ``account_number``, the
                default account has no number or one that isn't ASCII letters and digits; or the
                account's entry holds a value its model can't read; or, with
                ``with_dividends=True``, a paid or reinvested dividend has no amount, or a
                dividend isn't a JSON object or its ``account`` isn't text.
            LoginRequiredError: The client isn't logged in.
        """
        return await self._run(holdings_of_account(self._state, account_number, with_dividends))

    @requires_login
    async def build_all_holdings(self, *, with_dividends: bool = False) -> list[StockHolding]:
        """Build the holdings of every account, in one call.

        Every listed account is covered, deactivated ones included. Each holding names its
        account in ``account_number`` and is measured against that account's own portfolio and
        cash; no total across accounts is computed. It sends a few requests, more with each
        account and past a page or a batch.

        An inactive holding has no ``price``, ``equity``, ``equity_change``, ``percent_change``,
        ``intraday_percent_change``, ``percentage`` or ``pe_ratio``, and neither has one with no
        symbol or one whose quote names another instrument, as when another stock takes a
        delisted stock's ticker. A holding whose quote has no trade price or no instrument id, or
        whose quote Robinhood reports unknown, lacks the same values but ``pe_ratio``.
        ``percentage`` is absent from every holding of an account whose ``cash``,
        ``uncleared_deposits`` or portfolio ``equity`` is absent, or whose total equity less cash
        is ``0``. ``percent_change`` is absent from a holding whose ``average_buy_price`` is
        ``0``, and ``intraday_percent_change`` from one whose average price paid today is ``0``.
        Sums, differences and products are exact; ``percent_change``, ``intraday_percent_change``
        and ``percentage`` are rounded to 28 significant digits.

        Args:
            with_dividends: Whether to read the dividends, for each holding's ``dividend_rate``,
                ``first_dividend_amount`` and ``amount_paid_to_date`` from its own account's
                dividends.

        Returns:
            Every account's holdings, each account's in position order, accounts in listing
            order; a stock held in two accounts appears once for each. ``[]`` when no account
            holds an open position.

        Raises:
            TypeError: ``with_dividends`` isn't a ``bool`` (``0`` and ``1`` included); nothing
                is sent.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts; or an answer doesn't match what was asked one to one, or two of one
                account's open positions name one instrument, or a position or a portfolio read for
                one account is of another, or names none; or, with ``with_dividends=True``, a
                dividend read for one account is of another, or names none.
            RequestFailedError: A request failed.
            UnreadableFieldError: A value can't be read, a listed account has no number or one
                that isn't ASCII letters and digits, or a position has no instrument id; or,
                with ``with_dividends=True``, a paid or reinvested dividend has no amount, or a
                dividend isn't a JSON object or its ``account`` isn't text.
            LoginRequiredError: The client isn't logged in.
        """
        return await self._run(holdings_of_every_account(self._state, with_dividends))
