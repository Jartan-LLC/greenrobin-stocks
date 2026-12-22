"""Single-leg option orders on ``Client`` and ``AsyncClient``: guarded method pairs.

Each method checks its arguments with ``single_leg_order`` after the login guard and before
any routine exists: on ``Client`` when it is called, on ``AsyncClient`` when its coroutine is
awaited. A refusal sends nothing on either client. The method then resolves ``ref_id`` with
``check_ref_id``, which refuses one the same way, and runs ``place_single_leg`` with it. A method
and its ``_by_id`` twin differ only in how they name the option.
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
from greenrobin_stocks._orders.ids import check_ref_id


class SyncMethods(SyncCore):
    """The single-leg option order methods on ``Client``."""

    @requires_login
    def order_buy_option_limit(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        position_effect: str,
        price: Decimal | str | int,
        *,
        expiration_date: str | datetime.date,
        strike: Decimal | str | int,
        option_type: str,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        ref_id: str | None = None,
    ) -> OptionOrder:
        """Buy one option, named by its contract, with a limit order.

        The option-order rules in the client's docstring hold for it: how a contract names the
        option, the index rule, the price tick and what each argument takes;
        ``order_buy_option_limit_by_id`` names the option by its id, as an index contract two chains
        list needs.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest must pass ``time_in_force="gtc"`` (good till cancelled).

        Args:
            symbol: The underlying's symbol.
            quantity: The number of contracts.
            position_effect: ``"open"`` or ``"close"``.
            price: The limit price per share of the option.
            expiration_date: The option's expiration date.
            strike: The option's strike price.
            option_type: ``"call"`` or ``"put"``.
            account_number: The account to place the order in, or ``None`` for the default account.
            time_in_force: How long the order stays open, ``"gfd"`` by default.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens as
                ``str(uuid.uuid4())`` writes it, sent as given, or ``None``, the default, to send a
                fresh one; an error after which the order may have been placed holds it as
                ``ref_id`` and in its note or message.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type; nothing is sent.
            ValueError: An argument's value is refused, an opening order's option isn't tradable, or
                ``account_number`` isn't one of the listed accounts; no order is sent.
            OptionNotFoundError: No option matches the contract, or the one that does isn't active,
                whether the order opens or closes; no order is sent.
            AmbiguousOptionError: Several options match the contract; no order is sent.
            NoTradableChainError: The symbol has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            DefaultAccountError: Without ``account_number``, there is no default account to use; no
                order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``tradability``; no order is sent.
            RequestFailedError: A request failed. The order's POST is never resent after a
                timeout, a lost connection or any answer but a 401, which gets one resend, with the
                same ``ref_id``, once the session is renewed. The resend carries a caller's
                ``ref_id`` unchanged too. A failure of the POST after it was sent, such as a 5xx, a
                read or write timeout or a dropped connection, carries the note "The order may
                have been placed, so read the open orders and the recent order history before
                placing it again; its ref_id is <ref_id>." and its ``ref_id`` holds the ``ref_id``
                sent. A 4xx refusal other than a 408 or 409 carries neither, and a reply that
                can't be read as an order ends its message with the same advice, naming the
                ``ref_id``, and holds it as ``ref_id`` too. The recent order history is
                ``get_all_option_orders``, called with the ``account_number`` the order was placed
                with; an order that filled is no longer open, so the open orders alone won't show
                it. Look the order up by its ``ref_id``, which each ``OptionOrder`` that
                ``get_all_option_orders`` returns holds, before placing it again: don't rely on
                Robinhood deduplicating a resent or reused ``ref_id``.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for; no order is sent. After the POST, a reply that can't be
                read as an order, or holds no order id, raises it too, and the order may have been
                placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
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
                        limit_price=RawPrice("price", price),
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
                ref_id=check_ref_id(ref_id),
            )
        )

    @requires_login
    def order_sell_option_limit(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        position_effect: str,
        price: Decimal | str | int,
        *,
        expiration_date: str | datetime.date,
        strike: Decimal | str | int,
        option_type: str,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        ref_id: str | None = None,
    ) -> OptionOrder:
        """Sell one option, named by its contract, with a limit order.

        The option-order rules in the client's docstring hold for it: how a contract names the
        option, the index rule, the price tick and what each argument takes;
        ``order_sell_option_limit_by_id`` names the option by its id, as an index contract two
        chains list needs.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest must pass ``time_in_force="gtc"`` (good till cancelled).

        Args:
            symbol: The underlying's symbol.
            quantity: The number of contracts.
            position_effect: ``"open"`` or ``"close"``.
            price: The limit price per share of the option.
            expiration_date: The option's expiration date.
            strike: The option's strike price.
            option_type: ``"call"`` or ``"put"``.
            account_number: The account to place the order in, or ``None`` for the default account.
            time_in_force: How long the order stays open, ``"gfd"`` by default.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens as
                ``str(uuid.uuid4())`` writes it, sent as given, or ``None``, the default, to send a
                fresh one; an error after which the order may have been placed holds it as
                ``ref_id`` and in its note or message.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type; nothing is sent.
            ValueError: An argument's value is refused, an opening order's option isn't tradable, or
                ``account_number`` isn't one of the listed accounts; no order is sent.
            OptionNotFoundError: No option matches the contract, or the one that does isn't active,
                whether the order opens or closes; no order is sent.
            AmbiguousOptionError: Several options match the contract; no order is sent.
            NoTradableChainError: The symbol has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            DefaultAccountError: Without ``account_number``, there is no default account to use; no
                order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``tradability``; no order is sent.
            RequestFailedError: A request failed. The order's POST is never resent after a
                timeout, a lost connection or any answer but a 401, which gets one resend, with the
                same ``ref_id``, once the session is renewed. The resend carries a caller's
                ``ref_id`` unchanged too. A failure of the POST after it was sent, such as a 5xx, a
                read or write timeout or a dropped connection, carries the note "The order may
                have been placed, so read the open orders and the recent order history before
                placing it again; its ref_id is <ref_id>." and its ``ref_id`` holds the ``ref_id``
                sent. A 4xx refusal other than a 408 or 409 carries neither, and a reply that
                can't be read as an order ends its message with the same advice, naming the
                ``ref_id``, and holds it as ``ref_id`` too. The recent order history is
                ``get_all_option_orders``, called with the ``account_number`` the order was placed
                with; an order that filled is no longer open, so the open orders alone won't show
                it. Look the order up by its ``ref_id``, which each ``OptionOrder`` that
                ``get_all_option_orders`` returns holds, before placing it again: don't rely on
                Robinhood deduplicating a resent or reused ``ref_id``.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for; no order is sent. After the POST, a reply that can't be
                read as an order, or holds no order id, raises it too, and the order may have been
                placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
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
                        limit_price=RawPrice("price", price),
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
                ref_id=check_ref_id(ref_id),
            )
        )

    @requires_login
    def order_buy_option_stop_limit(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        position_effect: str,
        limit_price: Decimal | str | int,
        stop_price: Decimal | str | int,
        *,
        expiration_date: str | datetime.date,
        strike: Decimal | str | int,
        option_type: str,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        ref_id: str | None = None,
    ) -> OptionOrder:
        """Buy one option, named by its contract, with a stop-limit order.

        The option-order rules in the client's docstring hold for it: how a contract names the
        option, the index rule, the price tick and what each argument takes;
        ``order_buy_option_stop_limit_by_id`` names the option by its id, as an index contract two
        chains list needs.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest, a protective stop-limit included, must pass
        ``time_in_force="gtc"`` (good till cancelled).

        Args:
            symbol: The underlying's symbol.
            quantity: The number of contracts.
            position_effect: ``"open"`` or ``"close"``.
            limit_price: The limit price per share of the option, once triggered.
            stop_price: The price that triggers the order.
            expiration_date: The option's expiration date.
            strike: The option's strike price.
            option_type: ``"call"`` or ``"put"``.
            account_number: The account to place the order in, or ``None`` for the default account.
            time_in_force: How long the order stays open, ``"gfd"`` by default.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens as
                ``str(uuid.uuid4())`` writes it, sent as given, or ``None``, the default, to send a
                fresh one; an error after which the order may have been placed holds it as
                ``ref_id`` and in its note or message.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type; nothing is sent.
            ValueError: An argument's value is refused, an opening order's option isn't tradable, or
                ``account_number`` isn't one of the listed accounts; no order is sent.
            OptionNotFoundError: No option matches the contract, or the one that does isn't active,
                whether the order opens or closes; no order is sent.
            AmbiguousOptionError: Several options match the contract; no order is sent.
            NoTradableChainError: The symbol has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            DefaultAccountError: Without ``account_number``, there is no default account to use; no
                order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``tradability``; no order is sent.
            RequestFailedError: A request failed. The order's POST is never resent after a
                timeout, a lost connection or any answer but a 401, which gets one resend, with the
                same ``ref_id``, once the session is renewed. The resend carries a caller's
                ``ref_id`` unchanged too. A failure of the POST after it was sent, such as a 5xx, a
                read or write timeout or a dropped connection, carries the note "The order may
                have been placed, so read the open orders and the recent order history before
                placing it again; its ref_id is <ref_id>." and its ``ref_id`` holds the ``ref_id``
                sent. A 4xx refusal other than a 408 or 409 carries neither, and a reply that
                can't be read as an order ends its message with the same advice, naming the
                ``ref_id``, and holds it as ``ref_id`` too. The recent order history is
                ``get_all_option_orders``, called with the ``account_number`` the order was placed
                with; an order that filled is no longer open, so the open orders alone won't show
                it. Look the order up by its ``ref_id``, which each ``OptionOrder`` that
                ``get_all_option_orders`` returns holds, before placing it again: don't rely on
                Robinhood deduplicating a resent or reused ``ref_id``.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for; no order is sent. After the POST, a reply that can't be
                read as an order, or holds no order id, raises it too, and the order may have been
                placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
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
                        limit_price=RawPrice("limit_price", limit_price),
                        stop_price=RawPrice("stop_price", stop_price),
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
                ref_id=check_ref_id(ref_id),
            )
        )

    @requires_login
    def order_sell_option_stop_limit(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        position_effect: str,
        limit_price: Decimal | str | int,
        stop_price: Decimal | str | int,
        *,
        expiration_date: str | datetime.date,
        strike: Decimal | str | int,
        option_type: str,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        ref_id: str | None = None,
    ) -> OptionOrder:
        """Sell one option, named by its contract, with a stop-limit order.

        The option-order rules in the client's docstring hold for it: how a contract names the
        option, the index rule, the price tick and what each argument takes;
        ``order_sell_option_stop_limit_by_id`` names the option by its id, as an index contract two
        chains list needs.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest, a protective stop-limit included, must pass
        ``time_in_force="gtc"`` (good till cancelled).

        Args:
            symbol: The underlying's symbol.
            quantity: The number of contracts.
            position_effect: ``"open"`` or ``"close"``.
            limit_price: The limit price per share of the option, once triggered.
            stop_price: The price that triggers the order.
            expiration_date: The option's expiration date.
            strike: The option's strike price.
            option_type: ``"call"`` or ``"put"``.
            account_number: The account to place the order in, or ``None`` for the default account.
            time_in_force: How long the order stays open, ``"gfd"`` by default.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens as
                ``str(uuid.uuid4())`` writes it, sent as given, or ``None``, the default, to send a
                fresh one; an error after which the order may have been placed holds it as
                ``ref_id`` and in its note or message.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type; nothing is sent.
            ValueError: An argument's value is refused, an opening order's option isn't tradable, or
                ``account_number`` isn't one of the listed accounts; no order is sent.
            OptionNotFoundError: No option matches the contract, or the one that does isn't active,
                whether the order opens or closes; no order is sent.
            AmbiguousOptionError: Several options match the contract; no order is sent.
            NoTradableChainError: The symbol has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            DefaultAccountError: Without ``account_number``, there is no default account to use; no
                order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``tradability``; no order is sent.
            RequestFailedError: A request failed. The order's POST is never resent after a
                timeout, a lost connection or any answer but a 401, which gets one resend, with the
                same ``ref_id``, once the session is renewed. The resend carries a caller's
                ``ref_id`` unchanged too. A failure of the POST after it was sent, such as a 5xx, a
                read or write timeout or a dropped connection, carries the note "The order may
                have been placed, so read the open orders and the recent order history before
                placing it again; its ref_id is <ref_id>." and its ``ref_id`` holds the ``ref_id``
                sent. A 4xx refusal other than a 408 or 409 carries neither, and a reply that
                can't be read as an order ends its message with the same advice, naming the
                ``ref_id``, and holds it as ``ref_id`` too. The recent order history is
                ``get_all_option_orders``, called with the ``account_number`` the order was placed
                with; an order that filled is no longer open, so the open orders alone won't show
                it. Look the order up by its ``ref_id``, which each ``OptionOrder`` that
                ``get_all_option_orders`` returns holds, before placing it again: don't rely on
                Robinhood deduplicating a resent or reused ``ref_id``.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for; no order is sent. After the POST, a reply that can't be
                read as an order, or holds no order id, raises it too, and the order may have been
                placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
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
                        limit_price=RawPrice("limit_price", limit_price),
                        stop_price=RawPrice("stop_price", stop_price),
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
                ref_id=check_ref_id(ref_id),
            )
        )

    @requires_login
    def order_buy_option_market(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        position_effect: str,
        *,
        expiration_date: str | datetime.date,
        strike: Decimal | str | int,
        option_type: str,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        ref_id: str | None = None,
    ) -> OptionOrder:
        """Buy one option, named by its contract, at the market price, with a market order.

        The option-order rules in the client's docstring hold for it: how a contract names the
        option, the index rule, the market order and what each argument takes;
        ``order_buy_option_market_by_id`` names the option by its id, as an index contract two
        chains list needs.

        With the default ``"gfd"`` (good for the day), a market order that hasn't filled expires
        at the close; this method refuses ``"gtc"`` (good till cancelled), so no market order
        stays open past the day.

        Args:
            symbol: The underlying's symbol.
            quantity: The number of contracts.
            position_effect: ``"open"`` or ``"close"``.
            expiration_date: The option's expiration date.
            strike: The option's strike price.
            option_type: ``"call"`` or ``"put"``.
            account_number: The account to place the order in, or ``None`` for the default account.
            time_in_force: How long the order stays open, ``"gfd"`` by default.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens as
                ``str(uuid.uuid4())`` writes it, sent as given, or ``None``, the default, to send a
                fresh one; an error after which the order may have been placed holds it as
                ``ref_id`` and in its note or message.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type; nothing is sent.
            ValueError: An opening order's option isn't tradable or ``account_number`` isn't one of
                the listed accounts, refused after the reads, or another argument's value is
                refused before any request, such as ``"gtc"``; no order is sent.
            OptionNotFoundError: No option matches the contract, or the one that does isn't active,
                whether the order opens or closes; no order is sent.
            AmbiguousOptionError: Several options match the contract; no order is sent.
            NoTradableChainError: The symbol has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            DefaultAccountError: Without ``account_number``, there is no default account to use; no
                order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``tradability``; no order is sent.
            RequestFailedError: A request failed. The order's POST is never resent after a
                timeout, a lost connection or any answer but a 401, which gets one resend, with the
                same ``ref_id``, once the session is renewed. The resend carries a caller's
                ``ref_id`` unchanged too. A failure of the POST after it was sent, such as a 5xx, a
                read or write timeout or a dropped connection, carries the note "The order may
                have been placed, so read the open orders and the recent order history before
                placing it again; its ref_id is <ref_id>." and its ``ref_id`` holds the ``ref_id``
                sent. A 4xx refusal other than a 408 or 409 carries neither, and a reply that
                can't be read as an order ends its message with the same advice, naming the
                ``ref_id``, and holds it as ``ref_id`` too. The recent order history is
                ``get_all_option_orders``, called with the ``account_number`` the order was placed
                with; an order that filled is no longer open, so the open orders alone won't show
                it. Look the order up by its ``ref_id``, which each ``OptionOrder`` that
                ``get_all_option_orders`` returns holds, before placing it again: don't rely on
                Robinhood deduplicating a resent or reused ``ref_id``.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for; no order is sent. After the POST, a reply that can't be
                read as an order, or holds no order id, raises it too, and the order may have been
                placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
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
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
                ref_id=check_ref_id(ref_id),
            )
        )

    @requires_login
    def order_sell_option_market(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        position_effect: str,
        *,
        expiration_date: str | datetime.date,
        strike: Decimal | str | int,
        option_type: str,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        ref_id: str | None = None,
    ) -> OptionOrder:
        """Sell one option, named by its contract, at the market price, with a market order.

        The option-order rules in the client's docstring hold for it: how a contract names the
        option, the index rule, the market order and what each argument takes;
        ``order_sell_option_market_by_id`` names the option by its id, as an index contract two
        chains list needs.

        With the default ``"gfd"`` (good for the day), a market order that hasn't filled expires
        at the close; this method refuses ``"gtc"`` (good till cancelled), so no market order
        stays open past the day.

        Args:
            symbol: The underlying's symbol.
            quantity: The number of contracts.
            position_effect: ``"open"`` or ``"close"``.
            expiration_date: The option's expiration date.
            strike: The option's strike price.
            option_type: ``"call"`` or ``"put"``.
            account_number: The account to place the order in, or ``None`` for the default account.
            time_in_force: How long the order stays open, ``"gfd"`` by default.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens as
                ``str(uuid.uuid4())`` writes it, sent as given, or ``None``, the default, to send a
                fresh one; an error after which the order may have been placed holds it as
                ``ref_id`` and in its note or message.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type; nothing is sent.
            ValueError: An opening order's option isn't tradable or ``account_number`` isn't one of
                the listed accounts, refused after the reads, or another argument's value is
                refused before any request, such as ``"gtc"``; no order is sent.
            OptionNotFoundError: No option matches the contract, or the one that does isn't active,
                whether the order opens or closes; no order is sent.
            AmbiguousOptionError: Several options match the contract; no order is sent.
            NoTradableChainError: The symbol has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            DefaultAccountError: Without ``account_number``, there is no default account to use; no
                order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``tradability``; no order is sent.
            RequestFailedError: A request failed. The order's POST is never resent after a
                timeout, a lost connection or any answer but a 401, which gets one resend, with the
                same ``ref_id``, once the session is renewed. The resend carries a caller's
                ``ref_id`` unchanged too. A failure of the POST after it was sent, such as a 5xx, a
                read or write timeout or a dropped connection, carries the note "The order may
                have been placed, so read the open orders and the recent order history before
                placing it again; its ref_id is <ref_id>." and its ``ref_id`` holds the ``ref_id``
                sent. A 4xx refusal other than a 408 or 409 carries neither, and a reply that
                can't be read as an order ends its message with the same advice, naming the
                ``ref_id``, and holds it as ``ref_id`` too. The recent order history is
                ``get_all_option_orders``, called with the ``account_number`` the order was placed
                with; an order that filled is no longer open, so the open orders alone won't show
                it. Look the order up by its ``ref_id``, which each ``OptionOrder`` that
                ``get_all_option_orders`` returns holds, before placing it again: don't rely on
                Robinhood deduplicating a resent or reused ``ref_id``.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for; no order is sent. After the POST, a reply that can't be
                read as an order, or holds no order id, raises it too, and the order may have been
                placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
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
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
                ref_id=check_ref_id(ref_id),
            )
        )

    @requires_login
    def order_buy_option_limit_by_id(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        option_id: str,
        quantity: Decimal | str | int,
        position_effect: str,
        price: Decimal | str | int,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        ref_id: str | None = None,
    ) -> OptionOrder:
        """Buy one option, named by its option id, with a limit order.

        The option-order rules in the client's docstring hold for it: how an option id names the
        option and when its ``state`` is checked, the price tick and what each argument takes;
        ``order_buy_option_limit`` names the option by its contract instead.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest must pass ``time_in_force="gtc"`` (good till cancelled).

        Args:
            option_id: The option's id.
            quantity: The number of contracts.
            position_effect: ``"open"`` or ``"close"``.
            price: The limit price per share of the option.
            account_number: The account to place the order in, or ``None`` for the default account.
            time_in_force: How long the order stays open, ``"gfd"`` by default.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens as
                ``str(uuid.uuid4())`` writes it, sent as given, or ``None``, the default, to send a
                fresh one; an error after which the order may have been placed holds it as
                ``ref_id`` and in its note or message.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type; nothing is sent.
            ValueError: An argument's value is refused, an opening order's option isn't tradable, or
                ``account_number`` isn't one of the listed accounts; no order is sent.
            OptionNotFoundError: No option has that id; no order is sent.
            InactiveOptionError: ``position_effect`` is ``"open"`` and the option's ``state`` isn't
                ``"active"``; no order is sent.
            DefaultAccountError: Without ``account_number``, there is no default account to use; no
                order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``state`` or ``tradability``; no order is sent.
            RequestFailedError: A request failed. The order's POST is never resent after a
                timeout, a lost connection or any answer but a 401, which gets one resend, with the
                same ``ref_id``, once the session is renewed. The resend carries a caller's
                ``ref_id`` unchanged too. A failure of the POST after it was sent, such as a 5xx, a
                read or write timeout or a dropped connection, carries the note "The order may
                have been placed, so read the open orders and the recent order history before
                placing it again; its ref_id is <ref_id>." and its ``ref_id`` holds the ``ref_id``
                sent. A 4xx refusal other than a 408 or 409 carries neither, and a reply that
                can't be read as an order ends its message with the same advice, naming the
                ``ref_id``, and holds it as ``ref_id`` too. The recent order history is
                ``get_all_option_orders``, called with the ``account_number`` the order was placed
                with; an order that filled is no longer open, so the open orders alone won't show
                it. Look the order up by its ``ref_id``, which each ``OptionOrder`` that
                ``get_all_option_orders`` returns holds, before placing it again: don't rely on
                Robinhood deduplicating a resent or reused ``ref_id``.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for; no order is sent. After the POST, a reply that can't be
                read as an order, or holds no order id, raises it too, and the order may have been
                placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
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
                        limit_price=RawPrice("price", price),
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
                ref_id=check_ref_id(ref_id),
            )
        )

    @requires_login
    def order_sell_option_limit_by_id(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        option_id: str,
        quantity: Decimal | str | int,
        position_effect: str,
        price: Decimal | str | int,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        ref_id: str | None = None,
    ) -> OptionOrder:
        """Sell one option, named by its option id, with a limit order.

        The option-order rules in the client's docstring hold for it: how an option id names the
        option and when its ``state`` is checked, the price tick and what each argument takes;
        ``order_sell_option_limit`` names the option by its contract instead.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest must pass ``time_in_force="gtc"`` (good till cancelled).

        Args:
            option_id: The option's id.
            quantity: The number of contracts.
            position_effect: ``"open"`` or ``"close"``.
            price: The limit price per share of the option.
            account_number: The account to place the order in, or ``None`` for the default account.
            time_in_force: How long the order stays open, ``"gfd"`` by default.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens as
                ``str(uuid.uuid4())`` writes it, sent as given, or ``None``, the default, to send a
                fresh one; an error after which the order may have been placed holds it as
                ``ref_id`` and in its note or message.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type; nothing is sent.
            ValueError: An argument's value is refused, an opening order's option isn't tradable, or
                ``account_number`` isn't one of the listed accounts; no order is sent.
            OptionNotFoundError: No option has that id; no order is sent.
            InactiveOptionError: ``position_effect`` is ``"open"`` and the option's ``state`` isn't
                ``"active"``; no order is sent.
            DefaultAccountError: Without ``account_number``, there is no default account to use; no
                order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``state`` or ``tradability``; no order is sent.
            RequestFailedError: A request failed. The order's POST is never resent after a
                timeout, a lost connection or any answer but a 401, which gets one resend, with the
                same ``ref_id``, once the session is renewed. The resend carries a caller's
                ``ref_id`` unchanged too. A failure of the POST after it was sent, such as a 5xx, a
                read or write timeout or a dropped connection, carries the note "The order may
                have been placed, so read the open orders and the recent order history before
                placing it again; its ref_id is <ref_id>." and its ``ref_id`` holds the ``ref_id``
                sent. A 4xx refusal other than a 408 or 409 carries neither, and a reply that
                can't be read as an order ends its message with the same advice, naming the
                ``ref_id``, and holds it as ``ref_id`` too. The recent order history is
                ``get_all_option_orders``, called with the ``account_number`` the order was placed
                with; an order that filled is no longer open, so the open orders alone won't show
                it. Look the order up by its ``ref_id``, which each ``OptionOrder`` that
                ``get_all_option_orders`` returns holds, before placing it again: don't rely on
                Robinhood deduplicating a resent or reused ``ref_id``.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for; no order is sent. After the POST, a reply that can't be
                read as an order, or holds no order id, raises it too, and the order may have been
                placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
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
                        limit_price=RawPrice("price", price),
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
                ref_id=check_ref_id(ref_id),
            )
        )

    @requires_login
    def order_buy_option_stop_limit_by_id(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        option_id: str,
        quantity: Decimal | str | int,
        position_effect: str,
        limit_price: Decimal | str | int,
        stop_price: Decimal | str | int,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        ref_id: str | None = None,
    ) -> OptionOrder:
        """Buy one option, named by its option id, with a stop-limit order.

        The option-order rules in the client's docstring hold for it: how an option id names the
        option and when its ``state`` is checked, the price tick and what each argument takes;
        ``order_buy_option_stop_limit`` names the option by its contract instead.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest, a protective stop-limit included, must pass
        ``time_in_force="gtc"`` (good till cancelled).

        Args:
            option_id: The option's id.
            quantity: The number of contracts.
            position_effect: ``"open"`` or ``"close"``.
            limit_price: The limit price per share of the option, once triggered.
            stop_price: The price that triggers the order.
            account_number: The account to place the order in, or ``None`` for the default account.
            time_in_force: How long the order stays open, ``"gfd"`` by default.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens as
                ``str(uuid.uuid4())`` writes it, sent as given, or ``None``, the default, to send a
                fresh one; an error after which the order may have been placed holds it as
                ``ref_id`` and in its note or message.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type; nothing is sent.
            ValueError: An argument's value is refused, an opening order's option isn't tradable, or
                ``account_number`` isn't one of the listed accounts; no order is sent.
            OptionNotFoundError: No option has that id; no order is sent.
            InactiveOptionError: ``position_effect`` is ``"open"`` and the option's ``state`` isn't
                ``"active"``; no order is sent.
            DefaultAccountError: Without ``account_number``, there is no default account to use; no
                order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``state`` or ``tradability``; no order is sent.
            RequestFailedError: A request failed. The order's POST is never resent after a
                timeout, a lost connection or any answer but a 401, which gets one resend, with the
                same ``ref_id``, once the session is renewed. The resend carries a caller's
                ``ref_id`` unchanged too. A failure of the POST after it was sent, such as a 5xx, a
                read or write timeout or a dropped connection, carries the note "The order may
                have been placed, so read the open orders and the recent order history before
                placing it again; its ref_id is <ref_id>." and its ``ref_id`` holds the ``ref_id``
                sent. A 4xx refusal other than a 408 or 409 carries neither, and a reply that
                can't be read as an order ends its message with the same advice, naming the
                ``ref_id``, and holds it as ``ref_id`` too. The recent order history is
                ``get_all_option_orders``, called with the ``account_number`` the order was placed
                with; an order that filled is no longer open, so the open orders alone won't show
                it. Look the order up by its ``ref_id``, which each ``OptionOrder`` that
                ``get_all_option_orders`` returns holds, before placing it again: don't rely on
                Robinhood deduplicating a resent or reused ``ref_id``.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for; no order is sent. After the POST, a reply that can't be
                read as an order, or holds no order id, raises it too, and the order may have been
                placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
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
                        limit_price=RawPrice("limit_price", limit_price),
                        stop_price=RawPrice("stop_price", stop_price),
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
                ref_id=check_ref_id(ref_id),
            )
        )

    @requires_login
    def order_sell_option_stop_limit_by_id(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        option_id: str,
        quantity: Decimal | str | int,
        position_effect: str,
        limit_price: Decimal | str | int,
        stop_price: Decimal | str | int,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        ref_id: str | None = None,
    ) -> OptionOrder:
        """Sell one option, named by its option id, with a stop-limit order.

        The option-order rules in the client's docstring hold for it: how an option id names the
        option and when its ``state`` is checked, the price tick and what each argument takes;
        ``order_sell_option_stop_limit`` names the option by its contract instead.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest, a protective stop-limit included, must pass
        ``time_in_force="gtc"`` (good till cancelled).

        Args:
            option_id: The option's id.
            quantity: The number of contracts.
            position_effect: ``"open"`` or ``"close"``.
            limit_price: The limit price per share of the option, once triggered.
            stop_price: The price that triggers the order.
            account_number: The account to place the order in, or ``None`` for the default account.
            time_in_force: How long the order stays open, ``"gfd"`` by default.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens as
                ``str(uuid.uuid4())`` writes it, sent as given, or ``None``, the default, to send a
                fresh one; an error after which the order may have been placed holds it as
                ``ref_id`` and in its note or message.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type; nothing is sent.
            ValueError: An argument's value is refused, an opening order's option isn't tradable, or
                ``account_number`` isn't one of the listed accounts; no order is sent.
            OptionNotFoundError: No option has that id; no order is sent.
            InactiveOptionError: ``position_effect`` is ``"open"`` and the option's ``state`` isn't
                ``"active"``; no order is sent.
            DefaultAccountError: Without ``account_number``, there is no default account to use; no
                order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``state`` or ``tradability``; no order is sent.
            RequestFailedError: A request failed. The order's POST is never resent after a
                timeout, a lost connection or any answer but a 401, which gets one resend, with the
                same ``ref_id``, once the session is renewed. The resend carries a caller's
                ``ref_id`` unchanged too. A failure of the POST after it was sent, such as a 5xx, a
                read or write timeout or a dropped connection, carries the note "The order may
                have been placed, so read the open orders and the recent order history before
                placing it again; its ref_id is <ref_id>." and its ``ref_id`` holds the ``ref_id``
                sent. A 4xx refusal other than a 408 or 409 carries neither, and a reply that
                can't be read as an order ends its message with the same advice, naming the
                ``ref_id``, and holds it as ``ref_id`` too. The recent order history is
                ``get_all_option_orders``, called with the ``account_number`` the order was placed
                with; an order that filled is no longer open, so the open orders alone won't show
                it. Look the order up by its ``ref_id``, which each ``OptionOrder`` that
                ``get_all_option_orders`` returns holds, before placing it again: don't rely on
                Robinhood deduplicating a resent or reused ``ref_id``.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for; no order is sent. After the POST, a reply that can't be
                read as an order, or holds no order id, raises it too, and the order may have been
                placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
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
                        limit_price=RawPrice("limit_price", limit_price),
                        stop_price=RawPrice("stop_price", stop_price),
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
                ref_id=check_ref_id(ref_id),
            )
        )

    @requires_login
    def order_buy_option_market_by_id(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        option_id: str,
        quantity: Decimal | str | int,
        position_effect: str,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        ref_id: str | None = None,
    ) -> OptionOrder:
        """Buy one option, named by its option id, at the market price, with a market order.

        The option-order rules in the client's docstring hold for it: how an option id names the
        option and when its ``state`` is checked, the market order and what each argument takes;
        ``order_buy_option_market`` names the option by its contract instead.

        With the default ``"gfd"`` (good for the day), a market order that hasn't filled expires
        at the close; this method refuses ``"gtc"`` (good till cancelled), so no market order
        stays open past the day.

        Args:
            option_id: The option's id.
            quantity: The number of contracts.
            position_effect: ``"open"`` or ``"close"``.
            account_number: The account to place the order in, or ``None`` for the default account.
            time_in_force: How long the order stays open, ``"gfd"`` by default.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens as
                ``str(uuid.uuid4())`` writes it, sent as given, or ``None``, the default, to send a
                fresh one; an error after which the order may have been placed holds it as
                ``ref_id`` and in its note or message.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type; nothing is sent.
            ValueError: An opening order's option isn't tradable or ``account_number`` isn't one of
                the listed accounts, refused after the reads, or another argument's value is
                refused before any request, such as ``"gtc"``; no order is sent.
            OptionNotFoundError: No option has that id; no order is sent.
            InactiveOptionError: ``position_effect`` is ``"open"`` and the option's ``state`` isn't
                ``"active"``; no order is sent.
            DefaultAccountError: Without ``account_number``, there is no default account to use; no
                order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``state`` or ``tradability``; no order is sent.
            RequestFailedError: A request failed. The order's POST is never resent after a
                timeout, a lost connection or any answer but a 401, which gets one resend, with the
                same ``ref_id``, once the session is renewed. The resend carries a caller's
                ``ref_id`` unchanged too. A failure of the POST after it was sent, such as a 5xx, a
                read or write timeout or a dropped connection, carries the note "The order may
                have been placed, so read the open orders and the recent order history before
                placing it again; its ref_id is <ref_id>." and its ``ref_id`` holds the ``ref_id``
                sent. A 4xx refusal other than a 408 or 409 carries neither, and a reply that
                can't be read as an order ends its message with the same advice, naming the
                ``ref_id``, and holds it as ``ref_id`` too. The recent order history is
                ``get_all_option_orders``, called with the ``account_number`` the order was placed
                with; an order that filled is no longer open, so the open orders alone won't show
                it. Look the order up by its ``ref_id``, which each ``OptionOrder`` that
                ``get_all_option_orders`` returns holds, before placing it again: don't rely on
                Robinhood deduplicating a resent or reused ``ref_id``.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for; no order is sent. After the POST, a reply that can't be
                read as an order, or holds no order id, raises it too, and the order may have been
                placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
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
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
                ref_id=check_ref_id(ref_id),
            )
        )

    @requires_login
    def order_sell_option_market_by_id(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        option_id: str,
        quantity: Decimal | str | int,
        position_effect: str,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        ref_id: str | None = None,
    ) -> OptionOrder:
        """Sell one option, named by its option id, at the market price, with a market order.

        The option-order rules in the client's docstring hold for it: how an option id names the
        option and when its ``state`` is checked, the market order and what each argument takes;
        ``order_sell_option_market`` names the option by its contract instead.

        With the default ``"gfd"`` (good for the day), a market order that hasn't filled expires
        at the close; this method refuses ``"gtc"`` (good till cancelled), so no market order
        stays open past the day.

        Args:
            option_id: The option's id.
            quantity: The number of contracts.
            position_effect: ``"open"`` or ``"close"``.
            account_number: The account to place the order in, or ``None`` for the default account.
            time_in_force: How long the order stays open, ``"gfd"`` by default.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens as
                ``str(uuid.uuid4())`` writes it, sent as given, or ``None``, the default, to send a
                fresh one; an error after which the order may have been placed holds it as
                ``ref_id`` and in its note or message.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type; nothing is sent.
            ValueError: An opening order's option isn't tradable or ``account_number`` isn't one of
                the listed accounts, refused after the reads, or another argument's value is
                refused before any request, such as ``"gtc"``; no order is sent.
            OptionNotFoundError: No option has that id; no order is sent.
            InactiveOptionError: ``position_effect`` is ``"open"`` and the option's ``state`` isn't
                ``"active"``; no order is sent.
            DefaultAccountError: Without ``account_number``, there is no default account to use; no
                order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``state`` or ``tradability``; no order is sent.
            RequestFailedError: A request failed. The order's POST is never resent after a
                timeout, a lost connection or any answer but a 401, which gets one resend, with the
                same ``ref_id``, once the session is renewed. The resend carries a caller's
                ``ref_id`` unchanged too. A failure of the POST after it was sent, such as a 5xx, a
                read or write timeout or a dropped connection, carries the note "The order may
                have been placed, so read the open orders and the recent order history before
                placing it again; its ref_id is <ref_id>." and its ``ref_id`` holds the ``ref_id``
                sent. A 4xx refusal other than a 408 or 409 carries neither, and a reply that
                can't be read as an order ends its message with the same advice, naming the
                ``ref_id``, and holds it as ``ref_id`` too. The recent order history is
                ``get_all_option_orders``, called with the ``account_number`` the order was placed
                with; an order that filled is no longer open, so the open orders alone won't show
                it. Look the order up by its ``ref_id``, which each ``OptionOrder`` that
                ``get_all_option_orders`` returns holds, before placing it again: don't rely on
                Robinhood deduplicating a resent or reused ``ref_id``.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for; no order is sent. After the POST, a reply that can't be
                read as an order, or holds no order id, raises it too, and the order may have been
                placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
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
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
                ref_id=check_ref_id(ref_id),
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
        price: Decimal | str | int,
        *,
        expiration_date: str | datetime.date,
        strike: Decimal | str | int,
        option_type: str,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        ref_id: str | None = None,
    ) -> OptionOrder:
        """Buy one option, named by its contract, with a limit order.

        The option-order rules in the client's docstring hold for it: how a contract names the
        option, the index rule, the price tick and what each argument takes;
        ``order_buy_option_limit_by_id`` names the option by its id, as an index contract two chains
        list needs.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest must pass ``time_in_force="gtc"`` (good till cancelled).

        Args:
            symbol: The underlying's symbol.
            quantity: The number of contracts.
            position_effect: ``"open"`` or ``"close"``.
            price: The limit price per share of the option.
            expiration_date: The option's expiration date.
            strike: The option's strike price.
            option_type: ``"call"`` or ``"put"``.
            account_number: The account to place the order in, or ``None`` for the default account.
            time_in_force: How long the order stays open, ``"gfd"`` by default.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens as
                ``str(uuid.uuid4())`` writes it, sent as given, or ``None``, the default, to send a
                fresh one; an error after which the order may have been placed holds it as
                ``ref_id`` and in its note or message.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type; nothing is sent.
            ValueError: An argument's value is refused, an opening order's option isn't tradable, or
                ``account_number`` isn't one of the listed accounts; no order is sent.
            OptionNotFoundError: No option matches the contract, or the one that does isn't active,
                whether the order opens or closes; no order is sent.
            AmbiguousOptionError: Several options match the contract; no order is sent.
            NoTradableChainError: The symbol has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            DefaultAccountError: Without ``account_number``, there is no default account to use; no
                order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``tradability``; no order is sent.
            RequestFailedError: A request failed. The order's POST is never resent after a
                timeout, a lost connection or any answer but a 401, which gets one resend, with the
                same ``ref_id``, once the session is renewed. The resend carries a caller's
                ``ref_id`` unchanged too. A failure of the POST after it was sent, such as a 5xx, a
                read or write timeout or a dropped connection, carries the note "The order may
                have been placed, so read the open orders and the recent order history before
                placing it again; its ref_id is <ref_id>." and its ``ref_id`` holds the ``ref_id``
                sent. A 4xx refusal other than a 408 or 409 carries neither, and a reply that
                can't be read as an order ends its message with the same advice, naming the
                ``ref_id``, and holds it as ``ref_id`` too. The recent order history is
                ``get_all_option_orders``, called with the ``account_number`` the order was placed
                with; an order that filled is no longer open, so the open orders alone won't show
                it. Look the order up by its ``ref_id``, which each ``OptionOrder`` that
                ``get_all_option_orders`` returns holds, before placing it again: don't rely on
                Robinhood deduplicating a resent or reused ``ref_id``.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for; no order is sent. After the POST, a reply that can't be
                read as an order, or holds no order id, raises it too, and the order may have been
                placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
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
                        limit_price=RawPrice("price", price),
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
                ref_id=check_ref_id(ref_id),
            )
        )

    @requires_login
    async def order_sell_option_limit(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        position_effect: str,
        price: Decimal | str | int,
        *,
        expiration_date: str | datetime.date,
        strike: Decimal | str | int,
        option_type: str,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        ref_id: str | None = None,
    ) -> OptionOrder:
        """Sell one option, named by its contract, with a limit order.

        The option-order rules in the client's docstring hold for it: how a contract names the
        option, the index rule, the price tick and what each argument takes;
        ``order_sell_option_limit_by_id`` names the option by its id, as an index contract two
        chains list needs.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest must pass ``time_in_force="gtc"`` (good till cancelled).

        Args:
            symbol: The underlying's symbol.
            quantity: The number of contracts.
            position_effect: ``"open"`` or ``"close"``.
            price: The limit price per share of the option.
            expiration_date: The option's expiration date.
            strike: The option's strike price.
            option_type: ``"call"`` or ``"put"``.
            account_number: The account to place the order in, or ``None`` for the default account.
            time_in_force: How long the order stays open, ``"gfd"`` by default.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens as
                ``str(uuid.uuid4())`` writes it, sent as given, or ``None``, the default, to send a
                fresh one; an error after which the order may have been placed holds it as
                ``ref_id`` and in its note or message.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type; nothing is sent.
            ValueError: An argument's value is refused, an opening order's option isn't tradable, or
                ``account_number`` isn't one of the listed accounts; no order is sent.
            OptionNotFoundError: No option matches the contract, or the one that does isn't active,
                whether the order opens or closes; no order is sent.
            AmbiguousOptionError: Several options match the contract; no order is sent.
            NoTradableChainError: The symbol has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            DefaultAccountError: Without ``account_number``, there is no default account to use; no
                order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``tradability``; no order is sent.
            RequestFailedError: A request failed. The order's POST is never resent after a
                timeout, a lost connection or any answer but a 401, which gets one resend, with the
                same ``ref_id``, once the session is renewed. The resend carries a caller's
                ``ref_id`` unchanged too. A failure of the POST after it was sent, such as a 5xx, a
                read or write timeout or a dropped connection, carries the note "The order may
                have been placed, so read the open orders and the recent order history before
                placing it again; its ref_id is <ref_id>." and its ``ref_id`` holds the ``ref_id``
                sent. A 4xx refusal other than a 408 or 409 carries neither, and a reply that
                can't be read as an order ends its message with the same advice, naming the
                ``ref_id``, and holds it as ``ref_id`` too. The recent order history is
                ``get_all_option_orders``, called with the ``account_number`` the order was placed
                with; an order that filled is no longer open, so the open orders alone won't show
                it. Look the order up by its ``ref_id``, which each ``OptionOrder`` that
                ``get_all_option_orders`` returns holds, before placing it again: don't rely on
                Robinhood deduplicating a resent or reused ``ref_id``.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for; no order is sent. After the POST, a reply that can't be
                read as an order, or holds no order id, raises it too, and the order may have been
                placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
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
                        limit_price=RawPrice("price", price),
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
                ref_id=check_ref_id(ref_id),
            )
        )

    @requires_login
    async def order_buy_option_stop_limit(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        position_effect: str,
        limit_price: Decimal | str | int,
        stop_price: Decimal | str | int,
        *,
        expiration_date: str | datetime.date,
        strike: Decimal | str | int,
        option_type: str,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        ref_id: str | None = None,
    ) -> OptionOrder:
        """Buy one option, named by its contract, with a stop-limit order.

        The option-order rules in the client's docstring hold for it: how a contract names the
        option, the index rule, the price tick and what each argument takes;
        ``order_buy_option_stop_limit_by_id`` names the option by its id, as an index contract two
        chains list needs.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest, a protective stop-limit included, must pass
        ``time_in_force="gtc"`` (good till cancelled).

        Args:
            symbol: The underlying's symbol.
            quantity: The number of contracts.
            position_effect: ``"open"`` or ``"close"``.
            limit_price: The limit price per share of the option, once triggered.
            stop_price: The price that triggers the order.
            expiration_date: The option's expiration date.
            strike: The option's strike price.
            option_type: ``"call"`` or ``"put"``.
            account_number: The account to place the order in, or ``None`` for the default account.
            time_in_force: How long the order stays open, ``"gfd"`` by default.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens as
                ``str(uuid.uuid4())`` writes it, sent as given, or ``None``, the default, to send a
                fresh one; an error after which the order may have been placed holds it as
                ``ref_id`` and in its note or message.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type; nothing is sent.
            ValueError: An argument's value is refused, an opening order's option isn't tradable, or
                ``account_number`` isn't one of the listed accounts; no order is sent.
            OptionNotFoundError: No option matches the contract, or the one that does isn't active,
                whether the order opens or closes; no order is sent.
            AmbiguousOptionError: Several options match the contract; no order is sent.
            NoTradableChainError: The symbol has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            DefaultAccountError: Without ``account_number``, there is no default account to use; no
                order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``tradability``; no order is sent.
            RequestFailedError: A request failed. The order's POST is never resent after a
                timeout, a lost connection or any answer but a 401, which gets one resend, with the
                same ``ref_id``, once the session is renewed. The resend carries a caller's
                ``ref_id`` unchanged too. A failure of the POST after it was sent, such as a 5xx, a
                read or write timeout or a dropped connection, carries the note "The order may
                have been placed, so read the open orders and the recent order history before
                placing it again; its ref_id is <ref_id>." and its ``ref_id`` holds the ``ref_id``
                sent. A 4xx refusal other than a 408 or 409 carries neither, and a reply that
                can't be read as an order ends its message with the same advice, naming the
                ``ref_id``, and holds it as ``ref_id`` too. The recent order history is
                ``get_all_option_orders``, called with the ``account_number`` the order was placed
                with; an order that filled is no longer open, so the open orders alone won't show
                it. Look the order up by its ``ref_id``, which each ``OptionOrder`` that
                ``get_all_option_orders`` returns holds, before placing it again: don't rely on
                Robinhood deduplicating a resent or reused ``ref_id``.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for; no order is sent. After the POST, a reply that can't be
                read as an order, or holds no order id, raises it too, and the order may have been
                placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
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
                        limit_price=RawPrice("limit_price", limit_price),
                        stop_price=RawPrice("stop_price", stop_price),
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
                ref_id=check_ref_id(ref_id),
            )
        )

    @requires_login
    async def order_sell_option_stop_limit(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        position_effect: str,
        limit_price: Decimal | str | int,
        stop_price: Decimal | str | int,
        *,
        expiration_date: str | datetime.date,
        strike: Decimal | str | int,
        option_type: str,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        ref_id: str | None = None,
    ) -> OptionOrder:
        """Sell one option, named by its contract, with a stop-limit order.

        The option-order rules in the client's docstring hold for it: how a contract names the
        option, the index rule, the price tick and what each argument takes;
        ``order_sell_option_stop_limit_by_id`` names the option by its id, as an index contract two
        chains list needs.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest, a protective stop-limit included, must pass
        ``time_in_force="gtc"`` (good till cancelled).

        Args:
            symbol: The underlying's symbol.
            quantity: The number of contracts.
            position_effect: ``"open"`` or ``"close"``.
            limit_price: The limit price per share of the option, once triggered.
            stop_price: The price that triggers the order.
            expiration_date: The option's expiration date.
            strike: The option's strike price.
            option_type: ``"call"`` or ``"put"``.
            account_number: The account to place the order in, or ``None`` for the default account.
            time_in_force: How long the order stays open, ``"gfd"`` by default.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens as
                ``str(uuid.uuid4())`` writes it, sent as given, or ``None``, the default, to send a
                fresh one; an error after which the order may have been placed holds it as
                ``ref_id`` and in its note or message.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type; nothing is sent.
            ValueError: An argument's value is refused, an opening order's option isn't tradable, or
                ``account_number`` isn't one of the listed accounts; no order is sent.
            OptionNotFoundError: No option matches the contract, or the one that does isn't active,
                whether the order opens or closes; no order is sent.
            AmbiguousOptionError: Several options match the contract; no order is sent.
            NoTradableChainError: The symbol has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            DefaultAccountError: Without ``account_number``, there is no default account to use; no
                order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``tradability``; no order is sent.
            RequestFailedError: A request failed. The order's POST is never resent after a
                timeout, a lost connection or any answer but a 401, which gets one resend, with the
                same ``ref_id``, once the session is renewed. The resend carries a caller's
                ``ref_id`` unchanged too. A failure of the POST after it was sent, such as a 5xx, a
                read or write timeout or a dropped connection, carries the note "The order may
                have been placed, so read the open orders and the recent order history before
                placing it again; its ref_id is <ref_id>." and its ``ref_id`` holds the ``ref_id``
                sent. A 4xx refusal other than a 408 or 409 carries neither, and a reply that
                can't be read as an order ends its message with the same advice, naming the
                ``ref_id``, and holds it as ``ref_id`` too. The recent order history is
                ``get_all_option_orders``, called with the ``account_number`` the order was placed
                with; an order that filled is no longer open, so the open orders alone won't show
                it. Look the order up by its ``ref_id``, which each ``OptionOrder`` that
                ``get_all_option_orders`` returns holds, before placing it again: don't rely on
                Robinhood deduplicating a resent or reused ``ref_id``.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for; no order is sent. After the POST, a reply that can't be
                read as an order, or holds no order id, raises it too, and the order may have been
                placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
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
                        limit_price=RawPrice("limit_price", limit_price),
                        stop_price=RawPrice("stop_price", stop_price),
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
                ref_id=check_ref_id(ref_id),
            )
        )

    @requires_login
    async def order_buy_option_market(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        position_effect: str,
        *,
        expiration_date: str | datetime.date,
        strike: Decimal | str | int,
        option_type: str,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        ref_id: str | None = None,
    ) -> OptionOrder:
        """Buy one option, named by its contract, at the market price, with a market order.

        The option-order rules in the client's docstring hold for it: how a contract names the
        option, the index rule, the market order and what each argument takes;
        ``order_buy_option_market_by_id`` names the option by its id, as an index contract two
        chains list needs.

        With the default ``"gfd"`` (good for the day), a market order that hasn't filled expires
        at the close; this method refuses ``"gtc"`` (good till cancelled), so no market order
        stays open past the day.

        Args:
            symbol: The underlying's symbol.
            quantity: The number of contracts.
            position_effect: ``"open"`` or ``"close"``.
            expiration_date: The option's expiration date.
            strike: The option's strike price.
            option_type: ``"call"`` or ``"put"``.
            account_number: The account to place the order in, or ``None`` for the default account.
            time_in_force: How long the order stays open, ``"gfd"`` by default.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens as
                ``str(uuid.uuid4())`` writes it, sent as given, or ``None``, the default, to send a
                fresh one; an error after which the order may have been placed holds it as
                ``ref_id`` and in its note or message.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type; nothing is sent.
            ValueError: An opening order's option isn't tradable or ``account_number`` isn't one of
                the listed accounts, refused after the reads, or another argument's value is
                refused before any request, such as ``"gtc"``; no order is sent.
            OptionNotFoundError: No option matches the contract, or the one that does isn't active,
                whether the order opens or closes; no order is sent.
            AmbiguousOptionError: Several options match the contract; no order is sent.
            NoTradableChainError: The symbol has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            DefaultAccountError: Without ``account_number``, there is no default account to use; no
                order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``tradability``; no order is sent.
            RequestFailedError: A request failed. The order's POST is never resent after a
                timeout, a lost connection or any answer but a 401, which gets one resend, with the
                same ``ref_id``, once the session is renewed. The resend carries a caller's
                ``ref_id`` unchanged too. A failure of the POST after it was sent, such as a 5xx, a
                read or write timeout or a dropped connection, carries the note "The order may
                have been placed, so read the open orders and the recent order history before
                placing it again; its ref_id is <ref_id>." and its ``ref_id`` holds the ``ref_id``
                sent. A 4xx refusal other than a 408 or 409 carries neither, and a reply that
                can't be read as an order ends its message with the same advice, naming the
                ``ref_id``, and holds it as ``ref_id`` too. The recent order history is
                ``get_all_option_orders``, called with the ``account_number`` the order was placed
                with; an order that filled is no longer open, so the open orders alone won't show
                it. Look the order up by its ``ref_id``, which each ``OptionOrder`` that
                ``get_all_option_orders`` returns holds, before placing it again: don't rely on
                Robinhood deduplicating a resent or reused ``ref_id``.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for; no order is sent. After the POST, a reply that can't be
                read as an order, or holds no order id, raises it too, and the order may have been
                placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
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
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
                ref_id=check_ref_id(ref_id),
            )
        )

    @requires_login
    async def order_sell_option_market(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        position_effect: str,
        *,
        expiration_date: str | datetime.date,
        strike: Decimal | str | int,
        option_type: str,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        ref_id: str | None = None,
    ) -> OptionOrder:
        """Sell one option, named by its contract, at the market price, with a market order.

        The option-order rules in the client's docstring hold for it: how a contract names the
        option, the index rule, the market order and what each argument takes;
        ``order_sell_option_market_by_id`` names the option by its id, as an index contract two
        chains list needs.

        With the default ``"gfd"`` (good for the day), a market order that hasn't filled expires
        at the close; this method refuses ``"gtc"`` (good till cancelled), so no market order
        stays open past the day.

        Args:
            symbol: The underlying's symbol.
            quantity: The number of contracts.
            position_effect: ``"open"`` or ``"close"``.
            expiration_date: The option's expiration date.
            strike: The option's strike price.
            option_type: ``"call"`` or ``"put"``.
            account_number: The account to place the order in, or ``None`` for the default account.
            time_in_force: How long the order stays open, ``"gfd"`` by default.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens as
                ``str(uuid.uuid4())`` writes it, sent as given, or ``None``, the default, to send a
                fresh one; an error after which the order may have been placed holds it as
                ``ref_id`` and in its note or message.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type; nothing is sent.
            ValueError: An opening order's option isn't tradable or ``account_number`` isn't one of
                the listed accounts, refused after the reads, or another argument's value is
                refused before any request, such as ``"gtc"``; no order is sent.
            OptionNotFoundError: No option matches the contract, or the one that does isn't active,
                whether the order opens or closes; no order is sent.
            AmbiguousOptionError: Several options match the contract; no order is sent.
            NoTradableChainError: The symbol has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            DefaultAccountError: Without ``account_number``, there is no default account to use; no
                order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``tradability``; no order is sent.
            RequestFailedError: A request failed. The order's POST is never resent after a
                timeout, a lost connection or any answer but a 401, which gets one resend, with the
                same ``ref_id``, once the session is renewed. The resend carries a caller's
                ``ref_id`` unchanged too. A failure of the POST after it was sent, such as a 5xx, a
                read or write timeout or a dropped connection, carries the note "The order may
                have been placed, so read the open orders and the recent order history before
                placing it again; its ref_id is <ref_id>." and its ``ref_id`` holds the ``ref_id``
                sent. A 4xx refusal other than a 408 or 409 carries neither, and a reply that
                can't be read as an order ends its message with the same advice, naming the
                ``ref_id``, and holds it as ``ref_id`` too. The recent order history is
                ``get_all_option_orders``, called with the ``account_number`` the order was placed
                with; an order that filled is no longer open, so the open orders alone won't show
                it. Look the order up by its ``ref_id``, which each ``OptionOrder`` that
                ``get_all_option_orders`` returns holds, before placing it again: don't rely on
                Robinhood deduplicating a resent or reused ``ref_id``.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for; no order is sent. After the POST, a reply that can't be
                read as an order, or holds no order id, raises it too, and the order may have been
                placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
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
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
                ref_id=check_ref_id(ref_id),
            )
        )

    @requires_login
    async def order_buy_option_limit_by_id(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        option_id: str,
        quantity: Decimal | str | int,
        position_effect: str,
        price: Decimal | str | int,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        ref_id: str | None = None,
    ) -> OptionOrder:
        """Buy one option, named by its option id, with a limit order.

        The option-order rules in the client's docstring hold for it: how an option id names the
        option and when its ``state`` is checked, the price tick and what each argument takes;
        ``order_buy_option_limit`` names the option by its contract instead.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest must pass ``time_in_force="gtc"`` (good till cancelled).

        Args:
            option_id: The option's id.
            quantity: The number of contracts.
            position_effect: ``"open"`` or ``"close"``.
            price: The limit price per share of the option.
            account_number: The account to place the order in, or ``None`` for the default account.
            time_in_force: How long the order stays open, ``"gfd"`` by default.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens as
                ``str(uuid.uuid4())`` writes it, sent as given, or ``None``, the default, to send a
                fresh one; an error after which the order may have been placed holds it as
                ``ref_id`` and in its note or message.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type; nothing is sent.
            ValueError: An argument's value is refused, an opening order's option isn't tradable, or
                ``account_number`` isn't one of the listed accounts; no order is sent.
            OptionNotFoundError: No option has that id; no order is sent.
            InactiveOptionError: ``position_effect`` is ``"open"`` and the option's ``state`` isn't
                ``"active"``; no order is sent.
            DefaultAccountError: Without ``account_number``, there is no default account to use; no
                order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``state`` or ``tradability``; no order is sent.
            RequestFailedError: A request failed. The order's POST is never resent after a
                timeout, a lost connection or any answer but a 401, which gets one resend, with the
                same ``ref_id``, once the session is renewed. The resend carries a caller's
                ``ref_id`` unchanged too. A failure of the POST after it was sent, such as a 5xx, a
                read or write timeout or a dropped connection, carries the note "The order may
                have been placed, so read the open orders and the recent order history before
                placing it again; its ref_id is <ref_id>." and its ``ref_id`` holds the ``ref_id``
                sent. A 4xx refusal other than a 408 or 409 carries neither, and a reply that
                can't be read as an order ends its message with the same advice, naming the
                ``ref_id``, and holds it as ``ref_id`` too. The recent order history is
                ``get_all_option_orders``, called with the ``account_number`` the order was placed
                with; an order that filled is no longer open, so the open orders alone won't show
                it. Look the order up by its ``ref_id``, which each ``OptionOrder`` that
                ``get_all_option_orders`` returns holds, before placing it again: don't rely on
                Robinhood deduplicating a resent or reused ``ref_id``.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for; no order is sent. After the POST, a reply that can't be
                read as an order, or holds no order id, raises it too, and the order may have been
                placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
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
                        limit_price=RawPrice("price", price),
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
                ref_id=check_ref_id(ref_id),
            )
        )

    @requires_login
    async def order_sell_option_limit_by_id(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        option_id: str,
        quantity: Decimal | str | int,
        position_effect: str,
        price: Decimal | str | int,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        ref_id: str | None = None,
    ) -> OptionOrder:
        """Sell one option, named by its option id, with a limit order.

        The option-order rules in the client's docstring hold for it: how an option id names the
        option and when its ``state`` is checked, the price tick and what each argument takes;
        ``order_sell_option_limit`` names the option by its contract instead.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest must pass ``time_in_force="gtc"`` (good till cancelled).

        Args:
            option_id: The option's id.
            quantity: The number of contracts.
            position_effect: ``"open"`` or ``"close"``.
            price: The limit price per share of the option.
            account_number: The account to place the order in, or ``None`` for the default account.
            time_in_force: How long the order stays open, ``"gfd"`` by default.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens as
                ``str(uuid.uuid4())`` writes it, sent as given, or ``None``, the default, to send a
                fresh one; an error after which the order may have been placed holds it as
                ``ref_id`` and in its note or message.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type; nothing is sent.
            ValueError: An argument's value is refused, an opening order's option isn't tradable, or
                ``account_number`` isn't one of the listed accounts; no order is sent.
            OptionNotFoundError: No option has that id; no order is sent.
            InactiveOptionError: ``position_effect`` is ``"open"`` and the option's ``state`` isn't
                ``"active"``; no order is sent.
            DefaultAccountError: Without ``account_number``, there is no default account to use; no
                order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``state`` or ``tradability``; no order is sent.
            RequestFailedError: A request failed. The order's POST is never resent after a
                timeout, a lost connection or any answer but a 401, which gets one resend, with the
                same ``ref_id``, once the session is renewed. The resend carries a caller's
                ``ref_id`` unchanged too. A failure of the POST after it was sent, such as a 5xx, a
                read or write timeout or a dropped connection, carries the note "The order may
                have been placed, so read the open orders and the recent order history before
                placing it again; its ref_id is <ref_id>." and its ``ref_id`` holds the ``ref_id``
                sent. A 4xx refusal other than a 408 or 409 carries neither, and a reply that
                can't be read as an order ends its message with the same advice, naming the
                ``ref_id``, and holds it as ``ref_id`` too. The recent order history is
                ``get_all_option_orders``, called with the ``account_number`` the order was placed
                with; an order that filled is no longer open, so the open orders alone won't show
                it. Look the order up by its ``ref_id``, which each ``OptionOrder`` that
                ``get_all_option_orders`` returns holds, before placing it again: don't rely on
                Robinhood deduplicating a resent or reused ``ref_id``.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for; no order is sent. After the POST, a reply that can't be
                read as an order, or holds no order id, raises it too, and the order may have been
                placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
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
                        limit_price=RawPrice("price", price),
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
                ref_id=check_ref_id(ref_id),
            )
        )

    @requires_login
    async def order_buy_option_stop_limit_by_id(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        option_id: str,
        quantity: Decimal | str | int,
        position_effect: str,
        limit_price: Decimal | str | int,
        stop_price: Decimal | str | int,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        ref_id: str | None = None,
    ) -> OptionOrder:
        """Buy one option, named by its option id, with a stop-limit order.

        The option-order rules in the client's docstring hold for it: how an option id names the
        option and when its ``state`` is checked, the price tick and what each argument takes;
        ``order_buy_option_stop_limit`` names the option by its contract instead.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest, a protective stop-limit included, must pass
        ``time_in_force="gtc"`` (good till cancelled).

        Args:
            option_id: The option's id.
            quantity: The number of contracts.
            position_effect: ``"open"`` or ``"close"``.
            limit_price: The limit price per share of the option, once triggered.
            stop_price: The price that triggers the order.
            account_number: The account to place the order in, or ``None`` for the default account.
            time_in_force: How long the order stays open, ``"gfd"`` by default.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens as
                ``str(uuid.uuid4())`` writes it, sent as given, or ``None``, the default, to send a
                fresh one; an error after which the order may have been placed holds it as
                ``ref_id`` and in its note or message.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type; nothing is sent.
            ValueError: An argument's value is refused, an opening order's option isn't tradable, or
                ``account_number`` isn't one of the listed accounts; no order is sent.
            OptionNotFoundError: No option has that id; no order is sent.
            InactiveOptionError: ``position_effect`` is ``"open"`` and the option's ``state`` isn't
                ``"active"``; no order is sent.
            DefaultAccountError: Without ``account_number``, there is no default account to use; no
                order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``state`` or ``tradability``; no order is sent.
            RequestFailedError: A request failed. The order's POST is never resent after a
                timeout, a lost connection or any answer but a 401, which gets one resend, with the
                same ``ref_id``, once the session is renewed. The resend carries a caller's
                ``ref_id`` unchanged too. A failure of the POST after it was sent, such as a 5xx, a
                read or write timeout or a dropped connection, carries the note "The order may
                have been placed, so read the open orders and the recent order history before
                placing it again; its ref_id is <ref_id>." and its ``ref_id`` holds the ``ref_id``
                sent. A 4xx refusal other than a 408 or 409 carries neither, and a reply that
                can't be read as an order ends its message with the same advice, naming the
                ``ref_id``, and holds it as ``ref_id`` too. The recent order history is
                ``get_all_option_orders``, called with the ``account_number`` the order was placed
                with; an order that filled is no longer open, so the open orders alone won't show
                it. Look the order up by its ``ref_id``, which each ``OptionOrder`` that
                ``get_all_option_orders`` returns holds, before placing it again: don't rely on
                Robinhood deduplicating a resent or reused ``ref_id``.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for; no order is sent. After the POST, a reply that can't be
                read as an order, or holds no order id, raises it too, and the order may have been
                placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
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
                        limit_price=RawPrice("limit_price", limit_price),
                        stop_price=RawPrice("stop_price", stop_price),
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
                ref_id=check_ref_id(ref_id),
            )
        )

    @requires_login
    async def order_sell_option_stop_limit_by_id(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        option_id: str,
        quantity: Decimal | str | int,
        position_effect: str,
        limit_price: Decimal | str | int,
        stop_price: Decimal | str | int,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        ref_id: str | None = None,
    ) -> OptionOrder:
        """Sell one option, named by its option id, with a stop-limit order.

        The option-order rules in the client's docstring hold for it: how an option id names the
        option and when its ``state`` is checked, the price tick and what each argument takes;
        ``order_sell_option_stop_limit`` names the option by its contract instead.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest, a protective stop-limit included, must pass
        ``time_in_force="gtc"`` (good till cancelled).

        Args:
            option_id: The option's id.
            quantity: The number of contracts.
            position_effect: ``"open"`` or ``"close"``.
            limit_price: The limit price per share of the option, once triggered.
            stop_price: The price that triggers the order.
            account_number: The account to place the order in, or ``None`` for the default account.
            time_in_force: How long the order stays open, ``"gfd"`` by default.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens as
                ``str(uuid.uuid4())`` writes it, sent as given, or ``None``, the default, to send a
                fresh one; an error after which the order may have been placed holds it as
                ``ref_id`` and in its note or message.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type; nothing is sent.
            ValueError: An argument's value is refused, an opening order's option isn't tradable, or
                ``account_number`` isn't one of the listed accounts; no order is sent.
            OptionNotFoundError: No option has that id; no order is sent.
            InactiveOptionError: ``position_effect`` is ``"open"`` and the option's ``state`` isn't
                ``"active"``; no order is sent.
            DefaultAccountError: Without ``account_number``, there is no default account to use; no
                order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``state`` or ``tradability``; no order is sent.
            RequestFailedError: A request failed. The order's POST is never resent after a
                timeout, a lost connection or any answer but a 401, which gets one resend, with the
                same ``ref_id``, once the session is renewed. The resend carries a caller's
                ``ref_id`` unchanged too. A failure of the POST after it was sent, such as a 5xx, a
                read or write timeout or a dropped connection, carries the note "The order may
                have been placed, so read the open orders and the recent order history before
                placing it again; its ref_id is <ref_id>." and its ``ref_id`` holds the ``ref_id``
                sent. A 4xx refusal other than a 408 or 409 carries neither, and a reply that
                can't be read as an order ends its message with the same advice, naming the
                ``ref_id``, and holds it as ``ref_id`` too. The recent order history is
                ``get_all_option_orders``, called with the ``account_number`` the order was placed
                with; an order that filled is no longer open, so the open orders alone won't show
                it. Look the order up by its ``ref_id``, which each ``OptionOrder`` that
                ``get_all_option_orders`` returns holds, before placing it again: don't rely on
                Robinhood deduplicating a resent or reused ``ref_id``.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for; no order is sent. After the POST, a reply that can't be
                read as an order, or holds no order id, raises it too, and the order may have been
                placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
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
                        limit_price=RawPrice("limit_price", limit_price),
                        stop_price=RawPrice("stop_price", stop_price),
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
                ref_id=check_ref_id(ref_id),
            )
        )

    @requires_login
    async def order_buy_option_market_by_id(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        option_id: str,
        quantity: Decimal | str | int,
        position_effect: str,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        ref_id: str | None = None,
    ) -> OptionOrder:
        """Buy one option, named by its option id, at the market price, with a market order.

        The option-order rules in the client's docstring hold for it: how an option id names the
        option and when its ``state`` is checked, the market order and what each argument takes;
        ``order_buy_option_market`` names the option by its contract instead.

        With the default ``"gfd"`` (good for the day), a market order that hasn't filled expires
        at the close; this method refuses ``"gtc"`` (good till cancelled), so no market order
        stays open past the day.

        Args:
            option_id: The option's id.
            quantity: The number of contracts.
            position_effect: ``"open"`` or ``"close"``.
            account_number: The account to place the order in, or ``None`` for the default account.
            time_in_force: How long the order stays open, ``"gfd"`` by default.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens as
                ``str(uuid.uuid4())`` writes it, sent as given, or ``None``, the default, to send a
                fresh one; an error after which the order may have been placed holds it as
                ``ref_id`` and in its note or message.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type; nothing is sent.
            ValueError: An opening order's option isn't tradable or ``account_number`` isn't one of
                the listed accounts, refused after the reads, or another argument's value is
                refused before any request, such as ``"gtc"``; no order is sent.
            OptionNotFoundError: No option has that id; no order is sent.
            InactiveOptionError: ``position_effect`` is ``"open"`` and the option's ``state`` isn't
                ``"active"``; no order is sent.
            DefaultAccountError: Without ``account_number``, there is no default account to use; no
                order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``state`` or ``tradability``; no order is sent.
            RequestFailedError: A request failed. The order's POST is never resent after a
                timeout, a lost connection or any answer but a 401, which gets one resend, with the
                same ``ref_id``, once the session is renewed. The resend carries a caller's
                ``ref_id`` unchanged too. A failure of the POST after it was sent, such as a 5xx, a
                read or write timeout or a dropped connection, carries the note "The order may
                have been placed, so read the open orders and the recent order history before
                placing it again; its ref_id is <ref_id>." and its ``ref_id`` holds the ``ref_id``
                sent. A 4xx refusal other than a 408 or 409 carries neither, and a reply that
                can't be read as an order ends its message with the same advice, naming the
                ``ref_id``, and holds it as ``ref_id`` too. The recent order history is
                ``get_all_option_orders``, called with the ``account_number`` the order was placed
                with; an order that filled is no longer open, so the open orders alone won't show
                it. Look the order up by its ``ref_id``, which each ``OptionOrder`` that
                ``get_all_option_orders`` returns holds, before placing it again: don't rely on
                Robinhood deduplicating a resent or reused ``ref_id``.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for; no order is sent. After the POST, a reply that can't be
                read as an order, or holds no order id, raises it too, and the order may have been
                placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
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
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
                ref_id=check_ref_id(ref_id),
            )
        )

    @requires_login
    async def order_sell_option_market_by_id(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        option_id: str,
        quantity: Decimal | str | int,
        position_effect: str,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        ref_id: str | None = None,
    ) -> OptionOrder:
        """Sell one option, named by its option id, at the market price, with a market order.

        The option-order rules in the client's docstring hold for it: how an option id names the
        option and when its ``state`` is checked, the market order and what each argument takes;
        ``order_sell_option_market`` names the option by its contract instead.

        With the default ``"gfd"`` (good for the day), a market order that hasn't filled expires
        at the close; this method refuses ``"gtc"`` (good till cancelled), so no market order
        stays open past the day.

        Args:
            option_id: The option's id.
            quantity: The number of contracts.
            position_effect: ``"open"`` or ``"close"``.
            account_number: The account to place the order in, or ``None`` for the default account.
            time_in_force: How long the order stays open, ``"gfd"`` by default.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens as
                ``str(uuid.uuid4())`` writes it, sent as given, or ``None``, the default, to send a
                fresh one; an error after which the order may have been placed holds it as
                ``ref_id`` and in its note or message.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type; nothing is sent.
            ValueError: An opening order's option isn't tradable or ``account_number`` isn't one of
                the listed accounts, refused after the reads, or another argument's value is
                refused before any request, such as ``"gtc"``; no order is sent.
            OptionNotFoundError: No option has that id; no order is sent.
            InactiveOptionError: ``position_effect`` is ``"open"`` and the option's ``state`` isn't
                ``"active"``; no order is sent.
            DefaultAccountError: Without ``account_number``, there is no default account to use; no
                order is sent.
            IncompleteResponseError: The option's record has no ``id`` or ``url``, or, with
                ``position_effect`` ``"open"``, no ``state`` or ``tradability``; no order is sent.
            RequestFailedError: A request failed. The order's POST is never resent after a
                timeout, a lost connection or any answer but a 401, which gets one resend, with the
                same ``ref_id``, once the session is renewed. The resend carries a caller's
                ``ref_id`` unchanged too. A failure of the POST after it was sent, such as a 5xx, a
                read or write timeout or a dropped connection, carries the note "The order may
                have been placed, so read the open orders and the recent order history before
                placing it again; its ref_id is <ref_id>." and its ``ref_id`` holds the ``ref_id``
                sent. A 4xx refusal other than a 408 or 409 carries neither, and a reply that
                can't be read as an order ends its message with the same advice, naming the
                ``ref_id``, and holds it as ``ref_id`` too. The recent order history is
                ``get_all_option_orders``, called with the ``account_number`` the order was placed
                with; an order that filled is no longer open, so the open orders alone won't show
                it. Look the order up by its ``ref_id``, which each ``OptionOrder`` that
                ``get_all_option_orders`` returns holds, before placing it again: don't rely on
                Robinhood deduplicating a resent or reused ``ref_id``.
            UnexpectedResponseError: A read before the order's POST answered with something other
                than what was asked for; no order is sent. After the POST, a reply that can't be
                read as an order, or holds no order id, raises it too, and the order may have been
                placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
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
                        account_number=account_number,
                        time_in_force=time_in_force,
                    ),
                ),
                ref_id=check_ref_id(ref_id),
            )
        )
