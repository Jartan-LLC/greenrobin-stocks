"""Single-leg option orders on ``Client`` and ``AsyncClient``: guarded method pairs.

Each method checks its arguments with ``single_leg_order`` after the login guard and before
any routine exists: on ``Client`` when it is called, on ``AsyncClient`` when its coroutine is
awaited. A refusal sends nothing on either client. The method then runs ``place_single_leg``.
A method and its ``_by_id`` twin differ only in how they name the option.
The two mixins hold the same methods with the same docstrings, and nothing else.
"""

import datetime
from decimal import Decimal

from greenrobin_stocks._core import AsyncCore, SyncCore, requires_login
from greenrobin_stocks._option_orders._history import OptionOrder
from greenrobin_stocks._option_orders._placement.checks import (
    IdTarget,
    RawContract,
    SingleLegArgs,
    single_leg_order,
)
from greenrobin_stocks._option_orders._placement.pipeline import place_single_leg


class SyncMethods(SyncCore):
    """The single-leg option order methods on ``Client``."""

    @requires_login
    def order_buy_option_limit(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        position_effect: str,
        credit_or_debit: str,
        price: Decimal | str | int,
        *,
        expiration_date: str | datetime.date,
        strike: Decimal | str | int,
        option_type: str,
        account_number: str | None = None,
        time_in_force: str = "gfd",
    ) -> OptionOrder:
        """Buy one option, named by its contract, with a limit order.

        The option is the one the option lookup finds for ``symbol``, ``expiration_date``,
        ``strike`` and ``option_type``; the lookup checks the symbol before its first
        request. When no option matches, or several do, or the symbol has no tradable chain or is
        unknown, the lookup's error is raised (``OptionNotFoundError``, ``AmbiguousOptionError``,
        ``NoTradableChainError``, ``UnknownSymbolError``) and no order is sent.

        ``expiration_date`` is a ``datetime.date`` or a ``"YYYY-MM-DD"`` string naming a day
        that exists, and is sent as ``YYYY-MM-DD``; a string in another form raises ``ValueError``.
        A ``datetime`` raises ``TypeError``: the day it falls on depends on its time zone, so pass
        its ``.date()`` or a string.

        The indexes SPX, NDX, VIX, RUT and XSP are taken too: ``symbol`` may be one of them, and the
        lookup finds its option on the chains the index's record lists. A contract two of an index's
        chains list raises ``AmbiguousOptionError``; order it by its id with
        ``order_buy_option_limit_by_id`` instead. An index option's price is checked on that
        option's own ticks, as any option's is.

        Each price must be a positive whole number of cents and a multiple of the option's tick: of
        its ``below_tick`` for a price under its ``cutoff_price``, and of its ``above_tick`` at or
        above it. Where the option gives no tick for the price, a whole number of cents is the whole
        rule. The library never rounds a price: one off its tick is refused, and each price is sent
        exactly as given.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest must pass ``time_in_force="gtc"`` (good till cancelled).

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Every argument but the tick is checked before the first request. Each number (``quantity``,
        ``price``, ``strike``) must be a ``Decimal``, a ``str`` or an ``int``; a ``float`` or a
        ``bool`` raises ``TypeError``. ``quantity`` must be a positive whole number of contracts;
        ``position_effect`` must be ``"open"`` or ``"close"``; ``credit_or_debit`` must be
        ``"credit"`` or ``"debit"``, and a buy marked ``"credit"`` or a sell marked ``"debit"`` is
        refused, since a buy pays a premium and a sell receives one; ``option_type`` must be
        ``"call"`` or ``"put"``; ``time_in_force`` must be ``"gtc"``, ``"gfd"``, ``"ioc"`` or
        ``"opg"``. A choice that isn't a ``str`` raises ``TypeError``. ``account_number``, when
        given, must be ASCII letters and digits. The tick check needs the option's record, so it
        runs after the lookup's reads and before the account is read or the order is sent.

        A failure of the order's POST after it was sent, except a 4xx refusal, doesn't mean nothing
        was placed, and the exception says so: a 5xx, a timeout or a dropped connection in a note,
        an unreadable answer in its message. Read the open orders and the recent order history
        (``get_all_option_orders``) before trying again. An order that filled is no longer open, so
        the open orders alone won't show it.

        Args:
            symbol: The underlying's symbol; trimmed and upper-cased by the lookup.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"debit"`` for a buy.
            price: The limit price per share of the option.
            expiration_date: The option's expiration date, a ``datetime.date`` or a
                ``"YYYY-MM-DD"`` string.
            strike: The option's strike price.
            option_type: ``"call"`` or ``"put"``.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: A number is ``None``, a ``float``, a ``bool`` or another refused type, or a
                choice or ``account_number`` isn't a ``str``, or ``expiration_date`` is a
                ``datetime`` or neither a ``datetime.date`` nor a ``str``; nothing is sent.
            ValueError: A value an argument check above refuses, before anything is sent; a
                price off the option's tick, before the order is sent.
            OptionNotFoundError: No option matches the contract; no order is sent.
            AmbiguousOptionError: Several options match the contract; no order is sent.
            NoTradableChainError: The symbol has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            IncompleteResponseError: The option's record has no URL; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` carries Robinhood's status and body, ``RequestTimeoutError``
                a timeout, ``ConnectionFailedError`` a failed connection. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
        """
        return self._run(
            place_single_leg(
                self._state,
                single_leg_order(
                    "buy",
                    "limit",
                    RawContract(symbol, expiration_date, strike, option_type),
                    SingleLegArgs(
                        quantity=quantity,
                        position_effect=position_effect,
                        credit_or_debit=credit_or_debit,
                        limit_price=("price", price),
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
            )
        )

    @requires_login
    def order_sell_option_limit(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        position_effect: str,
        credit_or_debit: str,
        price: Decimal | str | int,
        *,
        expiration_date: str | datetime.date,
        strike: Decimal | str | int,
        option_type: str,
        account_number: str | None = None,
        time_in_force: str = "gfd",
    ) -> OptionOrder:
        """Sell one option, named by its contract, with a limit order.

        The option is the one the option lookup finds for ``symbol``, ``expiration_date``,
        ``strike`` and ``option_type``; the lookup checks the symbol before its first
        request. When no option matches, or several do, or the symbol has no tradable chain or is
        unknown, the lookup's error is raised (``OptionNotFoundError``, ``AmbiguousOptionError``,
        ``NoTradableChainError``, ``UnknownSymbolError``) and no order is sent.

        ``expiration_date`` is a ``datetime.date`` or a ``"YYYY-MM-DD"`` string naming a day
        that exists, and is sent as ``YYYY-MM-DD``; a string in another form raises ``ValueError``.
        A ``datetime`` raises ``TypeError``: the day it falls on depends on its time zone, so pass
        its ``.date()`` or a string.

        The indexes SPX, NDX, VIX, RUT and XSP are taken too: ``symbol`` may be one of them, and the
        lookup finds its option on the chains the index's record lists. A contract two of an index's
        chains list raises ``AmbiguousOptionError``; order it by its id with
        ``order_sell_option_limit_by_id`` instead. An index option's price is checked on that
        option's own ticks, as any option's is.

        Each price must be a positive whole number of cents and a multiple of the option's tick: of
        its ``below_tick`` for a price under its ``cutoff_price``, and of its ``above_tick`` at or
        above it. Where the option gives no tick for the price, a whole number of cents is the whole
        rule. The library never rounds a price: one off its tick is refused, and each price is sent
        exactly as given.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest must pass ``time_in_force="gtc"`` (good till cancelled).

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Every argument but the tick is checked before the first request. Each number (``quantity``,
        ``price``, ``strike``) must be a ``Decimal``, a ``str`` or an ``int``; a ``float`` or a
        ``bool`` raises ``TypeError``. ``quantity`` must be a positive whole number of contracts;
        ``position_effect`` must be ``"open"`` or ``"close"``; ``credit_or_debit`` must be
        ``"credit"`` or ``"debit"``, and a buy marked ``"credit"`` or a sell marked ``"debit"`` is
        refused, since a buy pays a premium and a sell receives one; ``option_type`` must be
        ``"call"`` or ``"put"``; ``time_in_force`` must be ``"gtc"``, ``"gfd"``, ``"ioc"`` or
        ``"opg"``. A choice that isn't a ``str`` raises ``TypeError``. ``account_number``, when
        given, must be ASCII letters and digits. The tick check needs the option's record, so it
        runs after the lookup's reads and before the account is read or the order is sent.

        A failure of the order's POST after it was sent, except a 4xx refusal, doesn't mean nothing
        was placed, and the exception says so: a 5xx, a timeout or a dropped connection in a note,
        an unreadable answer in its message. Read the open orders and the recent order history
        (``get_all_option_orders``) before trying again. An order that filled is no longer open, so
        the open orders alone won't show it.

        Args:
            symbol: The underlying's symbol; trimmed and upper-cased by the lookup.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"credit"`` for a sell.
            price: The limit price per share of the option.
            expiration_date: The option's expiration date, a ``datetime.date`` or a
                ``"YYYY-MM-DD"`` string.
            strike: The option's strike price.
            option_type: ``"call"`` or ``"put"``.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: A number is ``None``, a ``float``, a ``bool`` or another refused type, or a
                choice or ``account_number`` isn't a ``str``, or ``expiration_date`` is a
                ``datetime`` or neither a ``datetime.date`` nor a ``str``; nothing is sent.
            ValueError: A value an argument check above refuses, before anything is sent; a
                price off the option's tick, before the order is sent.
            OptionNotFoundError: No option matches the contract; no order is sent.
            AmbiguousOptionError: Several options match the contract; no order is sent.
            NoTradableChainError: The symbol has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            IncompleteResponseError: The option's record has no URL; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` carries Robinhood's status and body, ``RequestTimeoutError``
                a timeout, ``ConnectionFailedError`` a failed connection. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
        """
        return self._run(
            place_single_leg(
                self._state,
                single_leg_order(
                    "sell",
                    "limit",
                    RawContract(symbol, expiration_date, strike, option_type),
                    SingleLegArgs(
                        quantity=quantity,
                        position_effect=position_effect,
                        credit_or_debit=credit_or_debit,
                        limit_price=("price", price),
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
            )
        )

    @requires_login
    def order_buy_option_stop_limit(  # noqa: PLR0913, PLR0917 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        position_effect: str,
        credit_or_debit: str,
        limit_price: Decimal | str | int,
        stop_price: Decimal | str | int,
        *,
        expiration_date: str | datetime.date,
        strike: Decimal | str | int,
        option_type: str,
        account_number: str | None = None,
        time_in_force: str = "gfd",
    ) -> OptionOrder:
        """Buy one option, named by its contract, with a stop-limit order.

        The option is the one the option lookup finds for ``symbol``, ``expiration_date``,
        ``strike`` and ``option_type``; the lookup checks the symbol before its first
        request. When no option matches, or several do, or the symbol has no tradable chain or is
        unknown, the lookup's error is raised (``OptionNotFoundError``, ``AmbiguousOptionError``,
        ``NoTradableChainError``, ``UnknownSymbolError``) and no order is sent.

        ``expiration_date`` is a ``datetime.date`` or a ``"YYYY-MM-DD"`` string naming a day
        that exists, and is sent as ``YYYY-MM-DD``; a string in another form raises ``ValueError``.
        A ``datetime`` raises ``TypeError``: the day it falls on depends on its time zone, so pass
        its ``.date()`` or a string.

        The indexes SPX, NDX, VIX, RUT and XSP are taken too: ``symbol`` may be one of them, and the
        lookup finds its option on the chains the index's record lists. A contract two of an index's
        chains list raises ``AmbiguousOptionError``; order it by its id with
        ``order_buy_option_stop_limit_by_id`` instead. An index option's price is checked on that
        option's own ticks, as any option's is.

        Each price must be a positive whole number of cents and a multiple of the option's tick: of
        its ``below_tick`` for a price under its ``cutoff_price``, and of its ``above_tick`` at or
        above it. Where the option gives no tick for the price, a whole number of cents is the whole
        rule. The library never rounds a price: one off its tick is refused, and each price is sent
        exactly as given. The limit price and the stop price are each checked against the tick of
        their own band.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest, a protective stop-limit included, must pass
        ``time_in_force="gtc"`` (good till cancelled).

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Every argument but the tick is checked before the first request. Each number (``quantity``,
        ``limit_price``, ``stop_price``, ``strike``) must be a ``Decimal``, a ``str`` or an ``int``;
        a ``float`` or a ``bool`` raises ``TypeError``. ``quantity`` must be a positive whole number
        of contracts; ``position_effect`` must be ``"open"`` or ``"close"``; ``credit_or_debit``
        must be ``"credit"`` or ``"debit"``, and a buy marked ``"credit"`` or a sell marked
        ``"debit"`` is refused, since a buy pays a premium and a sell receives one; ``option_type``
        must be ``"call"`` or ``"put"``; ``time_in_force`` must be ``"gtc"``, ``"gfd"``, ``"ioc"``
        or ``"opg"``. A choice that isn't a ``str`` raises ``TypeError``. ``account_number``, when
        given, must be ASCII letters and digits. The tick check needs the option's record, so it
        runs after the lookup's reads and before the account is read or the order is sent.

        A failure of the order's POST after it was sent, except a 4xx refusal, doesn't mean nothing
        was placed, and the exception says so: a 5xx, a timeout or a dropped connection in a note,
        an unreadable answer in its message. Read the open orders and the recent order history
        (``get_all_option_orders``) before trying again. An order that filled is no longer open, so
        the open orders alone won't show it.

        Args:
            symbol: The underlying's symbol; trimmed and upper-cased by the lookup.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"debit"`` for a buy.
            limit_price: The limit price per share of the option, once triggered.
            stop_price: The price that triggers the order.
            expiration_date: The option's expiration date, a ``datetime.date`` or a
                ``"YYYY-MM-DD"`` string.
            strike: The option's strike price.
            option_type: ``"call"`` or ``"put"``.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: A number is ``None``, a ``float``, a ``bool`` or another refused type, or a
                choice or ``account_number`` isn't a ``str``, or ``expiration_date`` is a
                ``datetime`` or neither a ``datetime.date`` nor a ``str``; nothing is sent.
            ValueError: A value an argument check above refuses, before anything is sent; a
                price off the option's tick, before the order is sent.
            OptionNotFoundError: No option matches the contract; no order is sent.
            AmbiguousOptionError: Several options match the contract; no order is sent.
            NoTradableChainError: The symbol has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            IncompleteResponseError: The option's record has no URL; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` carries Robinhood's status and body, ``RequestTimeoutError``
                a timeout, ``ConnectionFailedError`` a failed connection. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
        """
        return self._run(
            place_single_leg(
                self._state,
                single_leg_order(
                    "buy",
                    "stop_limit",
                    RawContract(symbol, expiration_date, strike, option_type),
                    SingleLegArgs(
                        quantity=quantity,
                        position_effect=position_effect,
                        credit_or_debit=credit_or_debit,
                        limit_price=("limit_price", limit_price),
                        stop_price=("stop_price", stop_price),
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
            )
        )

    @requires_login
    def order_sell_option_stop_limit(  # noqa: PLR0913, PLR0917 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        position_effect: str,
        credit_or_debit: str,
        limit_price: Decimal | str | int,
        stop_price: Decimal | str | int,
        *,
        expiration_date: str | datetime.date,
        strike: Decimal | str | int,
        option_type: str,
        account_number: str | None = None,
        time_in_force: str = "gfd",
    ) -> OptionOrder:
        """Sell one option, named by its contract, with a stop-limit order.

        The option is the one the option lookup finds for ``symbol``, ``expiration_date``,
        ``strike`` and ``option_type``; the lookup checks the symbol before its first
        request. When no option matches, or several do, or the symbol has no tradable chain or is
        unknown, the lookup's error is raised (``OptionNotFoundError``, ``AmbiguousOptionError``,
        ``NoTradableChainError``, ``UnknownSymbolError``) and no order is sent.

        ``expiration_date`` is a ``datetime.date`` or a ``"YYYY-MM-DD"`` string naming a day
        that exists, and is sent as ``YYYY-MM-DD``; a string in another form raises ``ValueError``.
        A ``datetime`` raises ``TypeError``: the day it falls on depends on its time zone, so pass
        its ``.date()`` or a string.

        The indexes SPX, NDX, VIX, RUT and XSP are taken too: ``symbol`` may be one of them, and the
        lookup finds its option on the chains the index's record lists. A contract two of an index's
        chains list raises ``AmbiguousOptionError``; order it by its id with
        ``order_sell_option_stop_limit_by_id`` instead. An index option's price is checked on that
        option's own ticks, as any option's is.

        Each price must be a positive whole number of cents and a multiple of the option's tick: of
        its ``below_tick`` for a price under its ``cutoff_price``, and of its ``above_tick`` at or
        above it. Where the option gives no tick for the price, a whole number of cents is the whole
        rule. The library never rounds a price: one off its tick is refused, and each price is sent
        exactly as given. The limit price and the stop price are each checked against the tick of
        their own band.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest, a protective stop-limit included, must pass
        ``time_in_force="gtc"`` (good till cancelled).

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Every argument but the tick is checked before the first request. Each number (``quantity``,
        ``limit_price``, ``stop_price``, ``strike``) must be a ``Decimal``, a ``str`` or an ``int``;
        a ``float`` or a ``bool`` raises ``TypeError``. ``quantity`` must be a positive whole number
        of contracts; ``position_effect`` must be ``"open"`` or ``"close"``; ``credit_or_debit``
        must be ``"credit"`` or ``"debit"``, and a buy marked ``"credit"`` or a sell marked
        ``"debit"`` is refused, since a buy pays a premium and a sell receives one; ``option_type``
        must be ``"call"`` or ``"put"``; ``time_in_force`` must be ``"gtc"``, ``"gfd"``, ``"ioc"``
        or ``"opg"``. A choice that isn't a ``str`` raises ``TypeError``. ``account_number``, when
        given, must be ASCII letters and digits. The tick check needs the option's record, so it
        runs after the lookup's reads and before the account is read or the order is sent.

        A failure of the order's POST after it was sent, except a 4xx refusal, doesn't mean nothing
        was placed, and the exception says so: a 5xx, a timeout or a dropped connection in a note,
        an unreadable answer in its message. Read the open orders and the recent order history
        (``get_all_option_orders``) before trying again. An order that filled is no longer open, so
        the open orders alone won't show it.

        Args:
            symbol: The underlying's symbol; trimmed and upper-cased by the lookup.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"credit"`` for a sell.
            limit_price: The limit price per share of the option, once triggered.
            stop_price: The price that triggers the order.
            expiration_date: The option's expiration date, a ``datetime.date`` or a
                ``"YYYY-MM-DD"`` string.
            strike: The option's strike price.
            option_type: ``"call"`` or ``"put"``.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: A number is ``None``, a ``float``, a ``bool`` or another refused type, or a
                choice or ``account_number`` isn't a ``str``, or ``expiration_date`` is a
                ``datetime`` or neither a ``datetime.date`` nor a ``str``; nothing is sent.
            ValueError: A value an argument check above refuses, before anything is sent; a
                price off the option's tick, before the order is sent.
            OptionNotFoundError: No option matches the contract; no order is sent.
            AmbiguousOptionError: Several options match the contract; no order is sent.
            NoTradableChainError: The symbol has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            IncompleteResponseError: The option's record has no URL; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` carries Robinhood's status and body, ``RequestTimeoutError``
                a timeout, ``ConnectionFailedError`` a failed connection. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
        """
        return self._run(
            place_single_leg(
                self._state,
                single_leg_order(
                    "sell",
                    "stop_limit",
                    RawContract(symbol, expiration_date, strike, option_type),
                    SingleLegArgs(
                        quantity=quantity,
                        position_effect=position_effect,
                        credit_or_debit=credit_or_debit,
                        limit_price=("limit_price", limit_price),
                        stop_price=("stop_price", stop_price),
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
            )
        )

    @requires_login
    def order_buy_option_market(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        position_effect: str,
        credit_or_debit: str,
        *,
        expiration_date: str | datetime.date,
        strike: Decimal | str | int,
        option_type: str,
        account_number: str | None = None,
        time_in_force: str = "gfd",
    ) -> OptionOrder:
        """Buy one option, named by its contract, at the market price, with a market order.

        The option is the one the option lookup finds for ``symbol``, ``expiration_date``,
        ``strike`` and ``option_type``; the lookup checks the symbol before its first
        request. When no option matches, or several do, or the symbol has no tradable chain or is
        unknown, the lookup's error is raised (``OptionNotFoundError``, ``AmbiguousOptionError``,
        ``NoTradableChainError``, ``UnknownSymbolError``) and no order is sent.

        ``expiration_date`` is a ``datetime.date`` or a ``"YYYY-MM-DD"`` string naming a day
        that exists, and is sent as ``YYYY-MM-DD``; a string in another form raises ``ValueError``.
        A ``datetime`` raises ``TypeError``: the day it falls on depends on its time zone, so pass
        its ``.date()`` or a string.

        The indexes SPX, NDX, VIX, RUT and XSP are taken too: ``symbol`` may be one of them, and the
        lookup finds its option on the chains the index's record lists. A contract two of an index's
        chains list raises ``AmbiguousOptionError``; order it by its id with
        ``order_buy_option_market_by_id`` instead.

        The order is sent as a market order with no price of the library's own: no limit, collar or
        price is added, and it fills at the market price. It defaults to good-for-day
        (``time_in_force="gfd"``), and ``"gtc"`` is refused for it.

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Every argument is checked before the first request. Each number (``quantity`` and
        ``strike``) must be a ``Decimal``, a ``str`` or an ``int``; a ``float`` or a ``bool`` raises
        ``TypeError``. ``quantity`` must be a positive whole number of contracts;
        ``position_effect`` must be ``"open"`` or ``"close"``; ``credit_or_debit`` must be
        ``"credit"`` or ``"debit"``, and a buy marked ``"credit"`` or a sell marked ``"debit"`` is
        refused, since a buy pays a premium and a sell receives one; ``option_type`` must be
        ``"call"`` or ``"put"``; ``time_in_force`` must be ``"gfd"``, ``"ioc"`` or ``"opg"``. A
        choice that isn't a ``str`` raises ``TypeError``. ``account_number``, when given, must be
        ASCII letters and digits.

        A failure of the order's POST after it was sent, except a 4xx refusal, doesn't mean nothing
        was placed, and the exception says so: a 5xx, a timeout or a dropped connection in a note,
        an unreadable answer in its message. Read the open orders and the recent order history
        (``get_all_option_orders``) before trying again. An order that filled is no longer open, so
        the open orders alone won't show it.

        Args:
            symbol: The underlying's symbol; trimmed and upper-cased by the lookup.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"debit"`` for a buy.
            expiration_date: The option's expiration date, a ``datetime.date`` or a
                ``"YYYY-MM-DD"`` string.
            strike: The option's strike price.
            option_type: ``"call"`` or ``"put"``.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: A number is ``None``, a ``float``, a ``bool`` or another refused type, or a
                choice or ``account_number`` isn't a ``str``, or ``expiration_date`` is a
                ``datetime`` or neither a ``datetime.date`` nor a ``str``; nothing is sent.
            ValueError: A value an argument check above refuses, before anything is sent.
            OptionNotFoundError: No option matches the contract; no order is sent.
            AmbiguousOptionError: Several options match the contract; no order is sent.
            NoTradableChainError: The symbol has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            IncompleteResponseError: The option's record has no URL; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` carries Robinhood's status and body, ``RequestTimeoutError``
                a timeout, ``ConnectionFailedError`` a failed connection. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
        """
        return self._run(
            place_single_leg(
                self._state,
                single_leg_order(
                    "buy",
                    "market",
                    RawContract(symbol, expiration_date, strike, option_type),
                    SingleLegArgs(
                        quantity=quantity,
                        position_effect=position_effect,
                        credit_or_debit=credit_or_debit,
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
            )
        )

    @requires_login
    def order_sell_option_market(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        position_effect: str,
        credit_or_debit: str,
        *,
        expiration_date: str | datetime.date,
        strike: Decimal | str | int,
        option_type: str,
        account_number: str | None = None,
        time_in_force: str = "gfd",
    ) -> OptionOrder:
        """Sell one option, named by its contract, at the market price, with a market order.

        The option is the one the option lookup finds for ``symbol``, ``expiration_date``,
        ``strike`` and ``option_type``; the lookup checks the symbol before its first
        request. When no option matches, or several do, or the symbol has no tradable chain or is
        unknown, the lookup's error is raised (``OptionNotFoundError``, ``AmbiguousOptionError``,
        ``NoTradableChainError``, ``UnknownSymbolError``) and no order is sent.

        ``expiration_date`` is a ``datetime.date`` or a ``"YYYY-MM-DD"`` string naming a day
        that exists, and is sent as ``YYYY-MM-DD``; a string in another form raises ``ValueError``.
        A ``datetime`` raises ``TypeError``: the day it falls on depends on its time zone, so pass
        its ``.date()`` or a string.

        The indexes SPX, NDX, VIX, RUT and XSP are taken too: ``symbol`` may be one of them, and the
        lookup finds its option on the chains the index's record lists. A contract two of an index's
        chains list raises ``AmbiguousOptionError``; order it by its id with
        ``order_sell_option_market_by_id`` instead.

        The order is sent as a market order with no price of the library's own: no limit, collar or
        price is added, and it fills at the market price. It defaults to good-for-day
        (``time_in_force="gfd"``), and ``"gtc"`` is refused for it.

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Every argument is checked before the first request. Each number (``quantity`` and
        ``strike``) must be a ``Decimal``, a ``str`` or an ``int``; a ``float`` or a ``bool`` raises
        ``TypeError``. ``quantity`` must be a positive whole number of contracts;
        ``position_effect`` must be ``"open"`` or ``"close"``; ``credit_or_debit`` must be
        ``"credit"`` or ``"debit"``, and a buy marked ``"credit"`` or a sell marked ``"debit"`` is
        refused, since a buy pays a premium and a sell receives one; ``option_type`` must be
        ``"call"`` or ``"put"``; ``time_in_force`` must be ``"gfd"``, ``"ioc"`` or ``"opg"``. A
        choice that isn't a ``str`` raises ``TypeError``. ``account_number``, when given, must be
        ASCII letters and digits.

        A failure of the order's POST after it was sent, except a 4xx refusal, doesn't mean nothing
        was placed, and the exception says so: a 5xx, a timeout or a dropped connection in a note,
        an unreadable answer in its message. Read the open orders and the recent order history
        (``get_all_option_orders``) before trying again. An order that filled is no longer open, so
        the open orders alone won't show it.

        Args:
            symbol: The underlying's symbol; trimmed and upper-cased by the lookup.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"credit"`` for a sell.
            expiration_date: The option's expiration date, a ``datetime.date`` or a
                ``"YYYY-MM-DD"`` string.
            strike: The option's strike price.
            option_type: ``"call"`` or ``"put"``.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: A number is ``None``, a ``float``, a ``bool`` or another refused type, or a
                choice or ``account_number`` isn't a ``str``, or ``expiration_date`` is a
                ``datetime`` or neither a ``datetime.date`` nor a ``str``; nothing is sent.
            ValueError: A value an argument check above refuses, before anything is sent.
            OptionNotFoundError: No option matches the contract; no order is sent.
            AmbiguousOptionError: Several options match the contract; no order is sent.
            NoTradableChainError: The symbol has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            IncompleteResponseError: The option's record has no URL; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` carries Robinhood's status and body, ``RequestTimeoutError``
                a timeout, ``ConnectionFailedError`` a failed connection. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
        """
        return self._run(
            place_single_leg(
                self._state,
                single_leg_order(
                    "sell",
                    "market",
                    RawContract(symbol, expiration_date, strike, option_type),
                    SingleLegArgs(
                        quantity=quantity,
                        position_effect=position_effect,
                        credit_or_debit=credit_or_debit,
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
            )
        )

    @requires_login
    def order_buy_option_limit_by_id(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        option_id: str,
        quantity: Decimal | str | int,
        position_effect: str,
        credit_or_debit: str,
        price: Decimal | str | int,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
    ) -> OptionOrder:
        """Buy one option, named by its option id, with a limit order.

        The option is the one the option lookup reads for ``option_id``, which it checks before its
        first request; when Robinhood knows no option by that id, ``OptionNotFoundError`` is raised
        and no order is sent. With ``position_effect="close"``, the order is sent whatever the
        option's ``state``, for Robinhood to accept or refuse.

        The indexes SPX, NDX, VIX, RUT and XSP are taken too: ``option_id`` may be an index option's
        id, read by id like any other option's, with no index request. An index option's price is
        checked on that option's own ticks, as any option's is.

        Each price must be a positive whole number of cents and a multiple of the option's tick: of
        its ``below_tick`` for a price under its ``cutoff_price``, and of its ``above_tick`` at or
        above it. Where the option gives no tick for the price, a whole number of cents is the whole
        rule. The library never rounds a price: one off its tick is refused, and each price is sent
        exactly as given.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest must pass ``time_in_force="gtc"`` (good till cancelled).

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Every argument but the tick is checked before the first request. Each number (``quantity``,
        ``price``) must be a ``Decimal``, a ``str`` or an ``int``; a ``float`` or a ``bool`` raises
        ``TypeError``. ``quantity`` must be a positive whole number of contracts;
        ``position_effect`` must be ``"open"`` or ``"close"``; ``credit_or_debit`` must be
        ``"credit"`` or ``"debit"``, and a buy marked ``"credit"`` or a sell marked ``"debit"`` is
        refused, since a buy pays a premium and a sell receives one; ``time_in_force`` must be
        ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``. A choice that isn't a ``str`` raises
        ``TypeError``. ``account_number``, when given, must be ASCII letters and digits. The tick
        check needs the option's record, so it runs after the lookup's reads and before the account
        is read or the order is sent.

        A failure of the order's POST after it was sent, except a 4xx refusal, doesn't mean nothing
        was placed, and the exception says so: a 5xx, a timeout or a dropped connection in a note,
        an unreadable answer in its message. Read the open orders and the recent order history
        (``get_all_option_orders``) before trying again. An order that filled is no longer open, so
        the open orders alone won't show it.

        Args:
            option_id: The option's id.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"debit"`` for a buy.
            price: The limit price per share of the option.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: A number is ``None``, a ``float``, a ``bool`` or another refused type, or a
                choice or ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: A value an argument check above refuses, before anything is sent; a
                price off the option's tick, before the order is sent.
            OptionNotFoundError: No option has that id; no order is sent.
            InactiveOptionError: ``position_effect`` is ``"open"`` and the option's ``state`` isn't
                ``"active"``; no order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``state``; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` carries Robinhood's status and body, ``RequestTimeoutError``
                a timeout, ``ConnectionFailedError`` a failed connection. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
        """
        return self._run(
            place_single_leg(
                self._state,
                single_leg_order(
                    "buy",
                    "limit",
                    IdTarget(option_id),
                    SingleLegArgs(
                        quantity=quantity,
                        position_effect=position_effect,
                        credit_or_debit=credit_or_debit,
                        limit_price=("price", price),
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
            )
        )

    @requires_login
    def order_sell_option_limit_by_id(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        option_id: str,
        quantity: Decimal | str | int,
        position_effect: str,
        credit_or_debit: str,
        price: Decimal | str | int,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
    ) -> OptionOrder:
        """Sell one option, named by its option id, with a limit order.

        The option is the one the option lookup reads for ``option_id``, which it checks before its
        first request; when Robinhood knows no option by that id, ``OptionNotFoundError`` is raised
        and no order is sent. With ``position_effect="close"``, the order is sent whatever the
        option's ``state``, for Robinhood to accept or refuse.

        The indexes SPX, NDX, VIX, RUT and XSP are taken too: ``option_id`` may be an index option's
        id, read by id like any other option's, with no index request. An index option's price is
        checked on that option's own ticks, as any option's is.

        Each price must be a positive whole number of cents and a multiple of the option's tick: of
        its ``below_tick`` for a price under its ``cutoff_price``, and of its ``above_tick`` at or
        above it. Where the option gives no tick for the price, a whole number of cents is the whole
        rule. The library never rounds a price: one off its tick is refused, and each price is sent
        exactly as given.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest must pass ``time_in_force="gtc"`` (good till cancelled).

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Every argument but the tick is checked before the first request. Each number (``quantity``,
        ``price``) must be a ``Decimal``, a ``str`` or an ``int``; a ``float`` or a ``bool`` raises
        ``TypeError``. ``quantity`` must be a positive whole number of contracts;
        ``position_effect`` must be ``"open"`` or ``"close"``; ``credit_or_debit`` must be
        ``"credit"`` or ``"debit"``, and a buy marked ``"credit"`` or a sell marked ``"debit"`` is
        refused, since a buy pays a premium and a sell receives one; ``time_in_force`` must be
        ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``. A choice that isn't a ``str`` raises
        ``TypeError``. ``account_number``, when given, must be ASCII letters and digits. The tick
        check needs the option's record, so it runs after the lookup's reads and before the account
        is read or the order is sent.

        A failure of the order's POST after it was sent, except a 4xx refusal, doesn't mean nothing
        was placed, and the exception says so: a 5xx, a timeout or a dropped connection in a note,
        an unreadable answer in its message. Read the open orders and the recent order history
        (``get_all_option_orders``) before trying again. An order that filled is no longer open, so
        the open orders alone won't show it.

        Args:
            option_id: The option's id.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"credit"`` for a sell.
            price: The limit price per share of the option.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: A number is ``None``, a ``float``, a ``bool`` or another refused type, or a
                choice or ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: A value an argument check above refuses, before anything is sent; a
                price off the option's tick, before the order is sent.
            OptionNotFoundError: No option has that id; no order is sent.
            InactiveOptionError: ``position_effect`` is ``"open"`` and the option's ``state`` isn't
                ``"active"``; no order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``state``; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` carries Robinhood's status and body, ``RequestTimeoutError``
                a timeout, ``ConnectionFailedError`` a failed connection. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
        """
        return self._run(
            place_single_leg(
                self._state,
                single_leg_order(
                    "sell",
                    "limit",
                    IdTarget(option_id),
                    SingleLegArgs(
                        quantity=quantity,
                        position_effect=position_effect,
                        credit_or_debit=credit_or_debit,
                        limit_price=("price", price),
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
            )
        )

    @requires_login
    def order_buy_option_stop_limit_by_id(  # noqa: PLR0913, PLR0917 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        option_id: str,
        quantity: Decimal | str | int,
        position_effect: str,
        credit_or_debit: str,
        limit_price: Decimal | str | int,
        stop_price: Decimal | str | int,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
    ) -> OptionOrder:
        """Buy one option, named by its option id, with a stop-limit order.

        The option is the one the option lookup reads for ``option_id``, which it checks before its
        first request; when Robinhood knows no option by that id, ``OptionNotFoundError`` is raised
        and no order is sent. With ``position_effect="close"``, the order is sent whatever the
        option's ``state``, for Robinhood to accept or refuse.

        The indexes SPX, NDX, VIX, RUT and XSP are taken too: ``option_id`` may be an index option's
        id, read by id like any other option's, with no index request. An index option's price is
        checked on that option's own ticks, as any option's is.

        Each price must be a positive whole number of cents and a multiple of the option's tick: of
        its ``below_tick`` for a price under its ``cutoff_price``, and of its ``above_tick`` at or
        above it. Where the option gives no tick for the price, a whole number of cents is the whole
        rule. The library never rounds a price: one off its tick is refused, and each price is sent
        exactly as given. The limit price and the stop price are each checked against the tick of
        their own band.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest, a protective stop-limit included, must pass
        ``time_in_force="gtc"`` (good till cancelled).

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Every argument but the tick is checked before the first request. Each number (``quantity``,
        ``limit_price``, ``stop_price``) must be a ``Decimal``, a ``str`` or an ``int``; a ``float``
        or a ``bool`` raises ``TypeError``. ``quantity`` must be a positive whole number of
        contracts; ``position_effect`` must be ``"open"`` or ``"close"``; ``credit_or_debit`` must
        be ``"credit"`` or ``"debit"``, and a buy marked ``"credit"`` or a sell marked ``"debit"``
        is refused, since a buy pays a premium and a sell receives one; ``time_in_force`` must be
        ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``. A choice that isn't a ``str`` raises
        ``TypeError``. ``account_number``, when given, must be ASCII letters and digits. The tick
        check needs the option's record, so it runs after the lookup's reads and before the account
        is read or the order is sent.

        A failure of the order's POST after it was sent, except a 4xx refusal, doesn't mean nothing
        was placed, and the exception says so: a 5xx, a timeout or a dropped connection in a note,
        an unreadable answer in its message. Read the open orders and the recent order history
        (``get_all_option_orders``) before trying again. An order that filled is no longer open, so
        the open orders alone won't show it.

        Args:
            option_id: The option's id.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"debit"`` for a buy.
            limit_price: The limit price per share of the option, once triggered.
            stop_price: The price that triggers the order.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: A number is ``None``, a ``float``, a ``bool`` or another refused type, or a
                choice or ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: A value an argument check above refuses, before anything is sent; a
                price off the option's tick, before the order is sent.
            OptionNotFoundError: No option has that id; no order is sent.
            InactiveOptionError: ``position_effect`` is ``"open"`` and the option's ``state`` isn't
                ``"active"``; no order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``state``; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` carries Robinhood's status and body, ``RequestTimeoutError``
                a timeout, ``ConnectionFailedError`` a failed connection. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
        """
        return self._run(
            place_single_leg(
                self._state,
                single_leg_order(
                    "buy",
                    "stop_limit",
                    IdTarget(option_id),
                    SingleLegArgs(
                        quantity=quantity,
                        position_effect=position_effect,
                        credit_or_debit=credit_or_debit,
                        limit_price=("limit_price", limit_price),
                        stop_price=("stop_price", stop_price),
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
            )
        )

    @requires_login
    def order_sell_option_stop_limit_by_id(  # noqa: PLR0913, PLR0917 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        option_id: str,
        quantity: Decimal | str | int,
        position_effect: str,
        credit_or_debit: str,
        limit_price: Decimal | str | int,
        stop_price: Decimal | str | int,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
    ) -> OptionOrder:
        """Sell one option, named by its option id, with a stop-limit order.

        The option is the one the option lookup reads for ``option_id``, which it checks before its
        first request; when Robinhood knows no option by that id, ``OptionNotFoundError`` is raised
        and no order is sent. With ``position_effect="close"``, the order is sent whatever the
        option's ``state``, for Robinhood to accept or refuse.

        The indexes SPX, NDX, VIX, RUT and XSP are taken too: ``option_id`` may be an index option's
        id, read by id like any other option's, with no index request. An index option's price is
        checked on that option's own ticks, as any option's is.

        Each price must be a positive whole number of cents and a multiple of the option's tick: of
        its ``below_tick`` for a price under its ``cutoff_price``, and of its ``above_tick`` at or
        above it. Where the option gives no tick for the price, a whole number of cents is the whole
        rule. The library never rounds a price: one off its tick is refused, and each price is sent
        exactly as given. The limit price and the stop price are each checked against the tick of
        their own band.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest, a protective stop-limit included, must pass
        ``time_in_force="gtc"`` (good till cancelled).

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Every argument but the tick is checked before the first request. Each number (``quantity``,
        ``limit_price``, ``stop_price``) must be a ``Decimal``, a ``str`` or an ``int``; a ``float``
        or a ``bool`` raises ``TypeError``. ``quantity`` must be a positive whole number of
        contracts; ``position_effect`` must be ``"open"`` or ``"close"``; ``credit_or_debit`` must
        be ``"credit"`` or ``"debit"``, and a buy marked ``"credit"`` or a sell marked ``"debit"``
        is refused, since a buy pays a premium and a sell receives one; ``time_in_force`` must be
        ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``. A choice that isn't a ``str`` raises
        ``TypeError``. ``account_number``, when given, must be ASCII letters and digits. The tick
        check needs the option's record, so it runs after the lookup's reads and before the account
        is read or the order is sent.

        A failure of the order's POST after it was sent, except a 4xx refusal, doesn't mean nothing
        was placed, and the exception says so: a 5xx, a timeout or a dropped connection in a note,
        an unreadable answer in its message. Read the open orders and the recent order history
        (``get_all_option_orders``) before trying again. An order that filled is no longer open, so
        the open orders alone won't show it.

        Args:
            option_id: The option's id.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"credit"`` for a sell.
            limit_price: The limit price per share of the option, once triggered.
            stop_price: The price that triggers the order.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: A number is ``None``, a ``float``, a ``bool`` or another refused type, or a
                choice or ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: A value an argument check above refuses, before anything is sent; a
                price off the option's tick, before the order is sent.
            OptionNotFoundError: No option has that id; no order is sent.
            InactiveOptionError: ``position_effect`` is ``"open"`` and the option's ``state`` isn't
                ``"active"``; no order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``state``; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` carries Robinhood's status and body, ``RequestTimeoutError``
                a timeout, ``ConnectionFailedError`` a failed connection. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
        """
        return self._run(
            place_single_leg(
                self._state,
                single_leg_order(
                    "sell",
                    "stop_limit",
                    IdTarget(option_id),
                    SingleLegArgs(
                        quantity=quantity,
                        position_effect=position_effect,
                        credit_or_debit=credit_or_debit,
                        limit_price=("limit_price", limit_price),
                        stop_price=("stop_price", stop_price),
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
            )
        )

    @requires_login
    def order_buy_option_market_by_id(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        option_id: str,
        quantity: Decimal | str | int,
        position_effect: str,
        credit_or_debit: str,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
    ) -> OptionOrder:
        """Buy one option, named by its option id, at the market price, with a market order.

        The option is the one the option lookup reads for ``option_id``, which it checks before its
        first request; when Robinhood knows no option by that id, ``OptionNotFoundError`` is raised
        and no order is sent. With ``position_effect="close"``, the order is sent whatever the
        option's ``state``, for Robinhood to accept or refuse.

        The indexes SPX, NDX, VIX, RUT and XSP are taken too: ``option_id`` may be an index option's
        id, read by id like any other option's, with no index request.

        The order is sent as a market order with no price of the library's own: no limit, collar or
        price is added, and it fills at the market price. It defaults to good-for-day
        (``time_in_force="gfd"``), and ``"gtc"`` is refused for it.

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Every argument is checked before the first request. Each number (``quantity``) must be a
        ``Decimal``, a ``str`` or an ``int``; a ``float`` or a ``bool`` raises ``TypeError``.
        ``quantity`` must be a positive whole number of contracts; ``position_effect`` must be
        ``"open"`` or ``"close"``; ``credit_or_debit`` must be ``"credit"`` or ``"debit"``, and a
        buy marked ``"credit"`` or a sell marked ``"debit"`` is refused, since a buy pays a premium
        and a sell receives one; ``time_in_force`` must be ``"gfd"``, ``"ioc"`` or ``"opg"``. A
        choice that isn't a ``str`` raises ``TypeError``. ``account_number``, when given, must be
        ASCII letters and digits.

        A failure of the order's POST after it was sent, except a 4xx refusal, doesn't mean nothing
        was placed, and the exception says so: a 5xx, a timeout or a dropped connection in a note,
        an unreadable answer in its message. Read the open orders and the recent order history
        (``get_all_option_orders``) before trying again. An order that filled is no longer open, so
        the open orders alone won't show it.

        Args:
            option_id: The option's id.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"debit"`` for a buy.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: A number is ``None``, a ``float``, a ``bool`` or another refused type, or a
                choice or ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: A value an argument check above refuses, before anything is sent.
            OptionNotFoundError: No option has that id; no order is sent.
            InactiveOptionError: ``position_effect`` is ``"open"`` and the option's ``state`` isn't
                ``"active"``; no order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``state``; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` carries Robinhood's status and body, ``RequestTimeoutError``
                a timeout, ``ConnectionFailedError`` a failed connection. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
        """
        return self._run(
            place_single_leg(
                self._state,
                single_leg_order(
                    "buy",
                    "market",
                    IdTarget(option_id),
                    SingleLegArgs(
                        quantity=quantity,
                        position_effect=position_effect,
                        credit_or_debit=credit_or_debit,
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
            )
        )

    @requires_login
    def order_sell_option_market_by_id(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        option_id: str,
        quantity: Decimal | str | int,
        position_effect: str,
        credit_or_debit: str,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
    ) -> OptionOrder:
        """Sell one option, named by its option id, at the market price, with a market order.

        The option is the one the option lookup reads for ``option_id``, which it checks before its
        first request; when Robinhood knows no option by that id, ``OptionNotFoundError`` is raised
        and no order is sent. With ``position_effect="close"``, the order is sent whatever the
        option's ``state``, for Robinhood to accept or refuse.

        The indexes SPX, NDX, VIX, RUT and XSP are taken too: ``option_id`` may be an index option's
        id, read by id like any other option's, with no index request.

        The order is sent as a market order with no price of the library's own: no limit, collar or
        price is added, and it fills at the market price. It defaults to good-for-day
        (``time_in_force="gfd"``), and ``"gtc"`` is refused for it.

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Every argument is checked before the first request. Each number (``quantity``) must be a
        ``Decimal``, a ``str`` or an ``int``; a ``float`` or a ``bool`` raises ``TypeError``.
        ``quantity`` must be a positive whole number of contracts; ``position_effect`` must be
        ``"open"`` or ``"close"``; ``credit_or_debit`` must be ``"credit"`` or ``"debit"``, and a
        buy marked ``"credit"`` or a sell marked ``"debit"`` is refused, since a buy pays a premium
        and a sell receives one; ``time_in_force`` must be ``"gfd"``, ``"ioc"`` or ``"opg"``. A
        choice that isn't a ``str`` raises ``TypeError``. ``account_number``, when given, must be
        ASCII letters and digits.

        A failure of the order's POST after it was sent, except a 4xx refusal, doesn't mean nothing
        was placed, and the exception says so: a 5xx, a timeout or a dropped connection in a note,
        an unreadable answer in its message. Read the open orders and the recent order history
        (``get_all_option_orders``) before trying again. An order that filled is no longer open, so
        the open orders alone won't show it.

        Args:
            option_id: The option's id.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"credit"`` for a sell.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: A number is ``None``, a ``float``, a ``bool`` or another refused type, or a
                choice or ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: A value an argument check above refuses, before anything is sent.
            OptionNotFoundError: No option has that id; no order is sent.
            InactiveOptionError: ``position_effect`` is ``"open"`` and the option's ``state`` isn't
                ``"active"``; no order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``state``; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` carries Robinhood's status and body, ``RequestTimeoutError``
                a timeout, ``ConnectionFailedError`` a failed connection. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
        """
        return self._run(
            place_single_leg(
                self._state,
                single_leg_order(
                    "sell",
                    "market",
                    IdTarget(option_id),
                    SingleLegArgs(
                        quantity=quantity,
                        position_effect=position_effect,
                        credit_or_debit=credit_or_debit,
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
            )
        )


class AsyncMethods(AsyncCore):
    """The single-leg option order methods on ``AsyncClient``, as coroutines."""

    @requires_login
    async def order_buy_option_limit(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        position_effect: str,
        credit_or_debit: str,
        price: Decimal | str | int,
        *,
        expiration_date: str | datetime.date,
        strike: Decimal | str | int,
        option_type: str,
        account_number: str | None = None,
        time_in_force: str = "gfd",
    ) -> OptionOrder:
        """Buy one option, named by its contract, with a limit order.

        The option is the one the option lookup finds for ``symbol``, ``expiration_date``,
        ``strike`` and ``option_type``; the lookup checks the symbol before its first
        request. When no option matches, or several do, or the symbol has no tradable chain or is
        unknown, the lookup's error is raised (``OptionNotFoundError``, ``AmbiguousOptionError``,
        ``NoTradableChainError``, ``UnknownSymbolError``) and no order is sent.

        ``expiration_date`` is a ``datetime.date`` or a ``"YYYY-MM-DD"`` string naming a day
        that exists, and is sent as ``YYYY-MM-DD``; a string in another form raises ``ValueError``.
        A ``datetime`` raises ``TypeError``: the day it falls on depends on its time zone, so pass
        its ``.date()`` or a string.

        The indexes SPX, NDX, VIX, RUT and XSP are taken too: ``symbol`` may be one of them, and the
        lookup finds its option on the chains the index's record lists. A contract two of an index's
        chains list raises ``AmbiguousOptionError``; order it by its id with
        ``order_buy_option_limit_by_id`` instead. An index option's price is checked on that
        option's own ticks, as any option's is.

        Each price must be a positive whole number of cents and a multiple of the option's tick: of
        its ``below_tick`` for a price under its ``cutoff_price``, and of its ``above_tick`` at or
        above it. Where the option gives no tick for the price, a whole number of cents is the whole
        rule. The library never rounds a price: one off its tick is refused, and each price is sent
        exactly as given.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest must pass ``time_in_force="gtc"`` (good till cancelled).

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Every argument but the tick is checked before the first request. Each number (``quantity``,
        ``price``, ``strike``) must be a ``Decimal``, a ``str`` or an ``int``; a ``float`` or a
        ``bool`` raises ``TypeError``. ``quantity`` must be a positive whole number of contracts;
        ``position_effect`` must be ``"open"`` or ``"close"``; ``credit_or_debit`` must be
        ``"credit"`` or ``"debit"``, and a buy marked ``"credit"`` or a sell marked ``"debit"`` is
        refused, since a buy pays a premium and a sell receives one; ``option_type`` must be
        ``"call"`` or ``"put"``; ``time_in_force`` must be ``"gtc"``, ``"gfd"``, ``"ioc"`` or
        ``"opg"``. A choice that isn't a ``str`` raises ``TypeError``. ``account_number``, when
        given, must be ASCII letters and digits. The tick check needs the option's record, so it
        runs after the lookup's reads and before the account is read or the order is sent.

        A failure of the order's POST after it was sent, except a 4xx refusal, doesn't mean nothing
        was placed, and the exception says so: a 5xx, a timeout or a dropped connection in a note,
        an unreadable answer in its message. Read the open orders and the recent order history
        (``get_all_option_orders``) before trying again. An order that filled is no longer open, so
        the open orders alone won't show it.

        Args:
            symbol: The underlying's symbol; trimmed and upper-cased by the lookup.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"debit"`` for a buy.
            price: The limit price per share of the option.
            expiration_date: The option's expiration date, a ``datetime.date`` or a
                ``"YYYY-MM-DD"`` string.
            strike: The option's strike price.
            option_type: ``"call"`` or ``"put"``.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: A number is ``None``, a ``float``, a ``bool`` or another refused type, or a
                choice or ``account_number`` isn't a ``str``, or ``expiration_date`` is a
                ``datetime`` or neither a ``datetime.date`` nor a ``str``; nothing is sent.
            ValueError: A value an argument check above refuses, before anything is sent; a
                price off the option's tick, before the order is sent.
            OptionNotFoundError: No option matches the contract; no order is sent.
            AmbiguousOptionError: Several options match the contract; no order is sent.
            NoTradableChainError: The symbol has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            IncompleteResponseError: The option's record has no URL; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` carries Robinhood's status and body, ``RequestTimeoutError``
                a timeout, ``ConnectionFailedError`` a failed connection. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
        """
        return await self._run(
            place_single_leg(
                self._state,
                single_leg_order(
                    "buy",
                    "limit",
                    RawContract(symbol, expiration_date, strike, option_type),
                    SingleLegArgs(
                        quantity=quantity,
                        position_effect=position_effect,
                        credit_or_debit=credit_or_debit,
                        limit_price=("price", price),
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
            )
        )

    @requires_login
    async def order_sell_option_limit(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        position_effect: str,
        credit_or_debit: str,
        price: Decimal | str | int,
        *,
        expiration_date: str | datetime.date,
        strike: Decimal | str | int,
        option_type: str,
        account_number: str | None = None,
        time_in_force: str = "gfd",
    ) -> OptionOrder:
        """Sell one option, named by its contract, with a limit order.

        The option is the one the option lookup finds for ``symbol``, ``expiration_date``,
        ``strike`` and ``option_type``; the lookup checks the symbol before its first
        request. When no option matches, or several do, or the symbol has no tradable chain or is
        unknown, the lookup's error is raised (``OptionNotFoundError``, ``AmbiguousOptionError``,
        ``NoTradableChainError``, ``UnknownSymbolError``) and no order is sent.

        ``expiration_date`` is a ``datetime.date`` or a ``"YYYY-MM-DD"`` string naming a day
        that exists, and is sent as ``YYYY-MM-DD``; a string in another form raises ``ValueError``.
        A ``datetime`` raises ``TypeError``: the day it falls on depends on its time zone, so pass
        its ``.date()`` or a string.

        The indexes SPX, NDX, VIX, RUT and XSP are taken too: ``symbol`` may be one of them, and the
        lookup finds its option on the chains the index's record lists. A contract two of an index's
        chains list raises ``AmbiguousOptionError``; order it by its id with
        ``order_sell_option_limit_by_id`` instead. An index option's price is checked on that
        option's own ticks, as any option's is.

        Each price must be a positive whole number of cents and a multiple of the option's tick: of
        its ``below_tick`` for a price under its ``cutoff_price``, and of its ``above_tick`` at or
        above it. Where the option gives no tick for the price, a whole number of cents is the whole
        rule. The library never rounds a price: one off its tick is refused, and each price is sent
        exactly as given.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest must pass ``time_in_force="gtc"`` (good till cancelled).

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Every argument but the tick is checked before the first request. Each number (``quantity``,
        ``price``, ``strike``) must be a ``Decimal``, a ``str`` or an ``int``; a ``float`` or a
        ``bool`` raises ``TypeError``. ``quantity`` must be a positive whole number of contracts;
        ``position_effect`` must be ``"open"`` or ``"close"``; ``credit_or_debit`` must be
        ``"credit"`` or ``"debit"``, and a buy marked ``"credit"`` or a sell marked ``"debit"`` is
        refused, since a buy pays a premium and a sell receives one; ``option_type`` must be
        ``"call"`` or ``"put"``; ``time_in_force`` must be ``"gtc"``, ``"gfd"``, ``"ioc"`` or
        ``"opg"``. A choice that isn't a ``str`` raises ``TypeError``. ``account_number``, when
        given, must be ASCII letters and digits. The tick check needs the option's record, so it
        runs after the lookup's reads and before the account is read or the order is sent.

        A failure of the order's POST after it was sent, except a 4xx refusal, doesn't mean nothing
        was placed, and the exception says so: a 5xx, a timeout or a dropped connection in a note,
        an unreadable answer in its message. Read the open orders and the recent order history
        (``get_all_option_orders``) before trying again. An order that filled is no longer open, so
        the open orders alone won't show it.

        Args:
            symbol: The underlying's symbol; trimmed and upper-cased by the lookup.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"credit"`` for a sell.
            price: The limit price per share of the option.
            expiration_date: The option's expiration date, a ``datetime.date`` or a
                ``"YYYY-MM-DD"`` string.
            strike: The option's strike price.
            option_type: ``"call"`` or ``"put"``.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: A number is ``None``, a ``float``, a ``bool`` or another refused type, or a
                choice or ``account_number`` isn't a ``str``, or ``expiration_date`` is a
                ``datetime`` or neither a ``datetime.date`` nor a ``str``; nothing is sent.
            ValueError: A value an argument check above refuses, before anything is sent; a
                price off the option's tick, before the order is sent.
            OptionNotFoundError: No option matches the contract; no order is sent.
            AmbiguousOptionError: Several options match the contract; no order is sent.
            NoTradableChainError: The symbol has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            IncompleteResponseError: The option's record has no URL; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` carries Robinhood's status and body, ``RequestTimeoutError``
                a timeout, ``ConnectionFailedError`` a failed connection. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
        """
        return await self._run(
            place_single_leg(
                self._state,
                single_leg_order(
                    "sell",
                    "limit",
                    RawContract(symbol, expiration_date, strike, option_type),
                    SingleLegArgs(
                        quantity=quantity,
                        position_effect=position_effect,
                        credit_or_debit=credit_or_debit,
                        limit_price=("price", price),
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
            )
        )

    @requires_login
    async def order_buy_option_stop_limit(  # noqa: PLR0913, PLR0917 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        position_effect: str,
        credit_or_debit: str,
        limit_price: Decimal | str | int,
        stop_price: Decimal | str | int,
        *,
        expiration_date: str | datetime.date,
        strike: Decimal | str | int,
        option_type: str,
        account_number: str | None = None,
        time_in_force: str = "gfd",
    ) -> OptionOrder:
        """Buy one option, named by its contract, with a stop-limit order.

        The option is the one the option lookup finds for ``symbol``, ``expiration_date``,
        ``strike`` and ``option_type``; the lookup checks the symbol before its first
        request. When no option matches, or several do, or the symbol has no tradable chain or is
        unknown, the lookup's error is raised (``OptionNotFoundError``, ``AmbiguousOptionError``,
        ``NoTradableChainError``, ``UnknownSymbolError``) and no order is sent.

        ``expiration_date`` is a ``datetime.date`` or a ``"YYYY-MM-DD"`` string naming a day
        that exists, and is sent as ``YYYY-MM-DD``; a string in another form raises ``ValueError``.
        A ``datetime`` raises ``TypeError``: the day it falls on depends on its time zone, so pass
        its ``.date()`` or a string.

        The indexes SPX, NDX, VIX, RUT and XSP are taken too: ``symbol`` may be one of them, and the
        lookup finds its option on the chains the index's record lists. A contract two of an index's
        chains list raises ``AmbiguousOptionError``; order it by its id with
        ``order_buy_option_stop_limit_by_id`` instead. An index option's price is checked on that
        option's own ticks, as any option's is.

        Each price must be a positive whole number of cents and a multiple of the option's tick: of
        its ``below_tick`` for a price under its ``cutoff_price``, and of its ``above_tick`` at or
        above it. Where the option gives no tick for the price, a whole number of cents is the whole
        rule. The library never rounds a price: one off its tick is refused, and each price is sent
        exactly as given. The limit price and the stop price are each checked against the tick of
        their own band.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest, a protective stop-limit included, must pass
        ``time_in_force="gtc"`` (good till cancelled).

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Every argument but the tick is checked before the first request. Each number (``quantity``,
        ``limit_price``, ``stop_price``, ``strike``) must be a ``Decimal``, a ``str`` or an ``int``;
        a ``float`` or a ``bool`` raises ``TypeError``. ``quantity`` must be a positive whole number
        of contracts; ``position_effect`` must be ``"open"`` or ``"close"``; ``credit_or_debit``
        must be ``"credit"`` or ``"debit"``, and a buy marked ``"credit"`` or a sell marked
        ``"debit"`` is refused, since a buy pays a premium and a sell receives one; ``option_type``
        must be ``"call"`` or ``"put"``; ``time_in_force`` must be ``"gtc"``, ``"gfd"``, ``"ioc"``
        or ``"opg"``. A choice that isn't a ``str`` raises ``TypeError``. ``account_number``, when
        given, must be ASCII letters and digits. The tick check needs the option's record, so it
        runs after the lookup's reads and before the account is read or the order is sent.

        A failure of the order's POST after it was sent, except a 4xx refusal, doesn't mean nothing
        was placed, and the exception says so: a 5xx, a timeout or a dropped connection in a note,
        an unreadable answer in its message. Read the open orders and the recent order history
        (``get_all_option_orders``) before trying again. An order that filled is no longer open, so
        the open orders alone won't show it.

        Args:
            symbol: The underlying's symbol; trimmed and upper-cased by the lookup.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"debit"`` for a buy.
            limit_price: The limit price per share of the option, once triggered.
            stop_price: The price that triggers the order.
            expiration_date: The option's expiration date, a ``datetime.date`` or a
                ``"YYYY-MM-DD"`` string.
            strike: The option's strike price.
            option_type: ``"call"`` or ``"put"``.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: A number is ``None``, a ``float``, a ``bool`` or another refused type, or a
                choice or ``account_number`` isn't a ``str``, or ``expiration_date`` is a
                ``datetime`` or neither a ``datetime.date`` nor a ``str``; nothing is sent.
            ValueError: A value an argument check above refuses, before anything is sent; a
                price off the option's tick, before the order is sent.
            OptionNotFoundError: No option matches the contract; no order is sent.
            AmbiguousOptionError: Several options match the contract; no order is sent.
            NoTradableChainError: The symbol has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            IncompleteResponseError: The option's record has no URL; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` carries Robinhood's status and body, ``RequestTimeoutError``
                a timeout, ``ConnectionFailedError`` a failed connection. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
        """
        return await self._run(
            place_single_leg(
                self._state,
                single_leg_order(
                    "buy",
                    "stop_limit",
                    RawContract(symbol, expiration_date, strike, option_type),
                    SingleLegArgs(
                        quantity=quantity,
                        position_effect=position_effect,
                        credit_or_debit=credit_or_debit,
                        limit_price=("limit_price", limit_price),
                        stop_price=("stop_price", stop_price),
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
            )
        )

    @requires_login
    async def order_sell_option_stop_limit(  # noqa: PLR0913, PLR0917 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        position_effect: str,
        credit_or_debit: str,
        limit_price: Decimal | str | int,
        stop_price: Decimal | str | int,
        *,
        expiration_date: str | datetime.date,
        strike: Decimal | str | int,
        option_type: str,
        account_number: str | None = None,
        time_in_force: str = "gfd",
    ) -> OptionOrder:
        """Sell one option, named by its contract, with a stop-limit order.

        The option is the one the option lookup finds for ``symbol``, ``expiration_date``,
        ``strike`` and ``option_type``; the lookup checks the symbol before its first
        request. When no option matches, or several do, or the symbol has no tradable chain or is
        unknown, the lookup's error is raised (``OptionNotFoundError``, ``AmbiguousOptionError``,
        ``NoTradableChainError``, ``UnknownSymbolError``) and no order is sent.

        ``expiration_date`` is a ``datetime.date`` or a ``"YYYY-MM-DD"`` string naming a day
        that exists, and is sent as ``YYYY-MM-DD``; a string in another form raises ``ValueError``.
        A ``datetime`` raises ``TypeError``: the day it falls on depends on its time zone, so pass
        its ``.date()`` or a string.

        The indexes SPX, NDX, VIX, RUT and XSP are taken too: ``symbol`` may be one of them, and the
        lookup finds its option on the chains the index's record lists. A contract two of an index's
        chains list raises ``AmbiguousOptionError``; order it by its id with
        ``order_sell_option_stop_limit_by_id`` instead. An index option's price is checked on that
        option's own ticks, as any option's is.

        Each price must be a positive whole number of cents and a multiple of the option's tick: of
        its ``below_tick`` for a price under its ``cutoff_price``, and of its ``above_tick`` at or
        above it. Where the option gives no tick for the price, a whole number of cents is the whole
        rule. The library never rounds a price: one off its tick is refused, and each price is sent
        exactly as given. The limit price and the stop price are each checked against the tick of
        their own band.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest, a protective stop-limit included, must pass
        ``time_in_force="gtc"`` (good till cancelled).

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Every argument but the tick is checked before the first request. Each number (``quantity``,
        ``limit_price``, ``stop_price``, ``strike``) must be a ``Decimal``, a ``str`` or an ``int``;
        a ``float`` or a ``bool`` raises ``TypeError``. ``quantity`` must be a positive whole number
        of contracts; ``position_effect`` must be ``"open"`` or ``"close"``; ``credit_or_debit``
        must be ``"credit"`` or ``"debit"``, and a buy marked ``"credit"`` or a sell marked
        ``"debit"`` is refused, since a buy pays a premium and a sell receives one; ``option_type``
        must be ``"call"`` or ``"put"``; ``time_in_force`` must be ``"gtc"``, ``"gfd"``, ``"ioc"``
        or ``"opg"``. A choice that isn't a ``str`` raises ``TypeError``. ``account_number``, when
        given, must be ASCII letters and digits. The tick check needs the option's record, so it
        runs after the lookup's reads and before the account is read or the order is sent.

        A failure of the order's POST after it was sent, except a 4xx refusal, doesn't mean nothing
        was placed, and the exception says so: a 5xx, a timeout or a dropped connection in a note,
        an unreadable answer in its message. Read the open orders and the recent order history
        (``get_all_option_orders``) before trying again. An order that filled is no longer open, so
        the open orders alone won't show it.

        Args:
            symbol: The underlying's symbol; trimmed and upper-cased by the lookup.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"credit"`` for a sell.
            limit_price: The limit price per share of the option, once triggered.
            stop_price: The price that triggers the order.
            expiration_date: The option's expiration date, a ``datetime.date`` or a
                ``"YYYY-MM-DD"`` string.
            strike: The option's strike price.
            option_type: ``"call"`` or ``"put"``.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: A number is ``None``, a ``float``, a ``bool`` or another refused type, or a
                choice or ``account_number`` isn't a ``str``, or ``expiration_date`` is a
                ``datetime`` or neither a ``datetime.date`` nor a ``str``; nothing is sent.
            ValueError: A value an argument check above refuses, before anything is sent; a
                price off the option's tick, before the order is sent.
            OptionNotFoundError: No option matches the contract; no order is sent.
            AmbiguousOptionError: Several options match the contract; no order is sent.
            NoTradableChainError: The symbol has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            IncompleteResponseError: The option's record has no URL; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` carries Robinhood's status and body, ``RequestTimeoutError``
                a timeout, ``ConnectionFailedError`` a failed connection. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
        """
        return await self._run(
            place_single_leg(
                self._state,
                single_leg_order(
                    "sell",
                    "stop_limit",
                    RawContract(symbol, expiration_date, strike, option_type),
                    SingleLegArgs(
                        quantity=quantity,
                        position_effect=position_effect,
                        credit_or_debit=credit_or_debit,
                        limit_price=("limit_price", limit_price),
                        stop_price=("stop_price", stop_price),
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
            )
        )

    @requires_login
    async def order_buy_option_market(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        position_effect: str,
        credit_or_debit: str,
        *,
        expiration_date: str | datetime.date,
        strike: Decimal | str | int,
        option_type: str,
        account_number: str | None = None,
        time_in_force: str = "gfd",
    ) -> OptionOrder:
        """Buy one option, named by its contract, at the market price, with a market order.

        The option is the one the option lookup finds for ``symbol``, ``expiration_date``,
        ``strike`` and ``option_type``; the lookup checks the symbol before its first
        request. When no option matches, or several do, or the symbol has no tradable chain or is
        unknown, the lookup's error is raised (``OptionNotFoundError``, ``AmbiguousOptionError``,
        ``NoTradableChainError``, ``UnknownSymbolError``) and no order is sent.

        ``expiration_date`` is a ``datetime.date`` or a ``"YYYY-MM-DD"`` string naming a day
        that exists, and is sent as ``YYYY-MM-DD``; a string in another form raises ``ValueError``.
        A ``datetime`` raises ``TypeError``: the day it falls on depends on its time zone, so pass
        its ``.date()`` or a string.

        The indexes SPX, NDX, VIX, RUT and XSP are taken too: ``symbol`` may be one of them, and the
        lookup finds its option on the chains the index's record lists. A contract two of an index's
        chains list raises ``AmbiguousOptionError``; order it by its id with
        ``order_buy_option_market_by_id`` instead.

        The order is sent as a market order with no price of the library's own: no limit, collar or
        price is added, and it fills at the market price. It defaults to good-for-day
        (``time_in_force="gfd"``), and ``"gtc"`` is refused for it.

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Every argument is checked before the first request. Each number (``quantity`` and
        ``strike``) must be a ``Decimal``, a ``str`` or an ``int``; a ``float`` or a ``bool`` raises
        ``TypeError``. ``quantity`` must be a positive whole number of contracts;
        ``position_effect`` must be ``"open"`` or ``"close"``; ``credit_or_debit`` must be
        ``"credit"`` or ``"debit"``, and a buy marked ``"credit"`` or a sell marked ``"debit"`` is
        refused, since a buy pays a premium and a sell receives one; ``option_type`` must be
        ``"call"`` or ``"put"``; ``time_in_force`` must be ``"gfd"``, ``"ioc"`` or ``"opg"``. A
        choice that isn't a ``str`` raises ``TypeError``. ``account_number``, when given, must be
        ASCII letters and digits.

        A failure of the order's POST after it was sent, except a 4xx refusal, doesn't mean nothing
        was placed, and the exception says so: a 5xx, a timeout or a dropped connection in a note,
        an unreadable answer in its message. Read the open orders and the recent order history
        (``get_all_option_orders``) before trying again. An order that filled is no longer open, so
        the open orders alone won't show it.

        Args:
            symbol: The underlying's symbol; trimmed and upper-cased by the lookup.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"debit"`` for a buy.
            expiration_date: The option's expiration date, a ``datetime.date`` or a
                ``"YYYY-MM-DD"`` string.
            strike: The option's strike price.
            option_type: ``"call"`` or ``"put"``.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: A number is ``None``, a ``float``, a ``bool`` or another refused type, or a
                choice or ``account_number`` isn't a ``str``, or ``expiration_date`` is a
                ``datetime`` or neither a ``datetime.date`` nor a ``str``; nothing is sent.
            ValueError: A value an argument check above refuses, before anything is sent.
            OptionNotFoundError: No option matches the contract; no order is sent.
            AmbiguousOptionError: Several options match the contract; no order is sent.
            NoTradableChainError: The symbol has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            IncompleteResponseError: The option's record has no URL; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` carries Robinhood's status and body, ``RequestTimeoutError``
                a timeout, ``ConnectionFailedError`` a failed connection. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
        """
        return await self._run(
            place_single_leg(
                self._state,
                single_leg_order(
                    "buy",
                    "market",
                    RawContract(symbol, expiration_date, strike, option_type),
                    SingleLegArgs(
                        quantity=quantity,
                        position_effect=position_effect,
                        credit_or_debit=credit_or_debit,
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
            )
        )

    @requires_login
    async def order_sell_option_market(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        position_effect: str,
        credit_or_debit: str,
        *,
        expiration_date: str | datetime.date,
        strike: Decimal | str | int,
        option_type: str,
        account_number: str | None = None,
        time_in_force: str = "gfd",
    ) -> OptionOrder:
        """Sell one option, named by its contract, at the market price, with a market order.

        The option is the one the option lookup finds for ``symbol``, ``expiration_date``,
        ``strike`` and ``option_type``; the lookup checks the symbol before its first
        request. When no option matches, or several do, or the symbol has no tradable chain or is
        unknown, the lookup's error is raised (``OptionNotFoundError``, ``AmbiguousOptionError``,
        ``NoTradableChainError``, ``UnknownSymbolError``) and no order is sent.

        ``expiration_date`` is a ``datetime.date`` or a ``"YYYY-MM-DD"`` string naming a day
        that exists, and is sent as ``YYYY-MM-DD``; a string in another form raises ``ValueError``.
        A ``datetime`` raises ``TypeError``: the day it falls on depends on its time zone, so pass
        its ``.date()`` or a string.

        The indexes SPX, NDX, VIX, RUT and XSP are taken too: ``symbol`` may be one of them, and the
        lookup finds its option on the chains the index's record lists. A contract two of an index's
        chains list raises ``AmbiguousOptionError``; order it by its id with
        ``order_sell_option_market_by_id`` instead.

        The order is sent as a market order with no price of the library's own: no limit, collar or
        price is added, and it fills at the market price. It defaults to good-for-day
        (``time_in_force="gfd"``), and ``"gtc"`` is refused for it.

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Every argument is checked before the first request. Each number (``quantity`` and
        ``strike``) must be a ``Decimal``, a ``str`` or an ``int``; a ``float`` or a ``bool`` raises
        ``TypeError``. ``quantity`` must be a positive whole number of contracts;
        ``position_effect`` must be ``"open"`` or ``"close"``; ``credit_or_debit`` must be
        ``"credit"`` or ``"debit"``, and a buy marked ``"credit"`` or a sell marked ``"debit"`` is
        refused, since a buy pays a premium and a sell receives one; ``option_type`` must be
        ``"call"`` or ``"put"``; ``time_in_force`` must be ``"gfd"``, ``"ioc"`` or ``"opg"``. A
        choice that isn't a ``str`` raises ``TypeError``. ``account_number``, when given, must be
        ASCII letters and digits.

        A failure of the order's POST after it was sent, except a 4xx refusal, doesn't mean nothing
        was placed, and the exception says so: a 5xx, a timeout or a dropped connection in a note,
        an unreadable answer in its message. Read the open orders and the recent order history
        (``get_all_option_orders``) before trying again. An order that filled is no longer open, so
        the open orders alone won't show it.

        Args:
            symbol: The underlying's symbol; trimmed and upper-cased by the lookup.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"credit"`` for a sell.
            expiration_date: The option's expiration date, a ``datetime.date`` or a
                ``"YYYY-MM-DD"`` string.
            strike: The option's strike price.
            option_type: ``"call"`` or ``"put"``.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: A number is ``None``, a ``float``, a ``bool`` or another refused type, or a
                choice or ``account_number`` isn't a ``str``, or ``expiration_date`` is a
                ``datetime`` or neither a ``datetime.date`` nor a ``str``; nothing is sent.
            ValueError: A value an argument check above refuses, before anything is sent.
            OptionNotFoundError: No option matches the contract; no order is sent.
            AmbiguousOptionError: Several options match the contract; no order is sent.
            NoTradableChainError: The symbol has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            IncompleteResponseError: The option's record has no URL; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` carries Robinhood's status and body, ``RequestTimeoutError``
                a timeout, ``ConnectionFailedError`` a failed connection. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
        """
        return await self._run(
            place_single_leg(
                self._state,
                single_leg_order(
                    "sell",
                    "market",
                    RawContract(symbol, expiration_date, strike, option_type),
                    SingleLegArgs(
                        quantity=quantity,
                        position_effect=position_effect,
                        credit_or_debit=credit_or_debit,
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
            )
        )

    @requires_login
    async def order_buy_option_limit_by_id(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        option_id: str,
        quantity: Decimal | str | int,
        position_effect: str,
        credit_or_debit: str,
        price: Decimal | str | int,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
    ) -> OptionOrder:
        """Buy one option, named by its option id, with a limit order.

        The option is the one the option lookup reads for ``option_id``, which it checks before its
        first request; when Robinhood knows no option by that id, ``OptionNotFoundError`` is raised
        and no order is sent. With ``position_effect="close"``, the order is sent whatever the
        option's ``state``, for Robinhood to accept or refuse.

        The indexes SPX, NDX, VIX, RUT and XSP are taken too: ``option_id`` may be an index option's
        id, read by id like any other option's, with no index request. An index option's price is
        checked on that option's own ticks, as any option's is.

        Each price must be a positive whole number of cents and a multiple of the option's tick: of
        its ``below_tick`` for a price under its ``cutoff_price``, and of its ``above_tick`` at or
        above it. Where the option gives no tick for the price, a whole number of cents is the whole
        rule. The library never rounds a price: one off its tick is refused, and each price is sent
        exactly as given.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest must pass ``time_in_force="gtc"`` (good till cancelled).

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Every argument but the tick is checked before the first request. Each number (``quantity``,
        ``price``) must be a ``Decimal``, a ``str`` or an ``int``; a ``float`` or a ``bool`` raises
        ``TypeError``. ``quantity`` must be a positive whole number of contracts;
        ``position_effect`` must be ``"open"`` or ``"close"``; ``credit_or_debit`` must be
        ``"credit"`` or ``"debit"``, and a buy marked ``"credit"`` or a sell marked ``"debit"`` is
        refused, since a buy pays a premium and a sell receives one; ``time_in_force`` must be
        ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``. A choice that isn't a ``str`` raises
        ``TypeError``. ``account_number``, when given, must be ASCII letters and digits. The tick
        check needs the option's record, so it runs after the lookup's reads and before the account
        is read or the order is sent.

        A failure of the order's POST after it was sent, except a 4xx refusal, doesn't mean nothing
        was placed, and the exception says so: a 5xx, a timeout or a dropped connection in a note,
        an unreadable answer in its message. Read the open orders and the recent order history
        (``get_all_option_orders``) before trying again. An order that filled is no longer open, so
        the open orders alone won't show it.

        Args:
            option_id: The option's id.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"debit"`` for a buy.
            price: The limit price per share of the option.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: A number is ``None``, a ``float``, a ``bool`` or another refused type, or a
                choice or ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: A value an argument check above refuses, before anything is sent; a
                price off the option's tick, before the order is sent.
            OptionNotFoundError: No option has that id; no order is sent.
            InactiveOptionError: ``position_effect`` is ``"open"`` and the option's ``state`` isn't
                ``"active"``; no order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``state``; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` carries Robinhood's status and body, ``RequestTimeoutError``
                a timeout, ``ConnectionFailedError`` a failed connection. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
        """
        return await self._run(
            place_single_leg(
                self._state,
                single_leg_order(
                    "buy",
                    "limit",
                    IdTarget(option_id),
                    SingleLegArgs(
                        quantity=quantity,
                        position_effect=position_effect,
                        credit_or_debit=credit_or_debit,
                        limit_price=("price", price),
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
            )
        )

    @requires_login
    async def order_sell_option_limit_by_id(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        option_id: str,
        quantity: Decimal | str | int,
        position_effect: str,
        credit_or_debit: str,
        price: Decimal | str | int,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
    ) -> OptionOrder:
        """Sell one option, named by its option id, with a limit order.

        The option is the one the option lookup reads for ``option_id``, which it checks before its
        first request; when Robinhood knows no option by that id, ``OptionNotFoundError`` is raised
        and no order is sent. With ``position_effect="close"``, the order is sent whatever the
        option's ``state``, for Robinhood to accept or refuse.

        The indexes SPX, NDX, VIX, RUT and XSP are taken too: ``option_id`` may be an index option's
        id, read by id like any other option's, with no index request. An index option's price is
        checked on that option's own ticks, as any option's is.

        Each price must be a positive whole number of cents and a multiple of the option's tick: of
        its ``below_tick`` for a price under its ``cutoff_price``, and of its ``above_tick`` at or
        above it. Where the option gives no tick for the price, a whole number of cents is the whole
        rule. The library never rounds a price: one off its tick is refused, and each price is sent
        exactly as given.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest must pass ``time_in_force="gtc"`` (good till cancelled).

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Every argument but the tick is checked before the first request. Each number (``quantity``,
        ``price``) must be a ``Decimal``, a ``str`` or an ``int``; a ``float`` or a ``bool`` raises
        ``TypeError``. ``quantity`` must be a positive whole number of contracts;
        ``position_effect`` must be ``"open"`` or ``"close"``; ``credit_or_debit`` must be
        ``"credit"`` or ``"debit"``, and a buy marked ``"credit"`` or a sell marked ``"debit"`` is
        refused, since a buy pays a premium and a sell receives one; ``time_in_force`` must be
        ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``. A choice that isn't a ``str`` raises
        ``TypeError``. ``account_number``, when given, must be ASCII letters and digits. The tick
        check needs the option's record, so it runs after the lookup's reads and before the account
        is read or the order is sent.

        A failure of the order's POST after it was sent, except a 4xx refusal, doesn't mean nothing
        was placed, and the exception says so: a 5xx, a timeout or a dropped connection in a note,
        an unreadable answer in its message. Read the open orders and the recent order history
        (``get_all_option_orders``) before trying again. An order that filled is no longer open, so
        the open orders alone won't show it.

        Args:
            option_id: The option's id.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"credit"`` for a sell.
            price: The limit price per share of the option.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: A number is ``None``, a ``float``, a ``bool`` or another refused type, or a
                choice or ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: A value an argument check above refuses, before anything is sent; a
                price off the option's tick, before the order is sent.
            OptionNotFoundError: No option has that id; no order is sent.
            InactiveOptionError: ``position_effect`` is ``"open"`` and the option's ``state`` isn't
                ``"active"``; no order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``state``; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` carries Robinhood's status and body, ``RequestTimeoutError``
                a timeout, ``ConnectionFailedError`` a failed connection. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
        """
        return await self._run(
            place_single_leg(
                self._state,
                single_leg_order(
                    "sell",
                    "limit",
                    IdTarget(option_id),
                    SingleLegArgs(
                        quantity=quantity,
                        position_effect=position_effect,
                        credit_or_debit=credit_or_debit,
                        limit_price=("price", price),
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
            )
        )

    @requires_login
    async def order_buy_option_stop_limit_by_id(  # noqa: PLR0913, PLR0917 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        option_id: str,
        quantity: Decimal | str | int,
        position_effect: str,
        credit_or_debit: str,
        limit_price: Decimal | str | int,
        stop_price: Decimal | str | int,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
    ) -> OptionOrder:
        """Buy one option, named by its option id, with a stop-limit order.

        The option is the one the option lookup reads for ``option_id``, which it checks before its
        first request; when Robinhood knows no option by that id, ``OptionNotFoundError`` is raised
        and no order is sent. With ``position_effect="close"``, the order is sent whatever the
        option's ``state``, for Robinhood to accept or refuse.

        The indexes SPX, NDX, VIX, RUT and XSP are taken too: ``option_id`` may be an index option's
        id, read by id like any other option's, with no index request. An index option's price is
        checked on that option's own ticks, as any option's is.

        Each price must be a positive whole number of cents and a multiple of the option's tick: of
        its ``below_tick`` for a price under its ``cutoff_price``, and of its ``above_tick`` at or
        above it. Where the option gives no tick for the price, a whole number of cents is the whole
        rule. The library never rounds a price: one off its tick is refused, and each price is sent
        exactly as given. The limit price and the stop price are each checked against the tick of
        their own band.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest, a protective stop-limit included, must pass
        ``time_in_force="gtc"`` (good till cancelled).

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Every argument but the tick is checked before the first request. Each number (``quantity``,
        ``limit_price``, ``stop_price``) must be a ``Decimal``, a ``str`` or an ``int``; a ``float``
        or a ``bool`` raises ``TypeError``. ``quantity`` must be a positive whole number of
        contracts; ``position_effect`` must be ``"open"`` or ``"close"``; ``credit_or_debit`` must
        be ``"credit"`` or ``"debit"``, and a buy marked ``"credit"`` or a sell marked ``"debit"``
        is refused, since a buy pays a premium and a sell receives one; ``time_in_force`` must be
        ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``. A choice that isn't a ``str`` raises
        ``TypeError``. ``account_number``, when given, must be ASCII letters and digits. The tick
        check needs the option's record, so it runs after the lookup's reads and before the account
        is read or the order is sent.

        A failure of the order's POST after it was sent, except a 4xx refusal, doesn't mean nothing
        was placed, and the exception says so: a 5xx, a timeout or a dropped connection in a note,
        an unreadable answer in its message. Read the open orders and the recent order history
        (``get_all_option_orders``) before trying again. An order that filled is no longer open, so
        the open orders alone won't show it.

        Args:
            option_id: The option's id.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"debit"`` for a buy.
            limit_price: The limit price per share of the option, once triggered.
            stop_price: The price that triggers the order.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: A number is ``None``, a ``float``, a ``bool`` or another refused type, or a
                choice or ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: A value an argument check above refuses, before anything is sent; a
                price off the option's tick, before the order is sent.
            OptionNotFoundError: No option has that id; no order is sent.
            InactiveOptionError: ``position_effect`` is ``"open"`` and the option's ``state`` isn't
                ``"active"``; no order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``state``; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` carries Robinhood's status and body, ``RequestTimeoutError``
                a timeout, ``ConnectionFailedError`` a failed connection. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
        """
        return await self._run(
            place_single_leg(
                self._state,
                single_leg_order(
                    "buy",
                    "stop_limit",
                    IdTarget(option_id),
                    SingleLegArgs(
                        quantity=quantity,
                        position_effect=position_effect,
                        credit_or_debit=credit_or_debit,
                        limit_price=("limit_price", limit_price),
                        stop_price=("stop_price", stop_price),
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
            )
        )

    @requires_login
    async def order_sell_option_stop_limit_by_id(  # noqa: PLR0913, PLR0917 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        option_id: str,
        quantity: Decimal | str | int,
        position_effect: str,
        credit_or_debit: str,
        limit_price: Decimal | str | int,
        stop_price: Decimal | str | int,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
    ) -> OptionOrder:
        """Sell one option, named by its option id, with a stop-limit order.

        The option is the one the option lookup reads for ``option_id``, which it checks before its
        first request; when Robinhood knows no option by that id, ``OptionNotFoundError`` is raised
        and no order is sent. With ``position_effect="close"``, the order is sent whatever the
        option's ``state``, for Robinhood to accept or refuse.

        The indexes SPX, NDX, VIX, RUT and XSP are taken too: ``option_id`` may be an index option's
        id, read by id like any other option's, with no index request. An index option's price is
        checked on that option's own ticks, as any option's is.

        Each price must be a positive whole number of cents and a multiple of the option's tick: of
        its ``below_tick`` for a price under its ``cutoff_price``, and of its ``above_tick`` at or
        above it. Where the option gives no tick for the price, a whole number of cents is the whole
        rule. The library never rounds a price: one off its tick is refused, and each price is sent
        exactly as given. The limit price and the stop price are each checked against the tick of
        their own band.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest, a protective stop-limit included, must pass
        ``time_in_force="gtc"`` (good till cancelled).

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Every argument but the tick is checked before the first request. Each number (``quantity``,
        ``limit_price``, ``stop_price``) must be a ``Decimal``, a ``str`` or an ``int``; a ``float``
        or a ``bool`` raises ``TypeError``. ``quantity`` must be a positive whole number of
        contracts; ``position_effect`` must be ``"open"`` or ``"close"``; ``credit_or_debit`` must
        be ``"credit"`` or ``"debit"``, and a buy marked ``"credit"`` or a sell marked ``"debit"``
        is refused, since a buy pays a premium and a sell receives one; ``time_in_force`` must be
        ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``. A choice that isn't a ``str`` raises
        ``TypeError``. ``account_number``, when given, must be ASCII letters and digits. The tick
        check needs the option's record, so it runs after the lookup's reads and before the account
        is read or the order is sent.

        A failure of the order's POST after it was sent, except a 4xx refusal, doesn't mean nothing
        was placed, and the exception says so: a 5xx, a timeout or a dropped connection in a note,
        an unreadable answer in its message. Read the open orders and the recent order history
        (``get_all_option_orders``) before trying again. An order that filled is no longer open, so
        the open orders alone won't show it.

        Args:
            option_id: The option's id.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"credit"`` for a sell.
            limit_price: The limit price per share of the option, once triggered.
            stop_price: The price that triggers the order.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: A number is ``None``, a ``float``, a ``bool`` or another refused type, or a
                choice or ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: A value an argument check above refuses, before anything is sent; a
                price off the option's tick, before the order is sent.
            OptionNotFoundError: No option has that id; no order is sent.
            InactiveOptionError: ``position_effect`` is ``"open"`` and the option's ``state`` isn't
                ``"active"``; no order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``state``; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` carries Robinhood's status and body, ``RequestTimeoutError``
                a timeout, ``ConnectionFailedError`` a failed connection. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
        """
        return await self._run(
            place_single_leg(
                self._state,
                single_leg_order(
                    "sell",
                    "stop_limit",
                    IdTarget(option_id),
                    SingleLegArgs(
                        quantity=quantity,
                        position_effect=position_effect,
                        credit_or_debit=credit_or_debit,
                        limit_price=("limit_price", limit_price),
                        stop_price=("stop_price", stop_price),
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
            )
        )

    @requires_login
    async def order_buy_option_market_by_id(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        option_id: str,
        quantity: Decimal | str | int,
        position_effect: str,
        credit_or_debit: str,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
    ) -> OptionOrder:
        """Buy one option, named by its option id, at the market price, with a market order.

        The option is the one the option lookup reads for ``option_id``, which it checks before its
        first request; when Robinhood knows no option by that id, ``OptionNotFoundError`` is raised
        and no order is sent. With ``position_effect="close"``, the order is sent whatever the
        option's ``state``, for Robinhood to accept or refuse.

        The indexes SPX, NDX, VIX, RUT and XSP are taken too: ``option_id`` may be an index option's
        id, read by id like any other option's, with no index request.

        The order is sent as a market order with no price of the library's own: no limit, collar or
        price is added, and it fills at the market price. It defaults to good-for-day
        (``time_in_force="gfd"``), and ``"gtc"`` is refused for it.

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Every argument is checked before the first request. Each number (``quantity``) must be a
        ``Decimal``, a ``str`` or an ``int``; a ``float`` or a ``bool`` raises ``TypeError``.
        ``quantity`` must be a positive whole number of contracts; ``position_effect`` must be
        ``"open"`` or ``"close"``; ``credit_or_debit`` must be ``"credit"`` or ``"debit"``, and a
        buy marked ``"credit"`` or a sell marked ``"debit"`` is refused, since a buy pays a premium
        and a sell receives one; ``time_in_force`` must be ``"gfd"``, ``"ioc"`` or ``"opg"``. A
        choice that isn't a ``str`` raises ``TypeError``. ``account_number``, when given, must be
        ASCII letters and digits.

        A failure of the order's POST after it was sent, except a 4xx refusal, doesn't mean nothing
        was placed, and the exception says so: a 5xx, a timeout or a dropped connection in a note,
        an unreadable answer in its message. Read the open orders and the recent order history
        (``get_all_option_orders``) before trying again. An order that filled is no longer open, so
        the open orders alone won't show it.

        Args:
            option_id: The option's id.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"debit"`` for a buy.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: A number is ``None``, a ``float``, a ``bool`` or another refused type, or a
                choice or ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: A value an argument check above refuses, before anything is sent.
            OptionNotFoundError: No option has that id; no order is sent.
            InactiveOptionError: ``position_effect`` is ``"open"`` and the option's ``state`` isn't
                ``"active"``; no order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``state``; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` carries Robinhood's status and body, ``RequestTimeoutError``
                a timeout, ``ConnectionFailedError`` a failed connection. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
        """
        return await self._run(
            place_single_leg(
                self._state,
                single_leg_order(
                    "buy",
                    "market",
                    IdTarget(option_id),
                    SingleLegArgs(
                        quantity=quantity,
                        position_effect=position_effect,
                        credit_or_debit=credit_or_debit,
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
            )
        )

    @requires_login
    async def order_sell_option_market_by_id(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        option_id: str,
        quantity: Decimal | str | int,
        position_effect: str,
        credit_or_debit: str,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
    ) -> OptionOrder:
        """Sell one option, named by its option id, at the market price, with a market order.

        The option is the one the option lookup reads for ``option_id``, which it checks before its
        first request; when Robinhood knows no option by that id, ``OptionNotFoundError`` is raised
        and no order is sent. With ``position_effect="close"``, the order is sent whatever the
        option's ``state``, for Robinhood to accept or refuse.

        The indexes SPX, NDX, VIX, RUT and XSP are taken too: ``option_id`` may be an index option's
        id, read by id like any other option's, with no index request.

        The order is sent as a market order with no price of the library's own: no limit, collar or
        price is added, and it fills at the market price. It defaults to good-for-day
        (``time_in_force="gfd"``), and ``"gtc"`` is refused for it.

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Every argument is checked before the first request. Each number (``quantity``) must be a
        ``Decimal``, a ``str`` or an ``int``; a ``float`` or a ``bool`` raises ``TypeError``.
        ``quantity`` must be a positive whole number of contracts; ``position_effect`` must be
        ``"open"`` or ``"close"``; ``credit_or_debit`` must be ``"credit"`` or ``"debit"``, and a
        buy marked ``"credit"`` or a sell marked ``"debit"`` is refused, since a buy pays a premium
        and a sell receives one; ``time_in_force`` must be ``"gfd"``, ``"ioc"`` or ``"opg"``. A
        choice that isn't a ``str`` raises ``TypeError``. ``account_number``, when given, must be
        ASCII letters and digits.

        A failure of the order's POST after it was sent, except a 4xx refusal, doesn't mean nothing
        was placed, and the exception says so: a 5xx, a timeout or a dropped connection in a note,
        an unreadable answer in its message. Read the open orders and the recent order history
        (``get_all_option_orders``) before trying again. An order that filled is no longer open, so
        the open orders alone won't show it.

        Args:
            option_id: The option's id.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"credit"`` for a sell.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: A number is ``None``, a ``float``, a ``bool`` or another refused type, or a
                choice or ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: A value an argument check above refuses, before anything is sent.
            OptionNotFoundError: No option has that id; no order is sent.
            InactiveOptionError: ``position_effect`` is ``"open"`` and the option's ``state`` isn't
                ``"active"``; no order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``state``; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` carries Robinhood's status and body, ``RequestTimeoutError``
                a timeout, ``ConnectionFailedError`` a failed connection. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
        """
        return await self._run(
            place_single_leg(
                self._state,
                single_leg_order(
                    "sell",
                    "market",
                    IdTarget(option_id),
                    SingleLegArgs(
                        quantity=quantity,
                        position_effect=position_effect,
                        credit_or_debit=credit_or_debit,
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
            )
        )
