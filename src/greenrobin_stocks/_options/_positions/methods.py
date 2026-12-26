"""The option position, event and price-history methods of ``Client`` and ``AsyncClient``.

Each is a thin pair over one routine, so the two clients can't differ. The position and
event reads need a logged-in client; the price history doesn't.
"""

import datetime
from collections.abc import Sequence
from decimal import Decimal

from greenrobin_stocks._core import AsyncCore, SyncCore, requires_login
from greenrobin_stocks._market_data import Interval
from greenrobin_stocks._options._lookups import OptionType
from greenrobin_stocks._options._positions.events import option_events
from greenrobin_stocks._options._positions.history import Bounds, Span, option_history
from greenrobin_stocks._options._positions.models import (
    OptionAggregatePosition,
    OptionEvent,
    OptionHistoricalBar,
    OptionPosition,
)
from greenrobin_stocks._options._positions.positions import account_positions
from greenrobin_stocks._options._positions.urls import AGGREGATE_POSITIONS, OPTION_POSITIONS


class SyncMethods(SyncCore):
    """The option position, event and price-history methods on ``Client``."""

    @requires_login
    def get_all_option_positions(
        self, *, account_number: str | Sequence[str] | None = None
    ) -> list[OptionPosition]:
        """Read the default account's option positions, or those of the account or accounts given.

        Zero quantities are included, and every page is read. The read covers the default
        account, or the account or accounts given: the account listing is read first, then
        each account's positions.

        Args:
            account_number: The account or accounts to read; ``None`` reads the default account.

        Returns:
            The positions, in the order of the accounts given, each account's records in
            Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: An argument has the wrong type, such as a set for ``account_number``.
            ValueError: An argument's value is invalid, such as an empty sequence or an account
                number that isn't one of the listed accounts.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or
                lists several and marks none or several as the default.
            UnreadableFieldError: Robinhood answered with a value a field can't read, in the
                account listing or a position.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts, or a position is of an account not asked for, or names
                none.
            RequestFailedError: A request failed.
        """
        return self._run(
            account_positions(
                self._state,
                OPTION_POSITIONS,
                OptionPosition,
                account_number=account_number,
                open_only=False,
            )
        )

    @requires_login
    def get_open_option_positions(
        self, *, account_number: str | Sequence[str] | None = None
    ) -> list[OptionPosition]:
        """Read the option positions with a non-zero quantity, from every page.

        Robinhood is asked for non-zero positions only, and every position it answers is
        returned. The read covers the default account, or the account or accounts given: the
        account listing is read first, then each account's positions.

        Args:
            account_number: The account or accounts to read; ``None`` reads the default account.

        Returns:
            The open positions, in the order of the accounts given, each account's records
            in Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: An argument has the wrong type, such as a set for ``account_number``.
            ValueError: An argument's value is invalid, such as an empty sequence or an account
                number that isn't one of the listed accounts.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or
                lists several and marks none or several as the default.
            UnreadableFieldError: Robinhood answered with a value a field can't read, in the
                account listing or a position.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts, or a position is of an account not asked for, or names
                none.
            RequestFailedError: A request failed.
        """
        return self._run(
            account_positions(
                self._state,
                OPTION_POSITIONS,
                OptionPosition,
                account_number=account_number,
                open_only=True,
            )
        )

    @requires_login
    def get_aggregate_positions(
        self, *, account_number: str | Sequence[str] | None = None
    ) -> list[OptionAggregatePosition]:
        """Read the default account's option strategies, or those of the account or accounts given.

        Each strategy's legs are grouped, zero quantities are included, and every page is
        read. The read covers the default account, or the account or accounts given: the
        account listing is read first, then each account's strategies.

        Args:
            account_number: The account or accounts to read; ``None`` reads the default account.

        Returns:
            The strategies, in the order of the accounts given, each account's records in
            Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: An argument has the wrong type, such as a set for ``account_number``.
            ValueError: An argument's value is invalid, such as an empty sequence or an account
                number that isn't one of the listed accounts.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or
                lists several and marks none or several as the default.
            UnreadableFieldError: Robinhood answered with a value a field can't read, in the
                account listing, a strategy or a leg.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts, or a strategy is of an account not asked for, or names
                none.
            RequestFailedError: A request failed.
        """
        return self._run(
            account_positions(
                self._state,
                AGGREGATE_POSITIONS,
                OptionAggregatePosition,
                account_number=account_number,
                open_only=False,
            )
        )

    @requires_login
    def get_aggregate_open_positions(
        self, *, account_number: str | Sequence[str] | None = None
    ) -> list[OptionAggregatePosition]:
        """Read the option strategies with a non-zero quantity, their legs grouped.

        Robinhood is asked for non-zero strategies only, and every strategy it answers is
        returned. The read covers the default account, or the account or accounts given: the
        account listing is read first, then each account's strategies.

        Args:
            account_number: The account or accounts to read; ``None`` reads the default account.

        Returns:
            The open strategies, in the order of the accounts given, each account's records
            in Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: An argument has the wrong type, such as a set for ``account_number``.
            ValueError: An argument's value is invalid, such as an empty sequence or an account
                number that isn't one of the listed accounts.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or
                lists several and marks none or several as the default.
            UnreadableFieldError: Robinhood answered with a value a field can't read, in the
                account listing, a strategy or a leg.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts, or a strategy is of an account not asked for, or names
                none.
            RequestFailedError: A request failed.
        """
        return self._run(
            account_positions(
                self._state,
                AGGREGATE_POSITIONS,
                OptionAggregatePosition,
                account_number=account_number,
                open_only=True,
            )
        )

    @requires_login
    def get_events(
        self, symbol: str, *, account_number: str | Sequence[str] | None = None
    ) -> list[OptionEvent]:
        """Read the default account's events of a stock, or those of the account or accounts given.

        The events are those on the accounts' option positions of the stock, every page of them. The
        account listing is read first, then the stock's instrument, with one request. The events are
        read once, whatever the number of accounts, and an event of another account is left out.
        Whether that read covers accounts other than the default isn't known: if it doesn't, their
        events are missing, with no error. The Limitations page's "Reads of several accounts"
        section says more.

        Only ``account`` and ``type`` are modelled; every other key stays in ``.raw``.

        Args:
            symbol: The ticker; trimmed and upper-cased before it is sent.
            account_number: The account or accounts to read; ``None`` reads the default account.

        Returns:
            The events, in the order of the accounts given, each account's records in
            Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: An argument has the wrong type, such as a set for ``account_number``.
            ValueError: An argument's value is invalid, such as a symbol holding a comma, an
                empty sequence or an account number that isn't one of the listed accounts.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or
                lists several and marks none or several as the default.
            UnknownSymbolError: Robinhood doesn't know the symbol.
            IncompleteResponseError: The instrument has no id.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; or the instrument lookup's answer is malformed or holds
                several instruments; or an event's ``account`` isn't an account URL whose
                number is ASCII letters and digits, absent, null and ``""`` included.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read, in the
                account listing, the instrument or an event.
        """
        return self._run(option_events(self._state, symbol, account_number))

    def get_option_historicals(  # noqa: PLR0913 -- the contract, then the three historicals options
        self,
        symbol: str,
        expiration_date: str | datetime.date,
        strike_price: Decimal | str | int,
        option_type: OptionType,
        *,
        interval: Interval = "hour",
        span: Span = "week",
        bounds: Bounds = "regular",
    ) -> list[OptionHistoricalBar]:
        """Read one option's price history as bars.

        The option is looked up as ``get_option_instrument_data`` looks it up, the indexes SPX,
        NDX, VIX, RUT and XSP included, then its history is read with one request.

        Args:
            symbol: The ticker; trimmed and upper-cased before it is sent.
            expiration_date: The expiration date; a ``str`` is written ``YYYY-MM-DD``.
            strike_price: The strike, greater than zero.
            option_type: ``"call"`` or ``"put"``, in any case.
            interval: The width of each bar, default ``"hour"``; one of ``"5minute"``,
                ``"10minute"``, ``"hour"``, ``"day"`` and ``"week"``, compared exactly.
            span: How far back the bars go, default ``"week"``; one of ``"day"``,
                ``"week"``, ``"year"`` and ``"5year"``, compared exactly.
            bounds: The trading hours covered, default ``"regular"``; one of
                ``"extended"``, ``"regular"`` and ``"trading"``, compared exactly;
                ``"trading"`` needs ``span="day"``.

        Returns:
            One bar per data point, in Robinhood's order; ``[]`` when there is none.

        Raises:
            TypeError: An argument has the wrong type, such as an ``interval`` that isn't a
                ``str``, a ``datetime`` expiration date or a ``float`` strike.
            ValueError: An argument's value is invalid, such as an ``interval`` outside its
                list, ``bounds="trading"`` with a ``span`` other than ``"day"``, a symbol
                holding a comma or a ``strike_price`` at or below zero.
            UnknownSymbolError: Robinhood doesn't know the symbol.
            NoTradableChainError: The symbol has no tradable chain.
            OptionNotFoundError: No option matches the contract.
            AmbiguousOptionError: Several options match, in one chain or in two.
            UnexpectedResponseError: An answer of the lookup isn't the shape it reads.
            IncompleteResponseError: The option found has no ``id`` or no ``url``, an
                index's chain has no ``symbol``, or the history answer has no
                ``data_points`` list.
            UnreadableFieldError: A record can't be read: the symbol's instrument, an
                index's record or chain, a search result, or the history answer.
            RequestFailedError: A request failed.
        """
        return self._run(
            option_history(
                self._state,
                symbol,
                expiration_date,
                strike_price,
                option_type,
                interval=interval,
                span=span,
                bounds=bounds,
            )
        )


class AsyncMethods(AsyncCore):
    """The option position, event and price-history coroutines on ``AsyncClient``."""

    @requires_login
    async def get_all_option_positions(
        self, *, account_number: str | Sequence[str] | None = None
    ) -> list[OptionPosition]:
        """Read the default account's option positions, or those of the account or accounts given.

        Zero quantities are included, and every page is read. The read covers the default
        account, or the account or accounts given: the account listing is read first, then
        each account's positions.

        Args:
            account_number: The account or accounts to read; ``None`` reads the default account.

        Returns:
            The positions, in the order of the accounts given, each account's records in
            Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: An argument has the wrong type, such as a set for ``account_number``.
            ValueError: An argument's value is invalid, such as an empty sequence or an account
                number that isn't one of the listed accounts.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or
                lists several and marks none or several as the default.
            UnreadableFieldError: Robinhood answered with a value a field can't read, in the
                account listing or a position.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts, or a position is of an account not asked for, or names
                none.
            RequestFailedError: A request failed.
        """
        return await self._run(
            account_positions(
                self._state,
                OPTION_POSITIONS,
                OptionPosition,
                account_number=account_number,
                open_only=False,
            )
        )

    @requires_login
    async def get_open_option_positions(
        self, *, account_number: str | Sequence[str] | None = None
    ) -> list[OptionPosition]:
        """Read the option positions with a non-zero quantity, from every page.

        Robinhood is asked for non-zero positions only, and every position it answers is
        returned. The read covers the default account, or the account or accounts given: the
        account listing is read first, then each account's positions.

        Args:
            account_number: The account or accounts to read; ``None`` reads the default account.

        Returns:
            The open positions, in the order of the accounts given, each account's records
            in Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: An argument has the wrong type, such as a set for ``account_number``.
            ValueError: An argument's value is invalid, such as an empty sequence or an account
                number that isn't one of the listed accounts.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or
                lists several and marks none or several as the default.
            UnreadableFieldError: Robinhood answered with a value a field can't read, in the
                account listing or a position.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts, or a position is of an account not asked for, or names
                none.
            RequestFailedError: A request failed.
        """
        return await self._run(
            account_positions(
                self._state,
                OPTION_POSITIONS,
                OptionPosition,
                account_number=account_number,
                open_only=True,
            )
        )

    @requires_login
    async def get_aggregate_positions(
        self, *, account_number: str | Sequence[str] | None = None
    ) -> list[OptionAggregatePosition]:
        """Read the default account's option strategies, or those of the account or accounts given.

        Each strategy's legs are grouped, zero quantities are included, and every page is
        read. The read covers the default account, or the account or accounts given: the
        account listing is read first, then each account's strategies.

        Args:
            account_number: The account or accounts to read; ``None`` reads the default account.

        Returns:
            The strategies, in the order of the accounts given, each account's records in
            Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: An argument has the wrong type, such as a set for ``account_number``.
            ValueError: An argument's value is invalid, such as an empty sequence or an account
                number that isn't one of the listed accounts.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or
                lists several and marks none or several as the default.
            UnreadableFieldError: Robinhood answered with a value a field can't read, in the
                account listing, a strategy or a leg.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts, or a strategy is of an account not asked for, or names
                none.
            RequestFailedError: A request failed.
        """
        return await self._run(
            account_positions(
                self._state,
                AGGREGATE_POSITIONS,
                OptionAggregatePosition,
                account_number=account_number,
                open_only=False,
            )
        )

    @requires_login
    async def get_aggregate_open_positions(
        self, *, account_number: str | Sequence[str] | None = None
    ) -> list[OptionAggregatePosition]:
        """Read the option strategies with a non-zero quantity, their legs grouped.

        Robinhood is asked for non-zero strategies only, and every strategy it answers is
        returned. The read covers the default account, or the account or accounts given: the
        account listing is read first, then each account's strategies.

        Args:
            account_number: The account or accounts to read; ``None`` reads the default account.

        Returns:
            The open strategies, in the order of the accounts given, each account's records
            in Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: An argument has the wrong type, such as a set for ``account_number``.
            ValueError: An argument's value is invalid, such as an empty sequence or an account
                number that isn't one of the listed accounts.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or
                lists several and marks none or several as the default.
            UnreadableFieldError: Robinhood answered with a value a field can't read, in the
                account listing, a strategy or a leg.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts, or a strategy is of an account not asked for, or names
                none.
            RequestFailedError: A request failed.
        """
        return await self._run(
            account_positions(
                self._state,
                AGGREGATE_POSITIONS,
                OptionAggregatePosition,
                account_number=account_number,
                open_only=True,
            )
        )

    @requires_login
    async def get_events(
        self, symbol: str, *, account_number: str | Sequence[str] | None = None
    ) -> list[OptionEvent]:
        """Read the default account's events of a stock, or those of the account or accounts given.

        The events are those on the accounts' option positions of the stock, every page of them. The
        account listing is read first, then the stock's instrument, with one request. The events are
        read once, whatever the number of accounts, and an event of another account is left out.
        Whether that read covers accounts other than the default isn't known: if it doesn't, their
        events are missing, with no error. The Limitations page's "Reads of several accounts"
        section says more.

        Only ``account`` and ``type`` are modelled; every other key stays in ``.raw``.

        Args:
            symbol: The ticker; trimmed and upper-cased before it is sent.
            account_number: The account or accounts to read; ``None`` reads the default account.

        Returns:
            The events, in the order of the accounts given, each account's records in
            Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: An argument has the wrong type, such as a set for ``account_number``.
            ValueError: An argument's value is invalid, such as a symbol holding a comma, an
                empty sequence or an account number that isn't one of the listed accounts.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or
                lists several and marks none or several as the default.
            UnknownSymbolError: Robinhood doesn't know the symbol.
            IncompleteResponseError: The instrument has no id.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; or the instrument lookup's answer is malformed or holds
                several instruments; or an event's ``account`` isn't an account URL whose
                number is ASCII letters and digits, absent, null and ``""`` included.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read, in the
                account listing, the instrument or an event.
        """
        return await self._run(option_events(self._state, symbol, account_number))

    async def get_option_historicals(  # noqa: PLR0913 -- the contract, then the three historicals options
        self,
        symbol: str,
        expiration_date: str | datetime.date,
        strike_price: Decimal | str | int,
        option_type: OptionType,
        *,
        interval: Interval = "hour",
        span: Span = "week",
        bounds: Bounds = "regular",
    ) -> list[OptionHistoricalBar]:
        """Read one option's price history as bars.

        The option is looked up as ``get_option_instrument_data`` looks it up, the indexes SPX,
        NDX, VIX, RUT and XSP included, then its history is read with one request.

        Args:
            symbol: The ticker; trimmed and upper-cased before it is sent.
            expiration_date: The expiration date; a ``str`` is written ``YYYY-MM-DD``.
            strike_price: The strike, greater than zero.
            option_type: ``"call"`` or ``"put"``, in any case.
            interval: The width of each bar, default ``"hour"``; one of ``"5minute"``,
                ``"10minute"``, ``"hour"``, ``"day"`` and ``"week"``, compared exactly.
            span: How far back the bars go, default ``"week"``; one of ``"day"``,
                ``"week"``, ``"year"`` and ``"5year"``, compared exactly.
            bounds: The trading hours covered, default ``"regular"``; one of
                ``"extended"``, ``"regular"`` and ``"trading"``, compared exactly;
                ``"trading"`` needs ``span="day"``.

        Returns:
            One bar per data point, in Robinhood's order; ``[]`` when there is none.

        Raises:
            TypeError: An argument has the wrong type, such as an ``interval`` that isn't a
                ``str``, a ``datetime`` expiration date or a ``float`` strike.
            ValueError: An argument's value is invalid, such as an ``interval`` outside its
                list, ``bounds="trading"`` with a ``span`` other than ``"day"``, a symbol
                holding a comma or a ``strike_price`` at or below zero.
            UnknownSymbolError: Robinhood doesn't know the symbol.
            NoTradableChainError: The symbol has no tradable chain.
            OptionNotFoundError: No option matches the contract.
            AmbiguousOptionError: Several options match, in one chain or in two.
            UnexpectedResponseError: An answer of the lookup isn't the shape it reads.
            IncompleteResponseError: The option found has no ``id`` or no ``url``, an
                index's chain has no ``symbol``, or the history answer has no
                ``data_points`` list.
            UnreadableFieldError: A record can't be read: the symbol's instrument, an
                index's record or chain, a search result, or the history answer.
            RequestFailedError: A request failed.
        """
        return await self._run(
            option_history(
                self._state,
                symbol,
                expiration_date,
                strike_price,
                option_type,
                interval=interval,
                span=span,
                bounds=bounds,
            )
        )
