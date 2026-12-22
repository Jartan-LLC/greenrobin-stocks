"""The trailing stop order methods on ``Client`` and ``AsyncClient``.

Each method checks its arguments with the stage-1 builder ``trailing_order`` before any routine
exists, so a refusal sends nothing on either client: on ``Client`` it is raised when the method is
called, on ``AsyncClient`` when the coroutine is awaited. Then the method resolves ``ref_id`` with
``check_ref_id``, which refuses one the same way, and runs ``place_order`` with it. The two mixins
hold the same methods with the same docstrings, and nothing else.
"""

from decimal import Decimal

from greenrobin_stocks._core import AsyncCore, SyncCore, requires_login
from greenrobin_stocks._orders.ids import check_ref_id
from greenrobin_stocks._stock_orders._history import StockOrder
from greenrobin_stocks._stock_orders._placement.checks import trailing_order
from greenrobin_stocks._stock_orders._placement.pipeline import place_order


class SyncMethods(SyncCore):
    """The trailing stop order methods on ``Client``."""

    @requires_login
    def order_buy_trailing_stop(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-2, A-4)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        trail_amount: Decimal | str | int,
        *,
        trail_type: str,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        market_hours: str = "regular_hours",
        ref_id: str | None = None,
    ) -> StockOrder:
        """Buy shares with a stop price that trails the price.

        The quantity is a whole number of shares; ``"10.000"`` counts as whole. Pass each number,
        greater than zero, as a ``Decimal``, ``str`` or ``int``; it is sent exactly as given.

        The stop price is the last regular-hours trade price plus the trail, rounded down to its
        increment, toward the market, so the trail is never wider than asked. The limit price is the
        stop price times 1.05, rounded up.

        With ``"gfd"`` an order that hasn't filled expires at the close, so a protective stop must
        pass ``"gtc"`` to stay in place.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            quantity: The number of shares.
            trail_amount: The trail: dollars, or a percentage of the price, by ``trail_type``.
            trail_type: ``"percentage"``, for a trail of ``trail_amount`` percent of the price, or
                ``"amount"``, for a trail of ``trail_amount`` dollars.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gfd"`` (good for the day), the default, or ``"gtc"`` (good till
                cancelled).
            market_hours: ``"regular_hours"`` only; outside regular hours, place a limit order.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens, as
                ``str(uuid.uuid4())`` writes it, sent as given; ``None``, the default, sends a
                fresh one. An error after which the order may have been placed holds it as
                ``ref_id`` and in its note or message.

        Returns:
            The order Robinhood accepted, as a ``StockOrder``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``None``, ``float`` or ``bool``
                number, a choice such as ``time_in_force`` that isn't a ``str``, or a ``ref_id``
                that is neither a ``str`` nor ``None``; nothing is sent.
            ValueError: An argument's value is refused, such as a fractional quantity, a session
                other than ``"regular_hours"``, or a rounded stop price not above the last trade
                price, as a trail under one increment can make it; no order is sent. A ``ref_id``
                that isn't a UUID in lower case with hyphens raises it too; nothing is sent.
                ``account_number`` isn't one of the listed accounts, or matches two of them only
                when letter case is ignored; no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero, or the quote's ``last_trade_price`` is absent, zero or negative; no order is
                sent.
            RequestFailedError: A request failed. The order's POST is never resent after a timeout,
                a lost connection or any answer but a 401, which gets one resend, with the same
                ``ref_id``, once the session is renewed. The resend carries a caller's ``ref_id``
                unchanged too. A failure of the POST after it was sent, such as a 5xx, a read or
                write timeout or a dropped connection, carries the note "The order may have been
                placed, so read the open orders and the recent order history before placing it
                again; its ref_id is <ref_id>." and its ``ref_id`` holds the ``ref_id`` sent. A 4xx
                refusal other than a 408 or 409 carries neither, and a reply that can't be read as
                an order ends its message with the same advice, naming the ``ref_id``, and holds it
                as ``ref_id`` too. The recent order history is ``get_all_stock_orders``, called with
                the ``account_number`` the order was placed with; an order that filled is no longer
                open, so the open orders alone won't show it. The open orders are
                ``get_all_open_stock_orders``, called with the same ``account_number``. Look the
                order up by its ``ref_id``, such as with
                ``find_stock_orders(ref_id=..., account_number=...)`` naming the account the order
                was sent to, before placing it again: don't rely on Robinhood deduplicating a resent
                or reused ``ref_id``.
            UnexpectedResponseError: A page of the account listing isn't a page of results, or links
                off Robinhood's hosts; or another read before the order's POST answered with
                something other than what was asked for; no order is sent. After the POST, a reply
                that can't be read as an order, or holds no order id, raises it too, and the order
                may have been placed: see ``RequestFailedError``.
            UnreadableFieldError: A listed entry isn't a JSON object; or a read before the order's
                POST answered with a value a field can't read, such as an ``is_default`` that can't
                be read (without ``account_number``), an ``account_number`` that isn't a string
                (given ``account_number``), or an account with no URL, no number, a number that
                isn't ASCII letters and digits, or a URL that doesn't name its number; no order is
                sent.
        """
        spec = trailing_order(
            symbol,
            quantity,
            "buy",
            trail_amount,
            trail_type=trail_type,
            time_in_force=time_in_force,
            market_hours=market_hours,
        )
        return self._run(
            place_order(self._state, spec, account_number, ref_id=check_ref_id(ref_id))
        )

    @requires_login
    def order_sell_trailing_stop(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-2, A-4)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        trail_amount: Decimal | str | int,
        *,
        trail_type: str,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        market_hours: str = "regular_hours",
        ref_id: str | None = None,
    ) -> StockOrder:
        """Sell shares with a stop price that trails the price.

        The quantity is a whole number of shares; ``"10.000"`` counts as whole. Pass each number,
        greater than zero, as a ``Decimal``, ``str`` or ``int``; it is sent exactly as given.

        The stop price is the last regular-hours trade price less the trail, rounded up to its
        increment, toward the market, so the trail is never wider than asked.

        With ``"gfd"`` an order that hasn't filled expires at the close, so a protective stop must
        pass ``"gtc"`` to stay in place.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            quantity: The number of shares.
            trail_amount: The trail: dollars, or a percentage of the price, by ``trail_type``.
            trail_type: ``"percentage"``, for a trail of ``trail_amount`` percent of the price, or
                ``"amount"``, for a trail of ``trail_amount`` dollars.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gfd"`` (good for the day), the default, or ``"gtc"`` (good till
                cancelled).
            market_hours: ``"regular_hours"`` only; outside regular hours, place a limit order.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens, as
                ``str(uuid.uuid4())`` writes it, sent as given; ``None``, the default, sends a
                fresh one. An error after which the order may have been placed holds it as
                ``ref_id`` and in its note or message.

        Returns:
            The order Robinhood accepted, as a ``StockOrder``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``None``, ``float`` or ``bool``
                number, a choice such as ``time_in_force`` that isn't a ``str``, or a ``ref_id``
                that is neither a ``str`` nor ``None``; nothing is sent.
            ValueError: An argument's value is refused, such as a fractional quantity, a session
                other than ``"regular_hours"``, a stop price at or below zero, or a rounded stop
                price not below the last trade price, as a trail under one increment can make it; no
                order is sent. A ``ref_id`` that isn't a UUID in lower case with hyphens raises it
                too; nothing is sent. ``account_number`` isn't one of the listed accounts, or
                matches two of them only when letter case is ignored; no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero, or the quote's ``last_trade_price`` is absent, zero or negative; no order is
                sent.
            RequestFailedError: A request failed. The order's POST is never resent after a timeout,
                a lost connection or any answer but a 401, which gets one resend, with the same
                ``ref_id``, once the session is renewed. The resend carries a caller's ``ref_id``
                unchanged too. A failure of the POST after it was sent, such as a 5xx, a read or
                write timeout or a dropped connection, carries the note "The order may have been
                placed, so read the open orders and the recent order history before placing it
                again; its ref_id is <ref_id>." and its ``ref_id`` holds the ``ref_id`` sent. A 4xx
                refusal other than a 408 or 409 carries neither, and a reply that can't be read as
                an order ends its message with the same advice, naming the ``ref_id``, and holds it
                as ``ref_id`` too. The recent order history is ``get_all_stock_orders``, called with
                the ``account_number`` the order was placed with; an order that filled is no longer
                open, so the open orders alone won't show it. The open orders are
                ``get_all_open_stock_orders``, called with the same ``account_number``. Look the
                order up by its ``ref_id``, such as with
                ``find_stock_orders(ref_id=..., account_number=...)`` naming the account the order
                was sent to, before placing it again: don't rely on Robinhood deduplicating a resent
                or reused ``ref_id``.
            UnexpectedResponseError: A page of the account listing isn't a page of results, or links
                off Robinhood's hosts; or another read before the order's POST answered with
                something other than what was asked for; no order is sent. After the POST, a reply
                that can't be read as an order, or holds no order id, raises it too, and the order
                may have been placed: see ``RequestFailedError``.
            UnreadableFieldError: A listed entry isn't a JSON object; or a read before the order's
                POST answered with a value a field can't read, such as an ``is_default`` that can't
                be read (without ``account_number``), an ``account_number`` that isn't a string
                (given ``account_number``), or an account with no URL, no number, a number that
                isn't ASCII letters and digits, or a URL that doesn't name its number; no order is
                sent.
        """
        spec = trailing_order(
            symbol,
            quantity,
            "sell",
            trail_amount,
            trail_type=trail_type,
            time_in_force=time_in_force,
            market_hours=market_hours,
        )
        return self._run(
            place_order(self._state, spec, account_number, ref_id=check_ref_id(ref_id))
        )

    @requires_login
    def order_trailing_stop(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-2, A-4)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        side: str,
        trail_amount: Decimal | str | int,
        *,
        trail_type: str,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        market_hours: str = "regular_hours",
        ref_id: str | None = None,
    ) -> StockOrder:
        """Buy or sell shares with a stop price that trails the price.

        The quantity is a whole number of shares; ``"10.000"`` counts as whole. Pass each number,
        greater than zero, as a ``Decimal``, ``str`` or ``int``; it is sent exactly as given.

        The stop price is computed from the last regular-hours trade price: less the trail for a
        sell, plus the trail for a buy. It is rounded toward the market to its increment, up for a
        sell and down for a buy, so the trail is never wider than asked. A buy's limit price is its
        stop price times 1.05, rounded up.

        With ``"gfd"`` an order that hasn't filled expires at the close, so a protective stop must
        pass ``"gtc"`` to stay in place.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            quantity: The number of shares.
            side: ``"buy"`` or ``"sell"``.
            trail_amount: The trail: dollars, or a percentage of the price, by ``trail_type``.
            trail_type: ``"percentage"``, for a trail of ``trail_amount`` percent of the price, or
                ``"amount"``, for a trail of ``trail_amount`` dollars.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gfd"`` (good for the day), the default, or ``"gtc"`` (good till
                cancelled).
            market_hours: ``"regular_hours"`` only; outside regular hours, place a limit order.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens, as
                ``str(uuid.uuid4())`` writes it, sent as given; ``None``, the default, sends a
                fresh one. An error after which the order may have been placed holds it as
                ``ref_id`` and in its note or message.

        Returns:
            The order Robinhood accepted, as a ``StockOrder``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``None``, ``float`` or ``bool``
                number, a choice such as ``time_in_force`` that isn't a ``str``, or a ``ref_id``
                that is neither a ``str`` nor ``None``; nothing is sent.
            ValueError: An argument's value is refused, such as a fractional quantity, a session
                other than ``"regular_hours"``, a sell's stop price at or below zero, or a rounded
                stop price not below the last trade price for a sell or above it for a buy, as a
                trail under one increment can make it; no order is sent. A ``ref_id`` that isn't a
                UUID in lower case with hyphens raises it too; nothing is sent. ``account_number``
                isn't one of the listed accounts, or matches two of them only when letter case is
                ignored; no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero, or the quote's ``last_trade_price`` is absent, zero or negative; no order is
                sent.
            RequestFailedError: A request failed. The order's POST is never resent after a timeout,
                a lost connection or any answer but a 401, which gets one resend, with the same
                ``ref_id``, once the session is renewed. The resend carries a caller's ``ref_id``
                unchanged too. A failure of the POST after it was sent, such as a 5xx, a read or
                write timeout or a dropped connection, carries the note "The order may have been
                placed, so read the open orders and the recent order history before placing it
                again; its ref_id is <ref_id>." and its ``ref_id`` holds the ``ref_id`` sent. A 4xx
                refusal other than a 408 or 409 carries neither, and a reply that can't be read as
                an order ends its message with the same advice, naming the ``ref_id``, and holds it
                as ``ref_id`` too. The recent order history is ``get_all_stock_orders``, called with
                the ``account_number`` the order was placed with; an order that filled is no longer
                open, so the open orders alone won't show it. The open orders are
                ``get_all_open_stock_orders``, called with the same ``account_number``. Look the
                order up by its ``ref_id``, such as with
                ``find_stock_orders(ref_id=..., account_number=...)`` naming the account the order
                was sent to, before placing it again: don't rely on Robinhood deduplicating a resent
                or reused ``ref_id``.
            UnexpectedResponseError: A page of the account listing isn't a page of results, or links
                off Robinhood's hosts; or another read before the order's POST answered with
                something other than what was asked for; no order is sent. After the POST, a reply
                that can't be read as an order, or holds no order id, raises it too, and the order
                may have been placed: see ``RequestFailedError``.
            UnreadableFieldError: A listed entry isn't a JSON object; or a read before the order's
                POST answered with a value a field can't read, such as an ``is_default`` that can't
                be read (without ``account_number``), an ``account_number`` that isn't a string
                (given ``account_number``), or an account with no URL, no number, a number that
                isn't ASCII letters and digits, or a URL that doesn't name its number; no order is
                sent.
        """
        spec = trailing_order(
            symbol,
            quantity,
            side,
            trail_amount,
            trail_type=trail_type,
            time_in_force=time_in_force,
            market_hours=market_hours,
        )
        return self._run(
            place_order(self._state, spec, account_number, ref_id=check_ref_id(ref_id))
        )


class AsyncMethods(AsyncCore):
    """The trailing stop order methods on ``AsyncClient``, as coroutines."""

    @requires_login
    async def order_buy_trailing_stop(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-2, A-4)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        trail_amount: Decimal | str | int,
        *,
        trail_type: str,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        market_hours: str = "regular_hours",
        ref_id: str | None = None,
    ) -> StockOrder:
        """Buy shares with a stop price that trails the price.

        The quantity is a whole number of shares; ``"10.000"`` counts as whole. Pass each number,
        greater than zero, as a ``Decimal``, ``str`` or ``int``; it is sent exactly as given.

        The stop price is the last regular-hours trade price plus the trail, rounded down to its
        increment, toward the market, so the trail is never wider than asked. The limit price is the
        stop price times 1.05, rounded up.

        With ``"gfd"`` an order that hasn't filled expires at the close, so a protective stop must
        pass ``"gtc"`` to stay in place.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            quantity: The number of shares.
            trail_amount: The trail: dollars, or a percentage of the price, by ``trail_type``.
            trail_type: ``"percentage"``, for a trail of ``trail_amount`` percent of the price, or
                ``"amount"``, for a trail of ``trail_amount`` dollars.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gfd"`` (good for the day), the default, or ``"gtc"`` (good till
                cancelled).
            market_hours: ``"regular_hours"`` only; outside regular hours, place a limit order.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens, as
                ``str(uuid.uuid4())`` writes it, sent as given; ``None``, the default, sends a
                fresh one. An error after which the order may have been placed holds it as
                ``ref_id`` and in its note or message.

        Returns:
            The order Robinhood accepted, as a ``StockOrder``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``None``, ``float`` or ``bool``
                number, a choice such as ``time_in_force`` that isn't a ``str``, or a ``ref_id``
                that is neither a ``str`` nor ``None``; nothing is sent.
            ValueError: An argument's value is refused, such as a fractional quantity, a session
                other than ``"regular_hours"``, or a rounded stop price not above the last trade
                price, as a trail under one increment can make it; no order is sent. A ``ref_id``
                that isn't a UUID in lower case with hyphens raises it too; nothing is sent.
                ``account_number`` isn't one of the listed accounts, or matches two of them only
                when letter case is ignored; no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero, or the quote's ``last_trade_price`` is absent, zero or negative; no order is
                sent.
            RequestFailedError: A request failed. The order's POST is never resent after a timeout,
                a lost connection or any answer but a 401, which gets one resend, with the same
                ``ref_id``, once the session is renewed. The resend carries a caller's ``ref_id``
                unchanged too. A failure of the POST after it was sent, such as a 5xx, a read or
                write timeout or a dropped connection, carries the note "The order may have been
                placed, so read the open orders and the recent order history before placing it
                again; its ref_id is <ref_id>." and its ``ref_id`` holds the ``ref_id`` sent. A 4xx
                refusal other than a 408 or 409 carries neither, and a reply that can't be read as
                an order ends its message with the same advice, naming the ``ref_id``, and holds it
                as ``ref_id`` too. The recent order history is ``get_all_stock_orders``, called with
                the ``account_number`` the order was placed with; an order that filled is no longer
                open, so the open orders alone won't show it. The open orders are
                ``get_all_open_stock_orders``, called with the same ``account_number``. Look the
                order up by its ``ref_id``, such as with
                ``find_stock_orders(ref_id=..., account_number=...)`` naming the account the order
                was sent to, before placing it again: don't rely on Robinhood deduplicating a resent
                or reused ``ref_id``.
            UnexpectedResponseError: A page of the account listing isn't a page of results, or links
                off Robinhood's hosts; or another read before the order's POST answered with
                something other than what was asked for; no order is sent. After the POST, a reply
                that can't be read as an order, or holds no order id, raises it too, and the order
                may have been placed: see ``RequestFailedError``.
            UnreadableFieldError: A listed entry isn't a JSON object; or a read before the order's
                POST answered with a value a field can't read, such as an ``is_default`` that can't
                be read (without ``account_number``), an ``account_number`` that isn't a string
                (given ``account_number``), or an account with no URL, no number, a number that
                isn't ASCII letters and digits, or a URL that doesn't name its number; no order is
                sent.
        """
        spec = trailing_order(
            symbol,
            quantity,
            "buy",
            trail_amount,
            trail_type=trail_type,
            time_in_force=time_in_force,
            market_hours=market_hours,
        )
        return await self._run(
            place_order(self._state, spec, account_number, ref_id=check_ref_id(ref_id))
        )

    @requires_login
    async def order_sell_trailing_stop(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-2, A-4)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        trail_amount: Decimal | str | int,
        *,
        trail_type: str,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        market_hours: str = "regular_hours",
        ref_id: str | None = None,
    ) -> StockOrder:
        """Sell shares with a stop price that trails the price.

        The quantity is a whole number of shares; ``"10.000"`` counts as whole. Pass each number,
        greater than zero, as a ``Decimal``, ``str`` or ``int``; it is sent exactly as given.

        The stop price is the last regular-hours trade price less the trail, rounded up to its
        increment, toward the market, so the trail is never wider than asked.

        With ``"gfd"`` an order that hasn't filled expires at the close, so a protective stop must
        pass ``"gtc"`` to stay in place.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            quantity: The number of shares.
            trail_amount: The trail: dollars, or a percentage of the price, by ``trail_type``.
            trail_type: ``"percentage"``, for a trail of ``trail_amount`` percent of the price, or
                ``"amount"``, for a trail of ``trail_amount`` dollars.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gfd"`` (good for the day), the default, or ``"gtc"`` (good till
                cancelled).
            market_hours: ``"regular_hours"`` only; outside regular hours, place a limit order.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens, as
                ``str(uuid.uuid4())`` writes it, sent as given; ``None``, the default, sends a
                fresh one. An error after which the order may have been placed holds it as
                ``ref_id`` and in its note or message.

        Returns:
            The order Robinhood accepted, as a ``StockOrder``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``None``, ``float`` or ``bool``
                number, a choice such as ``time_in_force`` that isn't a ``str``, or a ``ref_id``
                that is neither a ``str`` nor ``None``; nothing is sent.
            ValueError: An argument's value is refused, such as a fractional quantity, a session
                other than ``"regular_hours"``, a stop price at or below zero, or a rounded stop
                price not below the last trade price, as a trail under one increment can make it; no
                order is sent. A ``ref_id`` that isn't a UUID in lower case with hyphens raises it
                too; nothing is sent. ``account_number`` isn't one of the listed accounts, or
                matches two of them only when letter case is ignored; no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero, or the quote's ``last_trade_price`` is absent, zero or negative; no order is
                sent.
            RequestFailedError: A request failed. The order's POST is never resent after a timeout,
                a lost connection or any answer but a 401, which gets one resend, with the same
                ``ref_id``, once the session is renewed. The resend carries a caller's ``ref_id``
                unchanged too. A failure of the POST after it was sent, such as a 5xx, a read or
                write timeout or a dropped connection, carries the note "The order may have been
                placed, so read the open orders and the recent order history before placing it
                again; its ref_id is <ref_id>." and its ``ref_id`` holds the ``ref_id`` sent. A 4xx
                refusal other than a 408 or 409 carries neither, and a reply that can't be read as
                an order ends its message with the same advice, naming the ``ref_id``, and holds it
                as ``ref_id`` too. The recent order history is ``get_all_stock_orders``, called with
                the ``account_number`` the order was placed with; an order that filled is no longer
                open, so the open orders alone won't show it. The open orders are
                ``get_all_open_stock_orders``, called with the same ``account_number``. Look the
                order up by its ``ref_id``, such as with
                ``find_stock_orders(ref_id=..., account_number=...)`` naming the account the order
                was sent to, before placing it again: don't rely on Robinhood deduplicating a resent
                or reused ``ref_id``.
            UnexpectedResponseError: A page of the account listing isn't a page of results, or links
                off Robinhood's hosts; or another read before the order's POST answered with
                something other than what was asked for; no order is sent. After the POST, a reply
                that can't be read as an order, or holds no order id, raises it too, and the order
                may have been placed: see ``RequestFailedError``.
            UnreadableFieldError: A listed entry isn't a JSON object; or a read before the order's
                POST answered with a value a field can't read, such as an ``is_default`` that can't
                be read (without ``account_number``), an ``account_number`` that isn't a string
                (given ``account_number``), or an account with no URL, no number, a number that
                isn't ASCII letters and digits, or a URL that doesn't name its number; no order is
                sent.
        """
        spec = trailing_order(
            symbol,
            quantity,
            "sell",
            trail_amount,
            trail_type=trail_type,
            time_in_force=time_in_force,
            market_hours=market_hours,
        )
        return await self._run(
            place_order(self._state, spec, account_number, ref_id=check_ref_id(ref_id))
        )

    @requires_login
    async def order_trailing_stop(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-2, A-4)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        side: str,
        trail_amount: Decimal | str | int,
        *,
        trail_type: str,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        market_hours: str = "regular_hours",
        ref_id: str | None = None,
    ) -> StockOrder:
        """Buy or sell shares with a stop price that trails the price.

        The quantity is a whole number of shares; ``"10.000"`` counts as whole. Pass each number,
        greater than zero, as a ``Decimal``, ``str`` or ``int``; it is sent exactly as given.

        The stop price is computed from the last regular-hours trade price: less the trail for a
        sell, plus the trail for a buy. It is rounded toward the market to its increment, up for a
        sell and down for a buy, so the trail is never wider than asked. A buy's limit price is its
        stop price times 1.05, rounded up.

        With ``"gfd"`` an order that hasn't filled expires at the close, so a protective stop must
        pass ``"gtc"`` to stay in place.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            quantity: The number of shares.
            side: ``"buy"`` or ``"sell"``.
            trail_amount: The trail: dollars, or a percentage of the price, by ``trail_type``.
            trail_type: ``"percentage"``, for a trail of ``trail_amount`` percent of the price, or
                ``"amount"``, for a trail of ``trail_amount`` dollars.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gfd"`` (good for the day), the default, or ``"gtc"`` (good till
                cancelled).
            market_hours: ``"regular_hours"`` only; outside regular hours, place a limit order.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens, as
                ``str(uuid.uuid4())`` writes it, sent as given; ``None``, the default, sends a
                fresh one. An error after which the order may have been placed holds it as
                ``ref_id`` and in its note or message.

        Returns:
            The order Robinhood accepted, as a ``StockOrder``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``None``, ``float`` or ``bool``
                number, a choice such as ``time_in_force`` that isn't a ``str``, or a ``ref_id``
                that is neither a ``str`` nor ``None``; nothing is sent.
            ValueError: An argument's value is refused, such as a fractional quantity, a session
                other than ``"regular_hours"``, a sell's stop price at or below zero, or a rounded
                stop price not below the last trade price for a sell or above it for a buy, as a
                trail under one increment can make it; no order is sent. A ``ref_id`` that isn't a
                UUID in lower case with hyphens raises it too; nothing is sent. ``account_number``
                isn't one of the listed accounts, or matches two of them only when letter case is
                ignored; no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero, or the quote's ``last_trade_price`` is absent, zero or negative; no order is
                sent.
            RequestFailedError: A request failed. The order's POST is never resent after a timeout,
                a lost connection or any answer but a 401, which gets one resend, with the same
                ``ref_id``, once the session is renewed. The resend carries a caller's ``ref_id``
                unchanged too. A failure of the POST after it was sent, such as a 5xx, a read or
                write timeout or a dropped connection, carries the note "The order may have been
                placed, so read the open orders and the recent order history before placing it
                again; its ref_id is <ref_id>." and its ``ref_id`` holds the ``ref_id`` sent. A 4xx
                refusal other than a 408 or 409 carries neither, and a reply that can't be read as
                an order ends its message with the same advice, naming the ``ref_id``, and holds it
                as ``ref_id`` too. The recent order history is ``get_all_stock_orders``, called with
                the ``account_number`` the order was placed with; an order that filled is no longer
                open, so the open orders alone won't show it. The open orders are
                ``get_all_open_stock_orders``, called with the same ``account_number``. Look the
                order up by its ``ref_id``, such as with
                ``find_stock_orders(ref_id=..., account_number=...)`` naming the account the order
                was sent to, before placing it again: don't rely on Robinhood deduplicating a resent
                or reused ``ref_id``.
            UnexpectedResponseError: A page of the account listing isn't a page of results, or links
                off Robinhood's hosts; or another read before the order's POST answered with
                something other than what was asked for; no order is sent. After the POST, a reply
                that can't be read as an order, or holds no order id, raises it too, and the order
                may have been placed: see ``RequestFailedError``.
            UnreadableFieldError: A listed entry isn't a JSON object; or a read before the order's
                POST answered with a value a field can't read, such as an ``is_default`` that can't
                be read (without ``account_number``), an ``account_number`` that isn't a string
                (given ``account_number``), or an account with no URL, no number, a number that
                isn't ASCII letters and digits, or a URL that doesn't name its number; no order is
                sent.
        """
        spec = trailing_order(
            symbol,
            quantity,
            side,
            trail_amount,
            trail_type=trail_type,
            time_in_force=time_in_force,
            market_hours=market_hours,
        )
        return await self._run(
            place_order(self._state, spec, account_number, ref_id=check_ref_id(ref_id))
        )
