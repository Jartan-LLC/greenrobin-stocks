"""The holdings methods of ``Client`` and ``AsyncClient``, each a thin pair over one routine."""

from greenrobin_stocks._accounts._holdings.models import Holding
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
    ) -> dict[str, Holding]:
        """Build one account's holdings in a few requests, more past a page or a batch.

        With no ``account_number``, the call builds the holdings of the account Robinhood marks as
        the default, wherever it is listed, and raises ``DefaultAccountError`` when none or several
        are marked. With one, it builds that account's holdings. The holdings are those of one
        account, each measured against that account's own portfolio and cash: the account is
        resolved once, then its positions, its portfolio and their instruments are read, one
        instruments request per 75 ids. The quotes follow, one request per 500 symbols, when a
        holding that isn't inactive has a symbol, then the fundamentals, one request per 100
        symbols, unless every quote names an instrument no holding has, and the dividends when
        asked.

        An inactive holding has no ``price``, ``equity``, ``equity_change``, ``percent_change``,
        ``intraday_percent_change``, ``percentage`` or ``pe_ratio``, and neither has one whose
        quote names another instrument, as when another stock takes a delisted stock's ticker.
        A holding whose quote has no trade price or no instrument id, or whose quote Robinhood
        reports unknown, lacks the same values but ``pe_ratio``. ``percentage`` is absent from
        every holding of an account whose ``cash``, ``uncleared_deposits`` or portfolio
        ``equity`` is absent, or whose total equity less cash is ``0``. ``percent_change`` is
        absent from a holding whose ``average_buy_price`` is ``0``, and
        ``intraday_percent_change`` from one whose average price paid today is ``0``. Sums,
        differences and products are exact; ``percent_change``, ``intraday_percent_change``
        and ``percentage`` are rounded to 28 significant digits.

        Args:
            account_number: The account's number, or ``None`` for the default account.
            with_dividends: Whether to read the account's dividends, for each holding's
                ``dividend_rate``, ``total_dividend`` and ``amount_paid_to_date``.

        Returns:
            The holdings keyed by symbol, in position order, one per open position; a holding
            with no symbol (a blank one is none), or with one an earlier holding has, is keyed
            by its instrument id.
            ``{}`` when the account holds no open position.

        Raises:
            DefaultAccountError: Without ``account_number``, none or several accounts are marked
                as the default; nothing more is sent.
            TypeError: ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: ``account_number`` isn't ASCII letters and digits only (nothing is sent),
                or the ticker of a holding that isn't inactive holds a comma (no holding is
                returned).
            UnexpectedResponseError: An answer doesn't match what was asked one to one.
            RequestFailedError: A request failed, a 404 for an unknown number included; no
                holding is returned.
            UnreadableFieldError: A value can't be read, the account's record has no number
                or one that isn't ASCII letters and digits, even with ``account_number`` given
                (nothing more is sent), a position has no instrument id, or two positions in
                one instrument would be keyed alike.
            LoginRequiredError: The client isn't logged in; nothing is sent.
        """
        return self._run(holdings_of_account(self._state, account_number, with_dividends))

    @requires_login
    def build_all_holdings(self, *, with_dividends: bool = False) -> list[Holding]:
        """Build the holdings of every account, in one call.

        Every account the listing returns is covered, deactivated ones included. Each holding names
        its account in ``account_number`` and is measured against that account's own portfolio and
        cash. No total across accounts is computed. The listing is read, then each account's
        positions and, for each account holding a position, its portfolio; then their
        instruments, one request per 75 ids. The quotes follow, one request per 500 symbols,
        when a holding that isn't inactive has a symbol, then the fundamentals, one request per
        100 symbols, unless every quote names an instrument no holding has, and the dividends
        once when asked.

        An inactive holding has no ``price``, ``equity``, ``equity_change``, ``percent_change``,
        ``intraday_percent_change``, ``percentage`` or ``pe_ratio``, and neither has one whose
        quote names another instrument, as when another stock takes a delisted stock's ticker.
        A holding whose quote has no trade price or no instrument id, or whose quote Robinhood
        reports unknown, lacks the same values but ``pe_ratio``. ``percentage`` is absent from
        every holding of an account whose ``cash``, ``uncleared_deposits`` or portfolio
        ``equity`` is absent, or whose total equity less cash is ``0``. ``percent_change`` is
        absent from a holding whose ``average_buy_price`` is ``0``, and
        ``intraday_percent_change`` from one whose average price paid today is ``0``. Sums,
        differences and products are exact; ``percent_change``, ``intraday_percent_change``
        and ``percentage`` are rounded to 28 significant digits.

        Args:
            with_dividends: Whether to read the dividends, for each holding's ``dividend_rate``,
                ``total_dividend`` and ``amount_paid_to_date`` from its own account's dividends.

        Returns:
            Every account's holdings, each account's in position order, accounts in listing
            order; a stock held in two accounts appears once for each. ``[]`` when no account
            holds an open position.

        Raises:
            ValueError: The ticker of a holding that isn't inactive holds a comma; no holding is
                returned.
            UnexpectedResponseError: An answer doesn't match what was asked one to one.
            RequestFailedError: A request failed; no holding is returned.
            UnreadableFieldError: A value can't be read, a listed account has no number or one
                that isn't ASCII letters and digits (its positions aren't read), or a
                position has no instrument id.
            LoginRequiredError: The client isn't logged in; nothing is sent.
        """
        return self._run(holdings_of_every_account(self._state, with_dividends))


class AsyncMethods(AsyncCore):
    """The holdings methods on ``AsyncClient``, as coroutines."""

    @requires_login
    async def build_holdings(
        self, *, account_number: str | None = None, with_dividends: bool = False
    ) -> dict[str, Holding]:
        """Build one account's holdings in a few requests, more past a page or a batch.

        With no ``account_number``, the call builds the holdings of the account Robinhood marks as
        the default, wherever it is listed, and raises ``DefaultAccountError`` when none or several
        are marked. With one, it builds that account's holdings. The holdings are those of one
        account, each measured against that account's own portfolio and cash: the account is
        resolved once, then its positions, its portfolio and their instruments are read, one
        instruments request per 75 ids. The quotes follow, one request per 500 symbols, when a
        holding that isn't inactive has a symbol, then the fundamentals, one request per 100
        symbols, unless every quote names an instrument no holding has, and the dividends when
        asked.

        An inactive holding has no ``price``, ``equity``, ``equity_change``, ``percent_change``,
        ``intraday_percent_change``, ``percentage`` or ``pe_ratio``, and neither has one whose
        quote names another instrument, as when another stock takes a delisted stock's ticker.
        A holding whose quote has no trade price or no instrument id, or whose quote Robinhood
        reports unknown, lacks the same values but ``pe_ratio``. ``percentage`` is absent from
        every holding of an account whose ``cash``, ``uncleared_deposits`` or portfolio
        ``equity`` is absent, or whose total equity less cash is ``0``. ``percent_change`` is
        absent from a holding whose ``average_buy_price`` is ``0``, and
        ``intraday_percent_change`` from one whose average price paid today is ``0``. Sums,
        differences and products are exact; ``percent_change``, ``intraday_percent_change``
        and ``percentage`` are rounded to 28 significant digits.

        Args:
            account_number: The account's number, or ``None`` for the default account.
            with_dividends: Whether to read the account's dividends, for each holding's
                ``dividend_rate``, ``total_dividend`` and ``amount_paid_to_date``.

        Returns:
            The holdings keyed by symbol, in position order, one per open position; a holding
            with no symbol (a blank one is none), or with one an earlier holding has, is keyed
            by its instrument id.
            ``{}`` when the account holds no open position.

        Raises:
            DefaultAccountError: Without ``account_number``, none or several accounts are marked
                as the default; nothing more is sent.
            TypeError: ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: ``account_number`` isn't ASCII letters and digits only (nothing is sent),
                or the ticker of a holding that isn't inactive holds a comma (no holding is
                returned).
            UnexpectedResponseError: An answer doesn't match what was asked one to one.
            RequestFailedError: A request failed, a 404 for an unknown number included; no
                holding is returned.
            UnreadableFieldError: A value can't be read, the account's record has no number
                or one that isn't ASCII letters and digits, even with ``account_number`` given
                (nothing more is sent), a position has no instrument id, or two positions in
                one instrument would be keyed alike.
            LoginRequiredError: The client isn't logged in; nothing is sent.
        """
        return await self._run(holdings_of_account(self._state, account_number, with_dividends))

    @requires_login
    async def build_all_holdings(self, *, with_dividends: bool = False) -> list[Holding]:
        """Build the holdings of every account, in one call.

        Every account the listing returns is covered, deactivated ones included. Each holding names
        its account in ``account_number`` and is measured against that account's own portfolio and
        cash. No total across accounts is computed. The listing is read, then each account's
        positions and, for each account holding a position, its portfolio; then their
        instruments, one request per 75 ids. The quotes follow, one request per 500 symbols,
        when a holding that isn't inactive has a symbol, then the fundamentals, one request per
        100 symbols, unless every quote names an instrument no holding has, and the dividends
        once when asked.

        An inactive holding has no ``price``, ``equity``, ``equity_change``, ``percent_change``,
        ``intraday_percent_change``, ``percentage`` or ``pe_ratio``, and neither has one whose
        quote names another instrument, as when another stock takes a delisted stock's ticker.
        A holding whose quote has no trade price or no instrument id, or whose quote Robinhood
        reports unknown, lacks the same values but ``pe_ratio``. ``percentage`` is absent from
        every holding of an account whose ``cash``, ``uncleared_deposits`` or portfolio
        ``equity`` is absent, or whose total equity less cash is ``0``. ``percent_change`` is
        absent from a holding whose ``average_buy_price`` is ``0``, and
        ``intraday_percent_change`` from one whose average price paid today is ``0``. Sums,
        differences and products are exact; ``percent_change``, ``intraday_percent_change``
        and ``percentage`` are rounded to 28 significant digits.

        Args:
            with_dividends: Whether to read the dividends, for each holding's ``dividend_rate``,
                ``total_dividend`` and ``amount_paid_to_date`` from its own account's dividends.

        Returns:
            Every account's holdings, each account's in position order, accounts in listing
            order; a stock held in two accounts appears once for each. ``[]`` when no account
            holds an open position.

        Raises:
            ValueError: The ticker of a holding that isn't inactive holds a comma; no holding is
                returned.
            UnexpectedResponseError: An answer doesn't match what was asked one to one.
            RequestFailedError: A request failed; no holding is returned.
            UnreadableFieldError: A value can't be read, a listed account has no number or one
                that isn't ASCII letters and digits (its positions aren't read), or a
                position has no instrument id.
            LoginRequiredError: The client isn't logged in; nothing is sent.
        """
        return await self._run(holdings_of_every_account(self._state, with_dividends))
