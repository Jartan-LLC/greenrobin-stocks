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
    RawContract,
    RawOptionId,
    RawPrice,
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

        The option is the one ``get_option_instrument_data`` finds for ``symbol``,
        ``expiration_date``, ``strike`` and ``option_type``. The indexes SPX, NDX, VIX, RUT and XSP
        are taken too: a contract two of an index's chains list raises ``AmbiguousOptionError``;
        order it with ``order_buy_option_limit_by_id``.

        Each price must be a positive whole number of cents and a multiple of the option's tick: of
        its ``below_tick`` for a price under its ``cutoff_price``, and of its ``above_tick`` at or
        above it. Where the option gives no tick for the price, a whole number of cents is the whole
        rule. The library never rounds a price: one off its tick is refused, and each price is sent
        exactly as given.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest must pass ``time_in_force="gtc"`` (good till cancelled).

        Args:
            symbol: The underlying's symbol; trimmed and upper-cased by the lookup.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"debit"``; a buy marked ``"credit"`` is refused.
            price: The limit price per share of the option.
            expiration_date: The option's expiration date, a ``datetime.date`` or a ``"YYYY-MM-DD"``
                string; for a ``datetime``, pass its ``.date()``.
            strike: The option's strike price.
            option_type: ``"call"`` or ``"put"``.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``None``, ``float`` or ``bool``
                number or a ``datetime`` expiration date; nothing is sent.
            ValueError: An argument's value is refused, such as a fractional quantity or a price off
                the option's tick; no order is sent. ``account_number`` isn't one of the listed
                accounts, or matches two of them only when letter case is ignored; no order is sent.
            OptionNotFoundError: No option matches the contract; no order is sent.
            AmbiguousOptionError: Several options match the contract; no order is sent.
            NoTradableChainError: The symbol has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            IncompleteResponseError: The option's record has no URL; no order is sent.
            RequestFailedError: A request failed. A failure of the POST after it was sent, such as a
                5xx, a read or write timeout or a dropped connection, carries the note "The order
                may have been placed, so read the open orders and the recent order history before
                placing it again." A 4xx refusal other than a 408 or 409 carries none, and a reply
                that can't be read as an order ends its message with the same advice. The recent
                order history is ``get_all_option_orders``, called with the ``account_number`` the
                order was placed with; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for, such as a page of the account listing that isn't a page of
                results or links off Robinhood's hosts; no order is sent. After the POST, a reply
                that can't be read as an order, or holds no order id, raises it too, and the order
                may have been placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read, such as an account listing entry that isn't a JSON object, an ``is_default``
                that can't be read (without ``account_number``), an ``account_number`` that isn't a
                string (given ``account_number``), or an account with no URL, no number, or a number
                that isn't ASCII letters and digits; no order is sent.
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
                        limit_price=RawPrice("price", price),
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

        The option is the one ``get_option_instrument_data`` finds for ``symbol``,
        ``expiration_date``, ``strike`` and ``option_type``. The indexes SPX, NDX, VIX, RUT and XSP
        are taken too: a contract two of an index's chains list raises ``AmbiguousOptionError``;
        order it with ``order_sell_option_limit_by_id``.

        Each price must be a positive whole number of cents and a multiple of the option's tick: of
        its ``below_tick`` for a price under its ``cutoff_price``, and of its ``above_tick`` at or
        above it. Where the option gives no tick for the price, a whole number of cents is the whole
        rule. The library never rounds a price: one off its tick is refused, and each price is sent
        exactly as given.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest must pass ``time_in_force="gtc"`` (good till cancelled).

        Args:
            symbol: The underlying's symbol; trimmed and upper-cased by the lookup.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"credit"``; a sell marked ``"debit"`` is refused.
            price: The limit price per share of the option.
            expiration_date: The option's expiration date, a ``datetime.date`` or a ``"YYYY-MM-DD"``
                string; for a ``datetime``, pass its ``.date()``.
            strike: The option's strike price.
            option_type: ``"call"`` or ``"put"``.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``None``, ``float`` or ``bool``
                number or a ``datetime`` expiration date; nothing is sent.
            ValueError: An argument's value is refused, such as a fractional quantity or a price off
                the option's tick; no order is sent. ``account_number`` isn't one of the listed
                accounts, or matches two of them only when letter case is ignored; no order is sent.
            OptionNotFoundError: No option matches the contract; no order is sent.
            AmbiguousOptionError: Several options match the contract; no order is sent.
            NoTradableChainError: The symbol has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            IncompleteResponseError: The option's record has no URL; no order is sent.
            RequestFailedError: A request failed. A failure of the POST after it was sent, such as a
                5xx, a read or write timeout or a dropped connection, carries the note "The order
                may have been placed, so read the open orders and the recent order history before
                placing it again." A 4xx refusal other than a 408 or 409 carries none, and a reply
                that can't be read as an order ends its message with the same advice. The recent
                order history is ``get_all_option_orders``, called with the ``account_number`` the
                order was placed with; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for, such as a page of the account listing that isn't a page of
                results or links off Robinhood's hosts; no order is sent. After the POST, a reply
                that can't be read as an order, or holds no order id, raises it too, and the order
                may have been placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read, such as an account listing entry that isn't a JSON object, an ``is_default``
                that can't be read (without ``account_number``), an ``account_number`` that isn't a
                string (given ``account_number``), or an account with no URL, no number, or a number
                that isn't ASCII letters and digits; no order is sent.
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
                        limit_price=RawPrice("price", price),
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

        The option is the one ``get_option_instrument_data`` finds for ``symbol``,
        ``expiration_date``, ``strike`` and ``option_type``. The indexes SPX, NDX, VIX, RUT and XSP
        are taken too: a contract two of an index's chains list raises ``AmbiguousOptionError``;
        order it with ``order_buy_option_stop_limit_by_id``.

        Each price must be a positive whole number of cents and a multiple of the option's tick: of
        its ``below_tick`` for a price under its ``cutoff_price``, and of its ``above_tick`` at or
        above it. Where the option gives no tick for the price, a whole number of cents is the whole
        rule. The library never rounds a price: one off its tick is refused, and each price is sent
        exactly as given.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest, a protective stop-limit included, must pass
        ``time_in_force="gtc"`` (good till cancelled).

        Args:
            symbol: The underlying's symbol; trimmed and upper-cased by the lookup.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"debit"``; a buy marked ``"credit"`` is refused.
            limit_price: The limit price per share of the option, once triggered.
            stop_price: The price that triggers the order.
            expiration_date: The option's expiration date, a ``datetime.date`` or a ``"YYYY-MM-DD"``
                string; for a ``datetime``, pass its ``.date()``.
            strike: The option's strike price.
            option_type: ``"call"`` or ``"put"``.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``None``, ``float`` or ``bool``
                number or a ``datetime`` expiration date; nothing is sent.
            ValueError: An argument's value is refused, such as a fractional quantity or a price off
                the option's tick; no order is sent. ``account_number`` isn't one of the listed
                accounts, or matches two of them only when letter case is ignored; no order is sent.
            OptionNotFoundError: No option matches the contract; no order is sent.
            AmbiguousOptionError: Several options match the contract; no order is sent.
            NoTradableChainError: The symbol has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            IncompleteResponseError: The option's record has no URL; no order is sent.
            RequestFailedError: A request failed. A failure of the POST after it was sent, such as a
                5xx, a read or write timeout or a dropped connection, carries the note "The order
                may have been placed, so read the open orders and the recent order history before
                placing it again." A 4xx refusal other than a 408 or 409 carries none, and a reply
                that can't be read as an order ends its message with the same advice. The recent
                order history is ``get_all_option_orders``, called with the ``account_number`` the
                order was placed with; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for, such as a page of the account listing that isn't a page of
                results or links off Robinhood's hosts; no order is sent. After the POST, a reply
                that can't be read as an order, or holds no order id, raises it too, and the order
                may have been placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read, such as an account listing entry that isn't a JSON object, an ``is_default``
                that can't be read (without ``account_number``), an ``account_number`` that isn't a
                string (given ``account_number``), or an account with no URL, no number, or a number
                that isn't ASCII letters and digits; no order is sent.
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
                        limit_price=RawPrice("limit_price", limit_price),
                        stop_price=RawPrice("stop_price", stop_price),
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

        The option is the one ``get_option_instrument_data`` finds for ``symbol``,
        ``expiration_date``, ``strike`` and ``option_type``. The indexes SPX, NDX, VIX, RUT and XSP
        are taken too: a contract two of an index's chains list raises ``AmbiguousOptionError``;
        order it with ``order_sell_option_stop_limit_by_id``.

        Each price must be a positive whole number of cents and a multiple of the option's tick: of
        its ``below_tick`` for a price under its ``cutoff_price``, and of its ``above_tick`` at or
        above it. Where the option gives no tick for the price, a whole number of cents is the whole
        rule. The library never rounds a price: one off its tick is refused, and each price is sent
        exactly as given.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest, a protective stop-limit included, must pass
        ``time_in_force="gtc"`` (good till cancelled).

        Args:
            symbol: The underlying's symbol; trimmed and upper-cased by the lookup.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"credit"``; a sell marked ``"debit"`` is refused.
            limit_price: The limit price per share of the option, once triggered.
            stop_price: The price that triggers the order.
            expiration_date: The option's expiration date, a ``datetime.date`` or a ``"YYYY-MM-DD"``
                string; for a ``datetime``, pass its ``.date()``.
            strike: The option's strike price.
            option_type: ``"call"`` or ``"put"``.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``None``, ``float`` or ``bool``
                number or a ``datetime`` expiration date; nothing is sent.
            ValueError: An argument's value is refused, such as a fractional quantity or a price off
                the option's tick; no order is sent. ``account_number`` isn't one of the listed
                accounts, or matches two of them only when letter case is ignored; no order is sent.
            OptionNotFoundError: No option matches the contract; no order is sent.
            AmbiguousOptionError: Several options match the contract; no order is sent.
            NoTradableChainError: The symbol has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            IncompleteResponseError: The option's record has no URL; no order is sent.
            RequestFailedError: A request failed. A failure of the POST after it was sent, such as a
                5xx, a read or write timeout or a dropped connection, carries the note "The order
                may have been placed, so read the open orders and the recent order history before
                placing it again." A 4xx refusal other than a 408 or 409 carries none, and a reply
                that can't be read as an order ends its message with the same advice. The recent
                order history is ``get_all_option_orders``, called with the ``account_number`` the
                order was placed with; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for, such as a page of the account listing that isn't a page of
                results or links off Robinhood's hosts; no order is sent. After the POST, a reply
                that can't be read as an order, or holds no order id, raises it too, and the order
                may have been placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read, such as an account listing entry that isn't a JSON object, an ``is_default``
                that can't be read (without ``account_number``), an ``account_number`` that isn't a
                string (given ``account_number``), or an account with no URL, no number, or a number
                that isn't ASCII letters and digits; no order is sent.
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
                        limit_price=RawPrice("limit_price", limit_price),
                        stop_price=RawPrice("stop_price", stop_price),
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

        The option is the one ``get_option_instrument_data`` finds for ``symbol``,
        ``expiration_date``, ``strike`` and ``option_type``. The indexes SPX, NDX, VIX, RUT and XSP
        are taken too: a contract two of an index's chains list raises ``AmbiguousOptionError``;
        order it with ``order_buy_option_market_by_id``.

        The order is sent as a market order with no price of the library's own: no limit, collar or
        price is added, and it fills at the market price. It defaults to good-for-day
        (``time_in_force="gfd"``), and ``"gtc"`` is refused for it.

        Args:
            symbol: The underlying's symbol; trimmed and upper-cased by the lookup.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"debit"``; a buy marked ``"credit"`` is refused.
            expiration_date: The option's expiration date, a ``datetime.date`` or a ``"YYYY-MM-DD"``
                string; for a ``datetime``, pass its ``.date()``.
            strike: The option's strike price.
            option_type: ``"call"`` or ``"put"``.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``None``, ``float`` or ``bool``
                number or a ``datetime`` expiration date; nothing is sent.
            ValueError: An argument's value is refused, such as a fractional quantity or
                ``time_in_force`` ``"gtc"``; nothing is sent. ``account_number`` isn't one of the
                listed accounts, or matches two of them only when letter case is ignored; no order
                is sent.
            OptionNotFoundError: No option matches the contract; no order is sent.
            AmbiguousOptionError: Several options match the contract; no order is sent.
            NoTradableChainError: The symbol has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            IncompleteResponseError: The option's record has no URL; no order is sent.
            RequestFailedError: A request failed. A failure of the POST after it was sent, such as a
                5xx, a read or write timeout or a dropped connection, carries the note "The order
                may have been placed, so read the open orders and the recent order history before
                placing it again." A 4xx refusal other than a 408 or 409 carries none, and a reply
                that can't be read as an order ends its message with the same advice. The recent
                order history is ``get_all_option_orders``, called with the ``account_number`` the
                order was placed with; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for, such as a page of the account listing that isn't a page of
                results or links off Robinhood's hosts; no order is sent. After the POST, a reply
                that can't be read as an order, or holds no order id, raises it too, and the order
                may have been placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read, such as an account listing entry that isn't a JSON object, an ``is_default``
                that can't be read (without ``account_number``), an ``account_number`` that isn't a
                string (given ``account_number``), or an account with no URL, no number, or a number
                that isn't ASCII letters and digits; no order is sent.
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

        The option is the one ``get_option_instrument_data`` finds for ``symbol``,
        ``expiration_date``, ``strike`` and ``option_type``. The indexes SPX, NDX, VIX, RUT and XSP
        are taken too: a contract two of an index's chains list raises ``AmbiguousOptionError``;
        order it with ``order_sell_option_market_by_id``.

        The order is sent as a market order with no price of the library's own: no limit, collar or
        price is added, and it fills at the market price. It defaults to good-for-day
        (``time_in_force="gfd"``), and ``"gtc"`` is refused for it.

        Args:
            symbol: The underlying's symbol; trimmed and upper-cased by the lookup.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"credit"``; a sell marked ``"debit"`` is refused.
            expiration_date: The option's expiration date, a ``datetime.date`` or a ``"YYYY-MM-DD"``
                string; for a ``datetime``, pass its ``.date()``.
            strike: The option's strike price.
            option_type: ``"call"`` or ``"put"``.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``None``, ``float`` or ``bool``
                number or a ``datetime`` expiration date; nothing is sent.
            ValueError: An argument's value is refused, such as a fractional quantity or
                ``time_in_force`` ``"gtc"``; nothing is sent. ``account_number`` isn't one of the
                listed accounts, or matches two of them only when letter case is ignored; no order
                is sent.
            OptionNotFoundError: No option matches the contract; no order is sent.
            AmbiguousOptionError: Several options match the contract; no order is sent.
            NoTradableChainError: The symbol has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            IncompleteResponseError: The option's record has no URL; no order is sent.
            RequestFailedError: A request failed. A failure of the POST after it was sent, such as a
                5xx, a read or write timeout or a dropped connection, carries the note "The order
                may have been placed, so read the open orders and the recent order history before
                placing it again." A 4xx refusal other than a 408 or 409 carries none, and a reply
                that can't be read as an order ends its message with the same advice. The recent
                order history is ``get_all_option_orders``, called with the ``account_number`` the
                order was placed with; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for, such as a page of the account listing that isn't a page of
                results or links off Robinhood's hosts; no order is sent. After the POST, a reply
                that can't be read as an order, or holds no order id, raises it too, and the order
                may have been placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read, such as an account listing entry that isn't a JSON object, an ``is_default``
                that can't be read (without ``account_number``), an ``account_number`` that isn't a
                string (given ``account_number``), or an account with no URL, no number, or a number
                that isn't ASCII letters and digits; no order is sent.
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

        The option is the one ``get_option_instrument_data_by_id`` reads for ``option_id``, an index
        option's included. With ``position_effect="close"``, the order is sent whatever the option's
        ``state``, for Robinhood to accept or refuse.

        Each price must be a positive whole number of cents and a multiple of the option's tick: of
        its ``below_tick`` for a price under its ``cutoff_price``, and of its ``above_tick`` at or
        above it. Where the option gives no tick for the price, a whole number of cents is the whole
        rule. The library never rounds a price: one off its tick is refused, and each price is sent
        exactly as given.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest must pass ``time_in_force="gtc"`` (good till cancelled).

        Args:
            option_id: The option's id.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"debit"``; a buy marked ``"credit"`` is refused.
            price: The limit price per share of the option.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``None``, ``float`` or ``bool``
                number; nothing is sent.
            ValueError: An argument's value is refused, such as a fractional quantity or a price off
                the option's tick; no order is sent. ``account_number`` isn't one of the listed
                accounts, or matches two of them only when letter case is ignored; no order is sent.
            OptionNotFoundError: No option has that id; no order is sent.
            InactiveOptionError: ``position_effect`` is ``"open"`` and the option's ``state`` isn't
                ``"active"``; no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``state``; no order is sent.
            RequestFailedError: A request failed. A failure of the POST after it was sent, such as a
                5xx, a read or write timeout or a dropped connection, carries the note "The order
                may have been placed, so read the open orders and the recent order history before
                placing it again." A 4xx refusal other than a 408 or 409 carries none, and a reply
                that can't be read as an order ends its message with the same advice. The recent
                order history is ``get_all_option_orders``, called with the ``account_number`` the
                order was placed with; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for, such as a page of the account listing that isn't a page of
                results or links off Robinhood's hosts; no order is sent. After the POST, a reply
                that can't be read as an order, or holds no order id, raises it too, and the order
                may have been placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read, such as an account listing entry that isn't a JSON object, an ``is_default``
                that can't be read (without ``account_number``), an ``account_number`` that isn't a
                string (given ``account_number``), or an account with no URL, no number, or a number
                that isn't ASCII letters and digits; no order is sent.
        """
        return self._run(
            place_single_leg(
                self._state,
                single_leg_order(
                    "buy",
                    "limit",
                    RawOptionId(option_id),
                    SingleLegArgs(
                        quantity=quantity,
                        position_effect=position_effect,
                        credit_or_debit=credit_or_debit,
                        limit_price=RawPrice("price", price),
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

        The option is the one ``get_option_instrument_data_by_id`` reads for ``option_id``, an index
        option's included. With ``position_effect="close"``, the order is sent whatever the option's
        ``state``, for Robinhood to accept or refuse.

        Each price must be a positive whole number of cents and a multiple of the option's tick: of
        its ``below_tick`` for a price under its ``cutoff_price``, and of its ``above_tick`` at or
        above it. Where the option gives no tick for the price, a whole number of cents is the whole
        rule. The library never rounds a price: one off its tick is refused, and each price is sent
        exactly as given.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest must pass ``time_in_force="gtc"`` (good till cancelled).

        Args:
            option_id: The option's id.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"credit"``; a sell marked ``"debit"`` is refused.
            price: The limit price per share of the option.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``None``, ``float`` or ``bool``
                number; nothing is sent.
            ValueError: An argument's value is refused, such as a fractional quantity or a price off
                the option's tick; no order is sent. ``account_number`` isn't one of the listed
                accounts, or matches two of them only when letter case is ignored; no order is sent.
            OptionNotFoundError: No option has that id; no order is sent.
            InactiveOptionError: ``position_effect`` is ``"open"`` and the option's ``state`` isn't
                ``"active"``; no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``state``; no order is sent.
            RequestFailedError: A request failed. A failure of the POST after it was sent, such as a
                5xx, a read or write timeout or a dropped connection, carries the note "The order
                may have been placed, so read the open orders and the recent order history before
                placing it again." A 4xx refusal other than a 408 or 409 carries none, and a reply
                that can't be read as an order ends its message with the same advice. The recent
                order history is ``get_all_option_orders``, called with the ``account_number`` the
                order was placed with; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for, such as a page of the account listing that isn't a page of
                results or links off Robinhood's hosts; no order is sent. After the POST, a reply
                that can't be read as an order, or holds no order id, raises it too, and the order
                may have been placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read, such as an account listing entry that isn't a JSON object, an ``is_default``
                that can't be read (without ``account_number``), an ``account_number`` that isn't a
                string (given ``account_number``), or an account with no URL, no number, or a number
                that isn't ASCII letters and digits; no order is sent.
        """
        return self._run(
            place_single_leg(
                self._state,
                single_leg_order(
                    "sell",
                    "limit",
                    RawOptionId(option_id),
                    SingleLegArgs(
                        quantity=quantity,
                        position_effect=position_effect,
                        credit_or_debit=credit_or_debit,
                        limit_price=RawPrice("price", price),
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

        The option is the one ``get_option_instrument_data_by_id`` reads for ``option_id``, an index
        option's included. With ``position_effect="close"``, the order is sent whatever the option's
        ``state``, for Robinhood to accept or refuse.

        Each price must be a positive whole number of cents and a multiple of the option's tick: of
        its ``below_tick`` for a price under its ``cutoff_price``, and of its ``above_tick`` at or
        above it. Where the option gives no tick for the price, a whole number of cents is the whole
        rule. The library never rounds a price: one off its tick is refused, and each price is sent
        exactly as given.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest, a protective stop-limit included, must pass
        ``time_in_force="gtc"`` (good till cancelled).

        Args:
            option_id: The option's id.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"debit"``; a buy marked ``"credit"`` is refused.
            limit_price: The limit price per share of the option, once triggered.
            stop_price: The price that triggers the order.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``None``, ``float`` or ``bool``
                number; nothing is sent.
            ValueError: An argument's value is refused, such as a fractional quantity or a price off
                the option's tick; no order is sent. ``account_number`` isn't one of the listed
                accounts, or matches two of them only when letter case is ignored; no order is sent.
            OptionNotFoundError: No option has that id; no order is sent.
            InactiveOptionError: ``position_effect`` is ``"open"`` and the option's ``state`` isn't
                ``"active"``; no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``state``; no order is sent.
            RequestFailedError: A request failed. A failure of the POST after it was sent, such as a
                5xx, a read or write timeout or a dropped connection, carries the note "The order
                may have been placed, so read the open orders and the recent order history before
                placing it again." A 4xx refusal other than a 408 or 409 carries none, and a reply
                that can't be read as an order ends its message with the same advice. The recent
                order history is ``get_all_option_orders``, called with the ``account_number`` the
                order was placed with; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for, such as a page of the account listing that isn't a page of
                results or links off Robinhood's hosts; no order is sent. After the POST, a reply
                that can't be read as an order, or holds no order id, raises it too, and the order
                may have been placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read, such as an account listing entry that isn't a JSON object, an ``is_default``
                that can't be read (without ``account_number``), an ``account_number`` that isn't a
                string (given ``account_number``), or an account with no URL, no number, or a number
                that isn't ASCII letters and digits; no order is sent.
        """
        return self._run(
            place_single_leg(
                self._state,
                single_leg_order(
                    "buy",
                    "stop_limit",
                    RawOptionId(option_id),
                    SingleLegArgs(
                        quantity=quantity,
                        position_effect=position_effect,
                        credit_or_debit=credit_or_debit,
                        limit_price=RawPrice("limit_price", limit_price),
                        stop_price=RawPrice("stop_price", stop_price),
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

        The option is the one ``get_option_instrument_data_by_id`` reads for ``option_id``, an index
        option's included. With ``position_effect="close"``, the order is sent whatever the option's
        ``state``, for Robinhood to accept or refuse.

        Each price must be a positive whole number of cents and a multiple of the option's tick: of
        its ``below_tick`` for a price under its ``cutoff_price``, and of its ``above_tick`` at or
        above it. Where the option gives no tick for the price, a whole number of cents is the whole
        rule. The library never rounds a price: one off its tick is refused, and each price is sent
        exactly as given.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest, a protective stop-limit included, must pass
        ``time_in_force="gtc"`` (good till cancelled).

        Args:
            option_id: The option's id.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"credit"``; a sell marked ``"debit"`` is refused.
            limit_price: The limit price per share of the option, once triggered.
            stop_price: The price that triggers the order.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``None``, ``float`` or ``bool``
                number; nothing is sent.
            ValueError: An argument's value is refused, such as a fractional quantity or a price off
                the option's tick; no order is sent. ``account_number`` isn't one of the listed
                accounts, or matches two of them only when letter case is ignored; no order is sent.
            OptionNotFoundError: No option has that id; no order is sent.
            InactiveOptionError: ``position_effect`` is ``"open"`` and the option's ``state`` isn't
                ``"active"``; no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``state``; no order is sent.
            RequestFailedError: A request failed. A failure of the POST after it was sent, such as a
                5xx, a read or write timeout or a dropped connection, carries the note "The order
                may have been placed, so read the open orders and the recent order history before
                placing it again." A 4xx refusal other than a 408 or 409 carries none, and a reply
                that can't be read as an order ends its message with the same advice. The recent
                order history is ``get_all_option_orders``, called with the ``account_number`` the
                order was placed with; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for, such as a page of the account listing that isn't a page of
                results or links off Robinhood's hosts; no order is sent. After the POST, a reply
                that can't be read as an order, or holds no order id, raises it too, and the order
                may have been placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read, such as an account listing entry that isn't a JSON object, an ``is_default``
                that can't be read (without ``account_number``), an ``account_number`` that isn't a
                string (given ``account_number``), or an account with no URL, no number, or a number
                that isn't ASCII letters and digits; no order is sent.
        """
        return self._run(
            place_single_leg(
                self._state,
                single_leg_order(
                    "sell",
                    "stop_limit",
                    RawOptionId(option_id),
                    SingleLegArgs(
                        quantity=quantity,
                        position_effect=position_effect,
                        credit_or_debit=credit_or_debit,
                        limit_price=RawPrice("limit_price", limit_price),
                        stop_price=RawPrice("stop_price", stop_price),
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

        The option is the one ``get_option_instrument_data_by_id`` reads for ``option_id``, an index
        option's included. With ``position_effect="close"``, the order is sent whatever the option's
        ``state``, for Robinhood to accept or refuse.

        The order is sent as a market order with no price of the library's own: no limit, collar or
        price is added, and it fills at the market price. It defaults to good-for-day
        (``time_in_force="gfd"``), and ``"gtc"`` is refused for it.

        Args:
            option_id: The option's id.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"debit"``; a buy marked ``"credit"`` is refused.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``None``, ``float`` or ``bool``
                number; nothing is sent.
            ValueError: An argument's value is refused, such as a fractional quantity or
                ``time_in_force`` ``"gtc"``; nothing is sent. ``account_number`` isn't one of the
                listed accounts, or matches two of them only when letter case is ignored; no order
                is sent.
            OptionNotFoundError: No option has that id; no order is sent.
            InactiveOptionError: ``position_effect`` is ``"open"`` and the option's ``state`` isn't
                ``"active"``; no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``state``; no order is sent.
            RequestFailedError: A request failed. A failure of the POST after it was sent, such as a
                5xx, a read or write timeout or a dropped connection, carries the note "The order
                may have been placed, so read the open orders and the recent order history before
                placing it again." A 4xx refusal other than a 408 or 409 carries none, and a reply
                that can't be read as an order ends its message with the same advice. The recent
                order history is ``get_all_option_orders``, called with the ``account_number`` the
                order was placed with; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for, such as a page of the account listing that isn't a page of
                results or links off Robinhood's hosts; no order is sent. After the POST, a reply
                that can't be read as an order, or holds no order id, raises it too, and the order
                may have been placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read, such as an account listing entry that isn't a JSON object, an ``is_default``
                that can't be read (without ``account_number``), an ``account_number`` that isn't a
                string (given ``account_number``), or an account with no URL, no number, or a number
                that isn't ASCII letters and digits; no order is sent.
        """
        return self._run(
            place_single_leg(
                self._state,
                single_leg_order(
                    "buy",
                    "market",
                    RawOptionId(option_id),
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

        The option is the one ``get_option_instrument_data_by_id`` reads for ``option_id``, an index
        option's included. With ``position_effect="close"``, the order is sent whatever the option's
        ``state``, for Robinhood to accept or refuse.

        The order is sent as a market order with no price of the library's own: no limit, collar or
        price is added, and it fills at the market price. It defaults to good-for-day
        (``time_in_force="gfd"``), and ``"gtc"`` is refused for it.

        Args:
            option_id: The option's id.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"credit"``; a sell marked ``"debit"`` is refused.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``None``, ``float`` or ``bool``
                number; nothing is sent.
            ValueError: An argument's value is refused, such as a fractional quantity or
                ``time_in_force`` ``"gtc"``; nothing is sent. ``account_number`` isn't one of the
                listed accounts, or matches two of them only when letter case is ignored; no order
                is sent.
            OptionNotFoundError: No option has that id; no order is sent.
            InactiveOptionError: ``position_effect`` is ``"open"`` and the option's ``state`` isn't
                ``"active"``; no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``state``; no order is sent.
            RequestFailedError: A request failed. A failure of the POST after it was sent, such as a
                5xx, a read or write timeout or a dropped connection, carries the note "The order
                may have been placed, so read the open orders and the recent order history before
                placing it again." A 4xx refusal other than a 408 or 409 carries none, and a reply
                that can't be read as an order ends its message with the same advice. The recent
                order history is ``get_all_option_orders``, called with the ``account_number`` the
                order was placed with; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for, such as a page of the account listing that isn't a page of
                results or links off Robinhood's hosts; no order is sent. After the POST, a reply
                that can't be read as an order, or holds no order id, raises it too, and the order
                may have been placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read, such as an account listing entry that isn't a JSON object, an ``is_default``
                that can't be read (without ``account_number``), an ``account_number`` that isn't a
                string (given ``account_number``), or an account with no URL, no number, or a number
                that isn't ASCII letters and digits; no order is sent.
        """
        return self._run(
            place_single_leg(
                self._state,
                single_leg_order(
                    "sell",
                    "market",
                    RawOptionId(option_id),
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

        The option is the one ``get_option_instrument_data`` finds for ``symbol``,
        ``expiration_date``, ``strike`` and ``option_type``. The indexes SPX, NDX, VIX, RUT and XSP
        are taken too: a contract two of an index's chains list raises ``AmbiguousOptionError``;
        order it with ``order_buy_option_limit_by_id``.

        Each price must be a positive whole number of cents and a multiple of the option's tick: of
        its ``below_tick`` for a price under its ``cutoff_price``, and of its ``above_tick`` at or
        above it. Where the option gives no tick for the price, a whole number of cents is the whole
        rule. The library never rounds a price: one off its tick is refused, and each price is sent
        exactly as given.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest must pass ``time_in_force="gtc"`` (good till cancelled).

        Args:
            symbol: The underlying's symbol; trimmed and upper-cased by the lookup.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"debit"``; a buy marked ``"credit"`` is refused.
            price: The limit price per share of the option.
            expiration_date: The option's expiration date, a ``datetime.date`` or a ``"YYYY-MM-DD"``
                string; for a ``datetime``, pass its ``.date()``.
            strike: The option's strike price.
            option_type: ``"call"`` or ``"put"``.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``None``, ``float`` or ``bool``
                number or a ``datetime`` expiration date; nothing is sent.
            ValueError: An argument's value is refused, such as a fractional quantity or a price off
                the option's tick; no order is sent. ``account_number`` isn't one of the listed
                accounts, or matches two of them only when letter case is ignored; no order is sent.
            OptionNotFoundError: No option matches the contract; no order is sent.
            AmbiguousOptionError: Several options match the contract; no order is sent.
            NoTradableChainError: The symbol has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            IncompleteResponseError: The option's record has no URL; no order is sent.
            RequestFailedError: A request failed. A failure of the POST after it was sent, such as a
                5xx, a read or write timeout or a dropped connection, carries the note "The order
                may have been placed, so read the open orders and the recent order history before
                placing it again." A 4xx refusal other than a 408 or 409 carries none, and a reply
                that can't be read as an order ends its message with the same advice. The recent
                order history is ``get_all_option_orders``, called with the ``account_number`` the
                order was placed with; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for, such as a page of the account listing that isn't a page of
                results or links off Robinhood's hosts; no order is sent. After the POST, a reply
                that can't be read as an order, or holds no order id, raises it too, and the order
                may have been placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read, such as an account listing entry that isn't a JSON object, an ``is_default``
                that can't be read (without ``account_number``), an ``account_number`` that isn't a
                string (given ``account_number``), or an account with no URL, no number, or a number
                that isn't ASCII letters and digits; no order is sent.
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
                        limit_price=RawPrice("price", price),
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

        The option is the one ``get_option_instrument_data`` finds for ``symbol``,
        ``expiration_date``, ``strike`` and ``option_type``. The indexes SPX, NDX, VIX, RUT and XSP
        are taken too: a contract two of an index's chains list raises ``AmbiguousOptionError``;
        order it with ``order_sell_option_limit_by_id``.

        Each price must be a positive whole number of cents and a multiple of the option's tick: of
        its ``below_tick`` for a price under its ``cutoff_price``, and of its ``above_tick`` at or
        above it. Where the option gives no tick for the price, a whole number of cents is the whole
        rule. The library never rounds a price: one off its tick is refused, and each price is sent
        exactly as given.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest must pass ``time_in_force="gtc"`` (good till cancelled).

        Args:
            symbol: The underlying's symbol; trimmed and upper-cased by the lookup.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"credit"``; a sell marked ``"debit"`` is refused.
            price: The limit price per share of the option.
            expiration_date: The option's expiration date, a ``datetime.date`` or a ``"YYYY-MM-DD"``
                string; for a ``datetime``, pass its ``.date()``.
            strike: The option's strike price.
            option_type: ``"call"`` or ``"put"``.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``None``, ``float`` or ``bool``
                number or a ``datetime`` expiration date; nothing is sent.
            ValueError: An argument's value is refused, such as a fractional quantity or a price off
                the option's tick; no order is sent. ``account_number`` isn't one of the listed
                accounts, or matches two of them only when letter case is ignored; no order is sent.
            OptionNotFoundError: No option matches the contract; no order is sent.
            AmbiguousOptionError: Several options match the contract; no order is sent.
            NoTradableChainError: The symbol has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            IncompleteResponseError: The option's record has no URL; no order is sent.
            RequestFailedError: A request failed. A failure of the POST after it was sent, such as a
                5xx, a read or write timeout or a dropped connection, carries the note "The order
                may have been placed, so read the open orders and the recent order history before
                placing it again." A 4xx refusal other than a 408 or 409 carries none, and a reply
                that can't be read as an order ends its message with the same advice. The recent
                order history is ``get_all_option_orders``, called with the ``account_number`` the
                order was placed with; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for, such as a page of the account listing that isn't a page of
                results or links off Robinhood's hosts; no order is sent. After the POST, a reply
                that can't be read as an order, or holds no order id, raises it too, and the order
                may have been placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read, such as an account listing entry that isn't a JSON object, an ``is_default``
                that can't be read (without ``account_number``), an ``account_number`` that isn't a
                string (given ``account_number``), or an account with no URL, no number, or a number
                that isn't ASCII letters and digits; no order is sent.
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
                        limit_price=RawPrice("price", price),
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

        The option is the one ``get_option_instrument_data`` finds for ``symbol``,
        ``expiration_date``, ``strike`` and ``option_type``. The indexes SPX, NDX, VIX, RUT and XSP
        are taken too: a contract two of an index's chains list raises ``AmbiguousOptionError``;
        order it with ``order_buy_option_stop_limit_by_id``.

        Each price must be a positive whole number of cents and a multiple of the option's tick: of
        its ``below_tick`` for a price under its ``cutoff_price``, and of its ``above_tick`` at or
        above it. Where the option gives no tick for the price, a whole number of cents is the whole
        rule. The library never rounds a price: one off its tick is refused, and each price is sent
        exactly as given.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest, a protective stop-limit included, must pass
        ``time_in_force="gtc"`` (good till cancelled).

        Args:
            symbol: The underlying's symbol; trimmed and upper-cased by the lookup.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"debit"``; a buy marked ``"credit"`` is refused.
            limit_price: The limit price per share of the option, once triggered.
            stop_price: The price that triggers the order.
            expiration_date: The option's expiration date, a ``datetime.date`` or a ``"YYYY-MM-DD"``
                string; for a ``datetime``, pass its ``.date()``.
            strike: The option's strike price.
            option_type: ``"call"`` or ``"put"``.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``None``, ``float`` or ``bool``
                number or a ``datetime`` expiration date; nothing is sent.
            ValueError: An argument's value is refused, such as a fractional quantity or a price off
                the option's tick; no order is sent. ``account_number`` isn't one of the listed
                accounts, or matches two of them only when letter case is ignored; no order is sent.
            OptionNotFoundError: No option matches the contract; no order is sent.
            AmbiguousOptionError: Several options match the contract; no order is sent.
            NoTradableChainError: The symbol has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            IncompleteResponseError: The option's record has no URL; no order is sent.
            RequestFailedError: A request failed. A failure of the POST after it was sent, such as a
                5xx, a read or write timeout or a dropped connection, carries the note "The order
                may have been placed, so read the open orders and the recent order history before
                placing it again." A 4xx refusal other than a 408 or 409 carries none, and a reply
                that can't be read as an order ends its message with the same advice. The recent
                order history is ``get_all_option_orders``, called with the ``account_number`` the
                order was placed with; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for, such as a page of the account listing that isn't a page of
                results or links off Robinhood's hosts; no order is sent. After the POST, a reply
                that can't be read as an order, or holds no order id, raises it too, and the order
                may have been placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read, such as an account listing entry that isn't a JSON object, an ``is_default``
                that can't be read (without ``account_number``), an ``account_number`` that isn't a
                string (given ``account_number``), or an account with no URL, no number, or a number
                that isn't ASCII letters and digits; no order is sent.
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
                        limit_price=RawPrice("limit_price", limit_price),
                        stop_price=RawPrice("stop_price", stop_price),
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

        The option is the one ``get_option_instrument_data`` finds for ``symbol``,
        ``expiration_date``, ``strike`` and ``option_type``. The indexes SPX, NDX, VIX, RUT and XSP
        are taken too: a contract two of an index's chains list raises ``AmbiguousOptionError``;
        order it with ``order_sell_option_stop_limit_by_id``.

        Each price must be a positive whole number of cents and a multiple of the option's tick: of
        its ``below_tick`` for a price under its ``cutoff_price``, and of its ``above_tick`` at or
        above it. Where the option gives no tick for the price, a whole number of cents is the whole
        rule. The library never rounds a price: one off its tick is refused, and each price is sent
        exactly as given.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest, a protective stop-limit included, must pass
        ``time_in_force="gtc"`` (good till cancelled).

        Args:
            symbol: The underlying's symbol; trimmed and upper-cased by the lookup.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"credit"``; a sell marked ``"debit"`` is refused.
            limit_price: The limit price per share of the option, once triggered.
            stop_price: The price that triggers the order.
            expiration_date: The option's expiration date, a ``datetime.date`` or a ``"YYYY-MM-DD"``
                string; for a ``datetime``, pass its ``.date()``.
            strike: The option's strike price.
            option_type: ``"call"`` or ``"put"``.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``None``, ``float`` or ``bool``
                number or a ``datetime`` expiration date; nothing is sent.
            ValueError: An argument's value is refused, such as a fractional quantity or a price off
                the option's tick; no order is sent. ``account_number`` isn't one of the listed
                accounts, or matches two of them only when letter case is ignored; no order is sent.
            OptionNotFoundError: No option matches the contract; no order is sent.
            AmbiguousOptionError: Several options match the contract; no order is sent.
            NoTradableChainError: The symbol has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            IncompleteResponseError: The option's record has no URL; no order is sent.
            RequestFailedError: A request failed. A failure of the POST after it was sent, such as a
                5xx, a read or write timeout or a dropped connection, carries the note "The order
                may have been placed, so read the open orders and the recent order history before
                placing it again." A 4xx refusal other than a 408 or 409 carries none, and a reply
                that can't be read as an order ends its message with the same advice. The recent
                order history is ``get_all_option_orders``, called with the ``account_number`` the
                order was placed with; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for, such as a page of the account listing that isn't a page of
                results or links off Robinhood's hosts; no order is sent. After the POST, a reply
                that can't be read as an order, or holds no order id, raises it too, and the order
                may have been placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read, such as an account listing entry that isn't a JSON object, an ``is_default``
                that can't be read (without ``account_number``), an ``account_number`` that isn't a
                string (given ``account_number``), or an account with no URL, no number, or a number
                that isn't ASCII letters and digits; no order is sent.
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
                        limit_price=RawPrice("limit_price", limit_price),
                        stop_price=RawPrice("stop_price", stop_price),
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

        The option is the one ``get_option_instrument_data`` finds for ``symbol``,
        ``expiration_date``, ``strike`` and ``option_type``. The indexes SPX, NDX, VIX, RUT and XSP
        are taken too: a contract two of an index's chains list raises ``AmbiguousOptionError``;
        order it with ``order_buy_option_market_by_id``.

        The order is sent as a market order with no price of the library's own: no limit, collar or
        price is added, and it fills at the market price. It defaults to good-for-day
        (``time_in_force="gfd"``), and ``"gtc"`` is refused for it.

        Args:
            symbol: The underlying's symbol; trimmed and upper-cased by the lookup.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"debit"``; a buy marked ``"credit"`` is refused.
            expiration_date: The option's expiration date, a ``datetime.date`` or a ``"YYYY-MM-DD"``
                string; for a ``datetime``, pass its ``.date()``.
            strike: The option's strike price.
            option_type: ``"call"`` or ``"put"``.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``None``, ``float`` or ``bool``
                number or a ``datetime`` expiration date; nothing is sent.
            ValueError: An argument's value is refused, such as a fractional quantity or
                ``time_in_force`` ``"gtc"``; nothing is sent. ``account_number`` isn't one of the
                listed accounts, or matches two of them only when letter case is ignored; no order
                is sent.
            OptionNotFoundError: No option matches the contract; no order is sent.
            AmbiguousOptionError: Several options match the contract; no order is sent.
            NoTradableChainError: The symbol has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            IncompleteResponseError: The option's record has no URL; no order is sent.
            RequestFailedError: A request failed. A failure of the POST after it was sent, such as a
                5xx, a read or write timeout or a dropped connection, carries the note "The order
                may have been placed, so read the open orders and the recent order history before
                placing it again." A 4xx refusal other than a 408 or 409 carries none, and a reply
                that can't be read as an order ends its message with the same advice. The recent
                order history is ``get_all_option_orders``, called with the ``account_number`` the
                order was placed with; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for, such as a page of the account listing that isn't a page of
                results or links off Robinhood's hosts; no order is sent. After the POST, a reply
                that can't be read as an order, or holds no order id, raises it too, and the order
                may have been placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read, such as an account listing entry that isn't a JSON object, an ``is_default``
                that can't be read (without ``account_number``), an ``account_number`` that isn't a
                string (given ``account_number``), or an account with no URL, no number, or a number
                that isn't ASCII letters and digits; no order is sent.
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

        The option is the one ``get_option_instrument_data`` finds for ``symbol``,
        ``expiration_date``, ``strike`` and ``option_type``. The indexes SPX, NDX, VIX, RUT and XSP
        are taken too: a contract two of an index's chains list raises ``AmbiguousOptionError``;
        order it with ``order_sell_option_market_by_id``.

        The order is sent as a market order with no price of the library's own: no limit, collar or
        price is added, and it fills at the market price. It defaults to good-for-day
        (``time_in_force="gfd"``), and ``"gtc"`` is refused for it.

        Args:
            symbol: The underlying's symbol; trimmed and upper-cased by the lookup.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"credit"``; a sell marked ``"debit"`` is refused.
            expiration_date: The option's expiration date, a ``datetime.date`` or a ``"YYYY-MM-DD"``
                string; for a ``datetime``, pass its ``.date()``.
            strike: The option's strike price.
            option_type: ``"call"`` or ``"put"``.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``None``, ``float`` or ``bool``
                number or a ``datetime`` expiration date; nothing is sent.
            ValueError: An argument's value is refused, such as a fractional quantity or
                ``time_in_force`` ``"gtc"``; nothing is sent. ``account_number`` isn't one of the
                listed accounts, or matches two of them only when letter case is ignored; no order
                is sent.
            OptionNotFoundError: No option matches the contract; no order is sent.
            AmbiguousOptionError: Several options match the contract; no order is sent.
            NoTradableChainError: The symbol has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            IncompleteResponseError: The option's record has no URL; no order is sent.
            RequestFailedError: A request failed. A failure of the POST after it was sent, such as a
                5xx, a read or write timeout or a dropped connection, carries the note "The order
                may have been placed, so read the open orders and the recent order history before
                placing it again." A 4xx refusal other than a 408 or 409 carries none, and a reply
                that can't be read as an order ends its message with the same advice. The recent
                order history is ``get_all_option_orders``, called with the ``account_number`` the
                order was placed with; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for, such as a page of the account listing that isn't a page of
                results or links off Robinhood's hosts; no order is sent. After the POST, a reply
                that can't be read as an order, or holds no order id, raises it too, and the order
                may have been placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read, such as an account listing entry that isn't a JSON object, an ``is_default``
                that can't be read (without ``account_number``), an ``account_number`` that isn't a
                string (given ``account_number``), or an account with no URL, no number, or a number
                that isn't ASCII letters and digits; no order is sent.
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

        The option is the one ``get_option_instrument_data_by_id`` reads for ``option_id``, an index
        option's included. With ``position_effect="close"``, the order is sent whatever the option's
        ``state``, for Robinhood to accept or refuse.

        Each price must be a positive whole number of cents and a multiple of the option's tick: of
        its ``below_tick`` for a price under its ``cutoff_price``, and of its ``above_tick`` at or
        above it. Where the option gives no tick for the price, a whole number of cents is the whole
        rule. The library never rounds a price: one off its tick is refused, and each price is sent
        exactly as given.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest must pass ``time_in_force="gtc"`` (good till cancelled).

        Args:
            option_id: The option's id.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"debit"``; a buy marked ``"credit"`` is refused.
            price: The limit price per share of the option.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``None``, ``float`` or ``bool``
                number; nothing is sent.
            ValueError: An argument's value is refused, such as a fractional quantity or a price off
                the option's tick; no order is sent. ``account_number`` isn't one of the listed
                accounts, or matches two of them only when letter case is ignored; no order is sent.
            OptionNotFoundError: No option has that id; no order is sent.
            InactiveOptionError: ``position_effect`` is ``"open"`` and the option's ``state`` isn't
                ``"active"``; no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``state``; no order is sent.
            RequestFailedError: A request failed. A failure of the POST after it was sent, such as a
                5xx, a read or write timeout or a dropped connection, carries the note "The order
                may have been placed, so read the open orders and the recent order history before
                placing it again." A 4xx refusal other than a 408 or 409 carries none, and a reply
                that can't be read as an order ends its message with the same advice. The recent
                order history is ``get_all_option_orders``, called with the ``account_number`` the
                order was placed with; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for, such as a page of the account listing that isn't a page of
                results or links off Robinhood's hosts; no order is sent. After the POST, a reply
                that can't be read as an order, or holds no order id, raises it too, and the order
                may have been placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read, such as an account listing entry that isn't a JSON object, an ``is_default``
                that can't be read (without ``account_number``), an ``account_number`` that isn't a
                string (given ``account_number``), or an account with no URL, no number, or a number
                that isn't ASCII letters and digits; no order is sent.
        """
        return await self._run(
            place_single_leg(
                self._state,
                single_leg_order(
                    "buy",
                    "limit",
                    RawOptionId(option_id),
                    SingleLegArgs(
                        quantity=quantity,
                        position_effect=position_effect,
                        credit_or_debit=credit_or_debit,
                        limit_price=RawPrice("price", price),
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

        The option is the one ``get_option_instrument_data_by_id`` reads for ``option_id``, an index
        option's included. With ``position_effect="close"``, the order is sent whatever the option's
        ``state``, for Robinhood to accept or refuse.

        Each price must be a positive whole number of cents and a multiple of the option's tick: of
        its ``below_tick`` for a price under its ``cutoff_price``, and of its ``above_tick`` at or
        above it. Where the option gives no tick for the price, a whole number of cents is the whole
        rule. The library never rounds a price: one off its tick is refused, and each price is sent
        exactly as given.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest must pass ``time_in_force="gtc"`` (good till cancelled).

        Args:
            option_id: The option's id.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"credit"``; a sell marked ``"debit"`` is refused.
            price: The limit price per share of the option.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``None``, ``float`` or ``bool``
                number; nothing is sent.
            ValueError: An argument's value is refused, such as a fractional quantity or a price off
                the option's tick; no order is sent. ``account_number`` isn't one of the listed
                accounts, or matches two of them only when letter case is ignored; no order is sent.
            OptionNotFoundError: No option has that id; no order is sent.
            InactiveOptionError: ``position_effect`` is ``"open"`` and the option's ``state`` isn't
                ``"active"``; no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``state``; no order is sent.
            RequestFailedError: A request failed. A failure of the POST after it was sent, such as a
                5xx, a read or write timeout or a dropped connection, carries the note "The order
                may have been placed, so read the open orders and the recent order history before
                placing it again." A 4xx refusal other than a 408 or 409 carries none, and a reply
                that can't be read as an order ends its message with the same advice. The recent
                order history is ``get_all_option_orders``, called with the ``account_number`` the
                order was placed with; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for, such as a page of the account listing that isn't a page of
                results or links off Robinhood's hosts; no order is sent. After the POST, a reply
                that can't be read as an order, or holds no order id, raises it too, and the order
                may have been placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read, such as an account listing entry that isn't a JSON object, an ``is_default``
                that can't be read (without ``account_number``), an ``account_number`` that isn't a
                string (given ``account_number``), or an account with no URL, no number, or a number
                that isn't ASCII letters and digits; no order is sent.
        """
        return await self._run(
            place_single_leg(
                self._state,
                single_leg_order(
                    "sell",
                    "limit",
                    RawOptionId(option_id),
                    SingleLegArgs(
                        quantity=quantity,
                        position_effect=position_effect,
                        credit_or_debit=credit_or_debit,
                        limit_price=RawPrice("price", price),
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

        The option is the one ``get_option_instrument_data_by_id`` reads for ``option_id``, an index
        option's included. With ``position_effect="close"``, the order is sent whatever the option's
        ``state``, for Robinhood to accept or refuse.

        Each price must be a positive whole number of cents and a multiple of the option's tick: of
        its ``below_tick`` for a price under its ``cutoff_price``, and of its ``above_tick`` at or
        above it. Where the option gives no tick for the price, a whole number of cents is the whole
        rule. The library never rounds a price: one off its tick is refused, and each price is sent
        exactly as given.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest, a protective stop-limit included, must pass
        ``time_in_force="gtc"`` (good till cancelled).

        Args:
            option_id: The option's id.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"debit"``; a buy marked ``"credit"`` is refused.
            limit_price: The limit price per share of the option, once triggered.
            stop_price: The price that triggers the order.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``None``, ``float`` or ``bool``
                number; nothing is sent.
            ValueError: An argument's value is refused, such as a fractional quantity or a price off
                the option's tick; no order is sent. ``account_number`` isn't one of the listed
                accounts, or matches two of them only when letter case is ignored; no order is sent.
            OptionNotFoundError: No option has that id; no order is sent.
            InactiveOptionError: ``position_effect`` is ``"open"`` and the option's ``state`` isn't
                ``"active"``; no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``state``; no order is sent.
            RequestFailedError: A request failed. A failure of the POST after it was sent, such as a
                5xx, a read or write timeout or a dropped connection, carries the note "The order
                may have been placed, so read the open orders and the recent order history before
                placing it again." A 4xx refusal other than a 408 or 409 carries none, and a reply
                that can't be read as an order ends its message with the same advice. The recent
                order history is ``get_all_option_orders``, called with the ``account_number`` the
                order was placed with; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for, such as a page of the account listing that isn't a page of
                results or links off Robinhood's hosts; no order is sent. After the POST, a reply
                that can't be read as an order, or holds no order id, raises it too, and the order
                may have been placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read, such as an account listing entry that isn't a JSON object, an ``is_default``
                that can't be read (without ``account_number``), an ``account_number`` that isn't a
                string (given ``account_number``), or an account with no URL, no number, or a number
                that isn't ASCII letters and digits; no order is sent.
        """
        return await self._run(
            place_single_leg(
                self._state,
                single_leg_order(
                    "buy",
                    "stop_limit",
                    RawOptionId(option_id),
                    SingleLegArgs(
                        quantity=quantity,
                        position_effect=position_effect,
                        credit_or_debit=credit_or_debit,
                        limit_price=RawPrice("limit_price", limit_price),
                        stop_price=RawPrice("stop_price", stop_price),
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

        The option is the one ``get_option_instrument_data_by_id`` reads for ``option_id``, an index
        option's included. With ``position_effect="close"``, the order is sent whatever the option's
        ``state``, for Robinhood to accept or refuse.

        Each price must be a positive whole number of cents and a multiple of the option's tick: of
        its ``below_tick`` for a price under its ``cutoff_price``, and of its ``above_tick`` at or
        above it. Where the option gives no tick for the price, a whole number of cents is the whole
        rule. The library never rounds a price: one off its tick is refused, and each price is sent
        exactly as given.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest, a protective stop-limit included, must pass
        ``time_in_force="gtc"`` (good till cancelled).

        Args:
            option_id: The option's id.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"credit"``; a sell marked ``"debit"`` is refused.
            limit_price: The limit price per share of the option, once triggered.
            stop_price: The price that triggers the order.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``None``, ``float`` or ``bool``
                number; nothing is sent.
            ValueError: An argument's value is refused, such as a fractional quantity or a price off
                the option's tick; no order is sent. ``account_number`` isn't one of the listed
                accounts, or matches two of them only when letter case is ignored; no order is sent.
            OptionNotFoundError: No option has that id; no order is sent.
            InactiveOptionError: ``position_effect`` is ``"open"`` and the option's ``state`` isn't
                ``"active"``; no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``state``; no order is sent.
            RequestFailedError: A request failed. A failure of the POST after it was sent, such as a
                5xx, a read or write timeout or a dropped connection, carries the note "The order
                may have been placed, so read the open orders and the recent order history before
                placing it again." A 4xx refusal other than a 408 or 409 carries none, and a reply
                that can't be read as an order ends its message with the same advice. The recent
                order history is ``get_all_option_orders``, called with the ``account_number`` the
                order was placed with; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for, such as a page of the account listing that isn't a page of
                results or links off Robinhood's hosts; no order is sent. After the POST, a reply
                that can't be read as an order, or holds no order id, raises it too, and the order
                may have been placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read, such as an account listing entry that isn't a JSON object, an ``is_default``
                that can't be read (without ``account_number``), an ``account_number`` that isn't a
                string (given ``account_number``), or an account with no URL, no number, or a number
                that isn't ASCII letters and digits; no order is sent.
        """
        return await self._run(
            place_single_leg(
                self._state,
                single_leg_order(
                    "sell",
                    "stop_limit",
                    RawOptionId(option_id),
                    SingleLegArgs(
                        quantity=quantity,
                        position_effect=position_effect,
                        credit_or_debit=credit_or_debit,
                        limit_price=RawPrice("limit_price", limit_price),
                        stop_price=RawPrice("stop_price", stop_price),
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

        The option is the one ``get_option_instrument_data_by_id`` reads for ``option_id``, an index
        option's included. With ``position_effect="close"``, the order is sent whatever the option's
        ``state``, for Robinhood to accept or refuse.

        The order is sent as a market order with no price of the library's own: no limit, collar or
        price is added, and it fills at the market price. It defaults to good-for-day
        (``time_in_force="gfd"``), and ``"gtc"`` is refused for it.

        Args:
            option_id: The option's id.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"debit"``; a buy marked ``"credit"`` is refused.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``None``, ``float`` or ``bool``
                number; nothing is sent.
            ValueError: An argument's value is refused, such as a fractional quantity or
                ``time_in_force`` ``"gtc"``; nothing is sent. ``account_number`` isn't one of the
                listed accounts, or matches two of them only when letter case is ignored; no order
                is sent.
            OptionNotFoundError: No option has that id; no order is sent.
            InactiveOptionError: ``position_effect`` is ``"open"`` and the option's ``state`` isn't
                ``"active"``; no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``state``; no order is sent.
            RequestFailedError: A request failed. A failure of the POST after it was sent, such as a
                5xx, a read or write timeout or a dropped connection, carries the note "The order
                may have been placed, so read the open orders and the recent order history before
                placing it again." A 4xx refusal other than a 408 or 409 carries none, and a reply
                that can't be read as an order ends its message with the same advice. The recent
                order history is ``get_all_option_orders``, called with the ``account_number`` the
                order was placed with; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for, such as a page of the account listing that isn't a page of
                results or links off Robinhood's hosts; no order is sent. After the POST, a reply
                that can't be read as an order, or holds no order id, raises it too, and the order
                may have been placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read, such as an account listing entry that isn't a JSON object, an ``is_default``
                that can't be read (without ``account_number``), an ``account_number`` that isn't a
                string (given ``account_number``), or an account with no URL, no number, or a number
                that isn't ASCII letters and digits; no order is sent.
        """
        return await self._run(
            place_single_leg(
                self._state,
                single_leg_order(
                    "buy",
                    "market",
                    RawOptionId(option_id),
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

        The option is the one ``get_option_instrument_data_by_id`` reads for ``option_id``, an index
        option's included. With ``position_effect="close"``, the order is sent whatever the option's
        ``state``, for Robinhood to accept or refuse.

        The order is sent as a market order with no price of the library's own: no limit, collar or
        price is added, and it fills at the market price. It defaults to good-for-day
        (``time_in_force="gfd"``), and ``"gtc"`` is refused for it.

        Args:
            option_id: The option's id.
            quantity: The number of contracts, a positive whole number.
            position_effect: ``"open"`` or ``"close"``.
            credit_or_debit: ``"credit"``; a sell marked ``"debit"`` is refused.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``None``, ``float`` or ``bool``
                number; nothing is sent.
            ValueError: An argument's value is refused, such as a fractional quantity or
                ``time_in_force`` ``"gtc"``; nothing is sent. ``account_number`` isn't one of the
                listed accounts, or matches two of them only when letter case is ignored; no order
                is sent.
            OptionNotFoundError: No option has that id; no order is sent.
            InactiveOptionError: ``position_effect`` is ``"open"`` and the option's ``state`` isn't
                ``"active"``; no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``state``; no order is sent.
            RequestFailedError: A request failed. A failure of the POST after it was sent, such as a
                5xx, a read or write timeout or a dropped connection, carries the note "The order
                may have been placed, so read the open orders and the recent order history before
                placing it again." A 4xx refusal other than a 408 or 409 carries none, and a reply
                that can't be read as an order ends its message with the same advice. The recent
                order history is ``get_all_option_orders``, called with the ``account_number`` the
                order was placed with; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for, such as a page of the account listing that isn't a page of
                results or links off Robinhood's hosts; no order is sent. After the POST, a reply
                that can't be read as an order, or holds no order id, raises it too, and the order
                may have been placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read, such as an account listing entry that isn't a JSON object, an ``is_default``
                that can't be read (without ``account_number``), an ``account_number`` that isn't a
                string (given ``account_number``), or an account with no URL, no number, or a number
                that isn't ASCII letters and digits; no order is sent.
        """
        return await self._run(
            place_single_leg(
                self._state,
                single_leg_order(
                    "sell",
                    "market",
                    RawOptionId(option_id),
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
