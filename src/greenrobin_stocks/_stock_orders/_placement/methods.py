"""Stock order placement on ``Client`` and ``AsyncClient``: a guarded pair per order method.

Each method checks its arguments with a stage-1 builder before any routine exists, so a
refusal sends nothing on either client: on ``Client`` it is raised when the method is called,
on ``AsyncClient`` when the coroutine is awaited. Then the method runs ``place_order``. The two
mixins hold the same methods with the same docstrings, and nothing else.
"""

from decimal import Decimal

from greenrobin_stocks._core import AsyncCore, SyncCore, requires_login
from greenrobin_stocks._stock_orders._history import StockOrder
from greenrobin_stocks._stock_orders._placement.checks import (
    dollar_order,
    quantity_order,
    trailing_order,
)
from greenrobin_stocks._stock_orders._placement.pipeline import place_order


class SyncMethods(SyncCore):
    """The stock order placement methods on ``Client``."""

    @requires_login
    def order_buy_market(
        self,
        symbol: str,
        quantity: Decimal | str | int,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        market_hours: str = "regular_hours",
    ) -> StockOrder:
        """Buy shares at the market price.

        The quantity may be fractional, with at most 6 decimal places. Each number is a ``Decimal``,
        a ``str`` or an ``int``, sent exactly as given, and must be greater than zero; a ``float``
        or a ``bool`` raises ``TypeError``.

        A market buy is sent as a limit order at the ask rounded up to its increment, with a 5%
        collar (``preset_percent_limit`` ``"0.05"``).

        ``time_in_force`` is ``"gfd"`` (good for the day); this method refuses ``"gtc"`` (good till
        cancelled), so a market order that hasn't filled expires at the close instead of resting and
        filling on a later day.

        ``market_hours`` picks the session the order trades in; this method accepts only
        ``"regular_hours"`` and refuses any other session before anything is sent, since the
        library sends only limit orders outside regular hours.

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Each argument is checked on its own before anything is sent. The checks that need
        Robinhood's records, the instrument's tick or the quote, run after those reads and before
        the order is sent.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            quantity: The number of shares.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gfd"`` only.
            market_hours: ``"regular_hours"`` only.

        Returns:
            The order Robinhood accepted, as a ``StockOrder``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``account_number`` isn't a ``str``, or a number is a ``float``,
                a ``bool`` or another refused type; nothing is sent.
            ValueError: The symbol is empty or holds a comma; a number isn't a finite number greater
                than zero; a choice isn't one of its accepted values; ``account_number`` isn't ASCII
                letters and digits; the quantity has more than 6 decimal places; ``market_hours``
                isn't ``"regular_hours"``; ``time_in_force`` is ``"gtc"``. Each is raised before the
                order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero, or the quote lacks a price the order needs, or its ask is zero or negative; no
                order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` gives Robinhood's status and body. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed. The recent order history is
                ``get_all_stock_orders``; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
        """
        spec = quantity_order(
            symbol, quantity, "buy", time_in_force=time_in_force, market_hours=market_hours
        )
        return self._run(place_order(self._state, spec, account_number))

    @requires_login
    def order_buy_fractional_by_quantity(
        self,
        symbol: str,
        quantity: Decimal | str | int,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        market_hours: str = "regular_hours",
    ) -> StockOrder:
        """Buy a fractional or whole number of shares at the market price.

        The quantity may be fractional, with at most 6 decimal places. Each number is a ``Decimal``,
        a ``str`` or an ``int``, sent exactly as given, and must be greater than zero; a ``float``
        or a ``bool`` raises ``TypeError``.

        A market buy is sent as a limit order at the ask rounded up to its increment, with a 5%
        collar (``preset_percent_limit`` ``"0.05"``).

        ``time_in_force`` is ``"gfd"`` (good for the day); this method refuses ``"gtc"`` (good till
        cancelled), so a market order that hasn't filled expires at the close instead of resting and
        filling on a later day.

        ``market_hours`` picks the session the order trades in; this method accepts only
        ``"regular_hours"`` and refuses any other session before anything is sent, since the
        library sends only limit orders outside regular hours.

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Each argument is checked on its own before anything is sent. The checks that need
        Robinhood's records, the instrument's tick or the quote, run after those reads and before
        the order is sent.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            quantity: The number of shares.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gfd"`` only.
            market_hours: ``"regular_hours"`` only.

        Returns:
            The order Robinhood accepted, as a ``StockOrder``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``account_number`` isn't a ``str``, or a number is a ``float``,
                a ``bool`` or another refused type; nothing is sent.
            ValueError: The symbol is empty or holds a comma; a number isn't a finite number greater
                than zero; a choice isn't one of its accepted values; ``account_number`` isn't ASCII
                letters and digits; the quantity has more than 6 decimal places; ``market_hours``
                isn't ``"regular_hours"``; ``time_in_force`` is ``"gtc"``. Each is raised before the
                order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero, or the quote lacks a price the order needs, or its ask is zero or negative; no
                order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` gives Robinhood's status and body. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed. The recent order history is
                ``get_all_stock_orders``; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
        """
        spec = quantity_order(
            symbol, quantity, "buy", time_in_force=time_in_force, market_hours=market_hours
        )
        return self._run(place_order(self._state, spec, account_number))

    @requires_login
    def order_buy_fractional_by_price(
        self,
        symbol: str,
        amount_in_dollars: Decimal | str | int,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        market_hours: str = "regular_hours",
    ) -> StockOrder:
        """Buy a dollar amount of a stock at the market price.

        The quantity is the amount divided by the ask, rounded up to 6 decimal places, so the order
        is never under the amount and is over it by at most one 0.000001-share step times the price.
        An amount under $1 is refused. Each number is a ``Decimal``, a ``str`` or an ``int``, sent
        exactly as given, and must be greater than zero; a ``float`` or a ``bool`` raises
        ``TypeError``.

        A market buy is sent as a limit order at the ask rounded up to its increment, with a 5%
        collar (``preset_percent_limit`` ``"0.05"``).

        ``time_in_force`` is ``"gfd"`` (good for the day); this method refuses ``"gtc"`` (good till
        cancelled), so a market order that hasn't filled expires at the close instead of resting and
        filling on a later day.

        ``market_hours`` picks the session the order trades in; this method accepts only
        ``"regular_hours"`` and refuses any other session before anything is sent, since the
        library sends only limit orders outside regular hours.

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Each argument is checked on its own before anything is sent. The checks that need
        Robinhood's records, the instrument's tick or the quote, run after those reads and before
        the order is sent.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            amount_in_dollars: The amount to buy, in dollars; at least $1.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gfd"`` only.
            market_hours: ``"regular_hours"`` only.

        Returns:
            The order Robinhood accepted, as a ``StockOrder``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``account_number`` isn't a ``str``, or a number is a ``float``,
                a ``bool`` or another refused type; nothing is sent.
            ValueError: The symbol is empty or holds a comma; a number isn't a finite number greater
                than zero; a choice isn't one of its accepted values; ``account_number`` isn't ASCII
                letters and digits; ``amount_in_dollars`` is under $1; ``market_hours`` isn't
                ``"regular_hours"``; ``time_in_force`` is ``"gtc"``. Each is raised before the order
                is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero, or the quote lacks a price the order needs, or its ask is zero or negative; no
                order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` gives Robinhood's status and body. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed. The recent order history is
                ``get_all_stock_orders``; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
        """
        spec = dollar_order(
            symbol, amount_in_dollars, "buy", time_in_force=time_in_force, market_hours=market_hours
        )
        return self._run(place_order(self._state, spec, account_number))

    @requires_login
    def order_buy_limit(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-2, A-4)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        limit_price: Decimal | str | int,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        market_hours: str = "regular_hours",
    ) -> StockOrder:
        """Buy shares at a limit price or better.

        The quantity is a whole number of shares, written with or without decimals (``"10.000"`` is
        whole). Each number is a ``Decimal``, a ``str`` or an ``int``, sent exactly as given, and
        must be greater than zero; a ``float`` or a ``bool`` raises ``TypeError``.

        A price below $1 takes at most 4 decimal places and a price from $1 up at most 2; when the
        instrument has a ``min_tick_size``, a price is also a whole multiple of it. A price off its
        increment is refused with ``ValueError`` and never rounded.

        A ``None`` price raises ``TypeError``; only ``order`` reads a ``None`` price as none given.

        ``time_in_force`` is ``"gfd"`` (good for the day), the default, or ``"gtc"`` (good till
        cancelled). With ``"gfd"`` an order that hasn't filled expires at the close; pass ``"gtc"``
        to keep it open.

        ``market_hours`` picks the session the order trades in: ``"regular_hours"``,
        ``"extended_hours"`` or ``"all_day_hours"``, each accepted here, since a limit order trades
        in every session.

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Each argument is checked on its own before anything is sent. The checks that need
        Robinhood's records, the instrument's tick or the quote, run after those reads and before
        the order is sent.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            quantity: The number of shares.
            limit_price: The limit price.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gfd"`` or ``"gtc"``.
            market_hours: ``"regular_hours"``, ``"extended_hours"`` or ``"all_day_hours"``.

        Returns:
            The order Robinhood accepted, as a ``StockOrder``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``account_number`` isn't a ``str``, or a number is ``None``, a
                ``float``, a ``bool`` or another refused type; nothing is sent.
            ValueError: The symbol is empty or holds a comma; a number isn't a finite number greater
                than zero; a choice isn't one of its accepted values; ``account_number`` isn't ASCII
                letters and digits; the quantity is fractional; a price is off its increment or the
                instrument's tick. Each is raised before the order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero, or the quote lacks a price the order needs; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` gives Robinhood's status and body. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed. The recent order history is
                ``get_all_stock_orders``; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
        """
        spec = quantity_order(
            symbol,
            quantity,
            "buy",
            limit_price=limit_price,
            time_in_force=time_in_force,
            market_hours=market_hours,
            named_kind="limit",
        )
        return self._run(place_order(self._state, spec, account_number))

    @requires_login
    def order_buy_stop_loss(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-2, A-4)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        stop_price: Decimal | str | int,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        market_hours: str = "regular_hours",
    ) -> StockOrder:
        """Buy shares at the market price once the price rises to a stop price.

        The quantity is a whole number of shares, written with or without decimals (``"10.000"`` is
        whole). Each number is a ``Decimal``, a ``str`` or an ``int``, sent exactly as given, and
        must be greater than zero; a ``float`` or a ``bool`` raises ``TypeError``.

        A price below $1 takes at most 4 decimal places and a price from $1 up at most 2; when the
        instrument has a ``min_tick_size``, a price is also a whole multiple of it. A price off its
        increment is refused with ``ValueError`` and never rounded.

        A ``None`` price raises ``TypeError``; only ``order`` reads a ``None`` price as none given.

        ``time_in_force`` is ``"gfd"`` (good for the day), the default, or ``"gtc"`` (good till
        cancelled). With ``"gfd"`` an order that hasn't filled expires at the close, so a
        protective stop must pass ``"gtc"`` to stay in place.

        ``market_hours`` picks the session the order trades in; this method accepts only
        ``"regular_hours"`` and refuses any other session before anything is sent, since the
        library sends only limit orders outside regular hours.

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Each argument is checked on its own before anything is sent. The checks that need
        Robinhood's records, the instrument's tick or the quote, run after those reads and before
        the order is sent.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            quantity: The number of shares.
            stop_price: The stop price that triggers the order.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gfd"`` or ``"gtc"``.
            market_hours: ``"regular_hours"`` only.

        Returns:
            The order Robinhood accepted, as a ``StockOrder``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``account_number`` isn't a ``str``, or a number is ``None``, a
                ``float``, a ``bool`` or another refused type; nothing is sent.
            ValueError: The symbol is empty or holds a comma; a number isn't a finite number greater
                than zero; a choice isn't one of its accepted values; ``account_number`` isn't ASCII
                letters and digits; the quantity is fractional; a price is off its increment or the
                instrument's tick; ``market_hours`` isn't ``"regular_hours"``. Each is raised before
                the order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero, or the quote lacks a price the order needs; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` gives Robinhood's status and body. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed. The recent order history is
                ``get_all_stock_orders``; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
        """
        spec = quantity_order(
            symbol,
            quantity,
            "buy",
            stop_price=stop_price,
            time_in_force=time_in_force,
            market_hours=market_hours,
            named_kind="stop_loss",
        )
        return self._run(place_order(self._state, spec, account_number))

    @requires_login
    def order_buy_stop_limit(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-2, A-4)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        limit_price: Decimal | str | int,
        stop_price: Decimal | str | int,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        market_hours: str = "regular_hours",
    ) -> StockOrder:
        """Buy shares at a limit price once the price rises to a stop price.

        The quantity is a whole number of shares, written with or without decimals (``"10.000"`` is
        whole). Each number is a ``Decimal``, a ``str`` or an ``int``, sent exactly as given, and
        must be greater than zero; a ``float`` or a ``bool`` raises ``TypeError``.

        A price below $1 takes at most 4 decimal places and a price from $1 up at most 2; when the
        instrument has a ``min_tick_size``, a price is also a whole multiple of it. A price off its
        increment is refused with ``ValueError`` and never rounded.

        A ``None`` price raises ``TypeError``; only ``order`` reads a ``None`` price as none given.

        ``time_in_force`` is ``"gfd"`` (good for the day), the default, or ``"gtc"`` (good till
        cancelled). With ``"gfd"`` an order that hasn't filled expires at the close, so a
        protective stop must pass ``"gtc"`` to stay in place.

        ``market_hours`` picks the session the order trades in; this method accepts only
        ``"regular_hours"`` and refuses any other session before anything is sent, since the
        library sends only limit orders outside regular hours.

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Each argument is checked on its own before anything is sent. The checks that need
        Robinhood's records, the instrument's tick or the quote, run after those reads and before
        the order is sent.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            quantity: The number of shares.
            limit_price: The limit price.
            stop_price: The stop price that triggers the order.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gfd"`` or ``"gtc"``.
            market_hours: ``"regular_hours"`` only.

        Returns:
            The order Robinhood accepted, as a ``StockOrder``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``account_number`` isn't a ``str``, or a number is ``None``, a
                ``float``, a ``bool`` or another refused type; nothing is sent.
            ValueError: The symbol is empty or holds a comma; a number isn't a finite number greater
                than zero; a choice isn't one of its accepted values; ``account_number`` isn't ASCII
                letters and digits; the quantity is fractional; a price is off its increment or the
                instrument's tick; ``market_hours`` isn't ``"regular_hours"``. Each is raised before
                the order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero, or the quote lacks a price the order needs; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` gives Robinhood's status and body. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed. The recent order history is
                ``get_all_stock_orders``; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
        """
        spec = quantity_order(
            symbol,
            quantity,
            "buy",
            limit_price=limit_price,
            stop_price=stop_price,
            time_in_force=time_in_force,
            market_hours=market_hours,
            named_kind="stop_limit",
        )
        return self._run(place_order(self._state, spec, account_number))

    @requires_login
    def order_buy_trailing_stop(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-2, A-4)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        trail_amount: Decimal | str | int,
        *,
        trail_type: str = "percentage",
        account_number: str | None = None,
        time_in_force: str = "gfd",
        market_hours: str = "regular_hours",
    ) -> StockOrder:
        """Buy shares with a stop price that trails the price.

        The quantity is a whole number of shares, written with or without decimals (``"10.000"`` is
        whole). Each number is a ``Decimal``, a ``str`` or an ``int``, sent exactly as given, and
        must be greater than zero; a ``float`` or a ``bool`` raises ``TypeError``.

        The stop price is computed from the last regular-hours trade price: less the trail for a
        sell, plus the trail for a buy. It is rounded toward the market to its increment, up for a
        sell and down for a buy, so the trail is never wider than asked. A buy's limit price is its
        stop price times 1.05, rounded up. The trail is sent as written. The order is refused when
        the last trade price isn't above zero, when a sell's stop price would be at or below zero,
        and when the rounded stop price isn't below the last trade price for a sell or above it for
        a buy, as a trail under one increment can make it.

        ``trail_type`` is ``"percentage"``, for a trail of ``trail_amount`` percent of the price, or
        ``"amount"``, for a trail of ``trail_amount`` dollars.

        ``time_in_force`` is ``"gfd"`` (good for the day), the default, or ``"gtc"`` (good till
        cancelled). With ``"gfd"`` an order that hasn't filled expires at the close, so a
        protective stop must pass ``"gtc"`` to stay in place.

        ``market_hours`` picks the session the order trades in; this method accepts only
        ``"regular_hours"`` and refuses any other session before anything is sent, since the
        library sends only limit orders outside regular hours.

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Each argument is checked on its own before anything is sent. The checks that need
        Robinhood's records, the instrument's tick or the quote, run after those reads and before
        the order is sent.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            quantity: The number of shares.
            trail_amount: The trail: dollars, or a percentage of the price, by ``trail_type``.
            trail_type: ``"percentage"`` or ``"amount"``.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gfd"`` or ``"gtc"``.
            market_hours: ``"regular_hours"`` only.

        Returns:
            The order Robinhood accepted, as a ``StockOrder``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``account_number`` isn't a ``str``, or a number is ``None``, a
                ``float``, a ``bool`` or another refused type; nothing is sent.
            ValueError: The symbol is empty or holds a comma; a number isn't a finite number greater
                than zero; a choice isn't one of its accepted values; ``account_number`` isn't ASCII
                letters and digits; the quantity is fractional; ``market_hours`` isn't
                ``"regular_hours"``; the rounded stop price isn't above the last trade price. Each
                is raised before the order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero, or the quote lacks a price the order needs, or its last trade price isn't
                above zero; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` gives Robinhood's status and body. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed. The recent order history is
                ``get_all_stock_orders``; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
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
        return self._run(place_order(self._state, spec, account_number))

    @requires_login
    def order_sell_market(
        self,
        symbol: str,
        quantity: Decimal | str | int,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        market_hours: str = "regular_hours",
    ) -> StockOrder:
        """Sell shares at the market price.

        The quantity may be fractional, with at most 6 decimal places. Each number is a ``Decimal``,
        a ``str`` or an ``int``, sent exactly as given, and must be greater than zero; a ``float``
        or a ``bool`` raises ``TypeError``.

        ``time_in_force`` is ``"gfd"`` (good for the day); this method refuses ``"gtc"`` (good till
        cancelled), so a market order that hasn't filled expires at the close instead of resting and
        filling on a later day.

        ``market_hours`` picks the session the order trades in; this method accepts only
        ``"regular_hours"`` and refuses any other session before anything is sent, since the
        library sends only limit orders outside regular hours.

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Each argument is checked on its own before anything is sent. The checks that need
        Robinhood's records, the instrument's tick or the quote, run after those reads and before
        the order is sent.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            quantity: The number of shares.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gfd"`` only.
            market_hours: ``"regular_hours"`` only.

        Returns:
            The order Robinhood accepted, as a ``StockOrder``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``account_number`` isn't a ``str``, or a number is a ``float``,
                a ``bool`` or another refused type; nothing is sent.
            ValueError: The symbol is empty or holds a comma; a number isn't a finite number greater
                than zero; a choice isn't one of its accepted values; ``account_number`` isn't ASCII
                letters and digits; the quantity has more than 6 decimal places; ``market_hours``
                isn't ``"regular_hours"``; ``time_in_force`` is ``"gtc"``. Each is raised before the
                order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero, or the quote lacks a price the order needs; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` gives Robinhood's status and body. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed. The recent order history is
                ``get_all_stock_orders``; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
        """
        spec = quantity_order(
            symbol, quantity, "sell", time_in_force=time_in_force, market_hours=market_hours
        )
        return self._run(place_order(self._state, spec, account_number))

    @requires_login
    def order_sell_fractional_by_quantity(
        self,
        symbol: str,
        quantity: Decimal | str | int,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        market_hours: str = "regular_hours",
    ) -> StockOrder:
        """Sell a fractional or whole number of shares at the market price.

        The quantity may be fractional, with at most 6 decimal places. Each number is a ``Decimal``,
        a ``str`` or an ``int``, sent exactly as given, and must be greater than zero; a ``float``
        or a ``bool`` raises ``TypeError``.

        ``time_in_force`` is ``"gfd"`` (good for the day); this method refuses ``"gtc"`` (good till
        cancelled), so a market order that hasn't filled expires at the close instead of resting and
        filling on a later day.

        ``market_hours`` picks the session the order trades in; this method accepts only
        ``"regular_hours"`` and refuses any other session before anything is sent, since the
        library sends only limit orders outside regular hours.

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Each argument is checked on its own before anything is sent. The checks that need
        Robinhood's records, the instrument's tick or the quote, run after those reads and before
        the order is sent.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            quantity: The number of shares.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gfd"`` only.
            market_hours: ``"regular_hours"`` only.

        Returns:
            The order Robinhood accepted, as a ``StockOrder``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``account_number`` isn't a ``str``, or a number is a ``float``,
                a ``bool`` or another refused type; nothing is sent.
            ValueError: The symbol is empty or holds a comma; a number isn't a finite number greater
                than zero; a choice isn't one of its accepted values; ``account_number`` isn't ASCII
                letters and digits; the quantity has more than 6 decimal places; ``market_hours``
                isn't ``"regular_hours"``; ``time_in_force`` is ``"gtc"``. Each is raised before the
                order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero, or the quote lacks a price the order needs; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` gives Robinhood's status and body. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed. The recent order history is
                ``get_all_stock_orders``; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
        """
        spec = quantity_order(
            symbol, quantity, "sell", time_in_force=time_in_force, market_hours=market_hours
        )
        return self._run(place_order(self._state, spec, account_number))

    @requires_login
    def order_sell_fractional_by_price(
        self,
        symbol: str,
        amount_in_dollars: Decimal | str | int,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        market_hours: str = "regular_hours",
    ) -> StockOrder:
        """Sell a dollar amount of a stock at the market price.

        The quantity is the amount divided by the bid, rounded up to 6 decimal places, so the order
        is never under the amount and is over it by at most one 0.000001-share step times the price.
        An amount under $1 is refused. The rounded-up quantity can exceed the shares held, in which
        case Robinhood refuses the order. Each number is a ``Decimal``, a ``str`` or an ``int``,
        sent exactly as given, and must be greater than zero; a ``float`` or a ``bool`` raises
        ``TypeError``.

        ``time_in_force`` is ``"gfd"`` (good for the day); this method refuses ``"gtc"`` (good till
        cancelled), so a market order that hasn't filled expires at the close instead of resting and
        filling on a later day.

        ``market_hours`` picks the session the order trades in; this method accepts only
        ``"regular_hours"`` and refuses any other session before anything is sent, since the
        library sends only limit orders outside regular hours.

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Each argument is checked on its own before anything is sent. The checks that need
        Robinhood's records, the instrument's tick or the quote, run after those reads and before
        the order is sent.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            amount_in_dollars: The amount to sell, in dollars; at least $1.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gfd"`` only.
            market_hours: ``"regular_hours"`` only.

        Returns:
            The order Robinhood accepted, as a ``StockOrder``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``account_number`` isn't a ``str``, or a number is a ``float``,
                a ``bool`` or another refused type; nothing is sent.
            ValueError: The symbol is empty or holds a comma; a number isn't a finite number greater
                than zero; a choice isn't one of its accepted values; ``account_number`` isn't ASCII
                letters and digits; ``amount_in_dollars`` is under $1; ``market_hours`` isn't
                ``"regular_hours"``; ``time_in_force`` is ``"gtc"``. Each is raised before the order
                is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero, or the quote lacks a price the order needs, or its bid is zero or negative; no
                order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` gives Robinhood's status and body. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed. The recent order history is
                ``get_all_stock_orders``; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
        """
        spec = dollar_order(
            symbol,
            amount_in_dollars,
            "sell",
            time_in_force=time_in_force,
            market_hours=market_hours,
        )
        return self._run(place_order(self._state, spec, account_number))

    @requires_login
    def order_sell_limit(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-2, A-4)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        limit_price: Decimal | str | int,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        market_hours: str = "regular_hours",
    ) -> StockOrder:
        """Sell shares at a limit price or better.

        The quantity is a whole number of shares, written with or without decimals (``"10.000"`` is
        whole). Each number is a ``Decimal``, a ``str`` or an ``int``, sent exactly as given, and
        must be greater than zero; a ``float`` or a ``bool`` raises ``TypeError``.

        A price below $1 takes at most 4 decimal places and a price from $1 up at most 2; when the
        instrument has a ``min_tick_size``, a price is also a whole multiple of it. A price off its
        increment is refused with ``ValueError`` and never rounded.

        A ``None`` price raises ``TypeError``; only ``order`` reads a ``None`` price as none given.

        ``time_in_force`` is ``"gfd"`` (good for the day), the default, or ``"gtc"`` (good till
        cancelled). With ``"gfd"`` an order that hasn't filled expires at the close; pass ``"gtc"``
        to keep it open.

        ``market_hours`` picks the session the order trades in: ``"regular_hours"``,
        ``"extended_hours"`` or ``"all_day_hours"``, each accepted here, since a limit order trades
        in every session.

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Each argument is checked on its own before anything is sent. The checks that need
        Robinhood's records, the instrument's tick or the quote, run after those reads and before
        the order is sent.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            quantity: The number of shares.
            limit_price: The limit price.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gfd"`` or ``"gtc"``.
            market_hours: ``"regular_hours"``, ``"extended_hours"`` or ``"all_day_hours"``.

        Returns:
            The order Robinhood accepted, as a ``StockOrder``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``account_number`` isn't a ``str``, or a number is ``None``, a
                ``float``, a ``bool`` or another refused type; nothing is sent.
            ValueError: The symbol is empty or holds a comma; a number isn't a finite number greater
                than zero; a choice isn't one of its accepted values; ``account_number`` isn't ASCII
                letters and digits; the quantity is fractional; a price is off its increment or the
                instrument's tick. Each is raised before the order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero, or the quote lacks a price the order needs; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` gives Robinhood's status and body. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed. The recent order history is
                ``get_all_stock_orders``; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
        """
        spec = quantity_order(
            symbol,
            quantity,
            "sell",
            limit_price=limit_price,
            time_in_force=time_in_force,
            market_hours=market_hours,
            named_kind="limit",
        )
        return self._run(place_order(self._state, spec, account_number))

    @requires_login
    def order_sell_stop_loss(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-2, A-4)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        stop_price: Decimal | str | int,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        market_hours: str = "regular_hours",
    ) -> StockOrder:
        """Sell shares at the market price once the price falls to a stop price.

        The quantity is a whole number of shares, written with or without decimals (``"10.000"`` is
        whole). Each number is a ``Decimal``, a ``str`` or an ``int``, sent exactly as given, and
        must be greater than zero; a ``float`` or a ``bool`` raises ``TypeError``.

        A price below $1 takes at most 4 decimal places and a price from $1 up at most 2; when the
        instrument has a ``min_tick_size``, a price is also a whole multiple of it. A price off its
        increment is refused with ``ValueError`` and never rounded.

        A ``None`` price raises ``TypeError``; only ``order`` reads a ``None`` price as none given.

        ``time_in_force`` is ``"gfd"`` (good for the day), the default, or ``"gtc"`` (good till
        cancelled). With ``"gfd"`` an order that hasn't filled expires at the close, so a
        protective stop must pass ``"gtc"`` to stay in place.

        ``market_hours`` picks the session the order trades in; this method accepts only
        ``"regular_hours"`` and refuses any other session before anything is sent, since the
        library sends only limit orders outside regular hours.

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Each argument is checked on its own before anything is sent. The checks that need
        Robinhood's records, the instrument's tick or the quote, run after those reads and before
        the order is sent.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            quantity: The number of shares.
            stop_price: The stop price that triggers the order.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gfd"`` or ``"gtc"``.
            market_hours: ``"regular_hours"`` only.

        Returns:
            The order Robinhood accepted, as a ``StockOrder``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``account_number`` isn't a ``str``, or a number is ``None``, a
                ``float``, a ``bool`` or another refused type; nothing is sent.
            ValueError: The symbol is empty or holds a comma; a number isn't a finite number greater
                than zero; a choice isn't one of its accepted values; ``account_number`` isn't ASCII
                letters and digits; the quantity is fractional; a price is off its increment or the
                instrument's tick; ``market_hours`` isn't ``"regular_hours"``. Each is raised before
                the order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero, or the quote lacks a price the order needs; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` gives Robinhood's status and body. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed. The recent order history is
                ``get_all_stock_orders``; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
        """
        spec = quantity_order(
            symbol,
            quantity,
            "sell",
            stop_price=stop_price,
            time_in_force=time_in_force,
            market_hours=market_hours,
            named_kind="stop_loss",
        )
        return self._run(place_order(self._state, spec, account_number))

    @requires_login
    def order_sell_stop_limit(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-2, A-4)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        limit_price: Decimal | str | int,
        stop_price: Decimal | str | int,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        market_hours: str = "regular_hours",
    ) -> StockOrder:
        """Sell shares at a limit price once the price falls to a stop price.

        The quantity is a whole number of shares, written with or without decimals (``"10.000"`` is
        whole). Each number is a ``Decimal``, a ``str`` or an ``int``, sent exactly as given, and
        must be greater than zero; a ``float`` or a ``bool`` raises ``TypeError``.

        A price below $1 takes at most 4 decimal places and a price from $1 up at most 2; when the
        instrument has a ``min_tick_size``, a price is also a whole multiple of it. A price off its
        increment is refused with ``ValueError`` and never rounded.

        A ``None`` price raises ``TypeError``; only ``order`` reads a ``None`` price as none given.

        ``time_in_force`` is ``"gfd"`` (good for the day), the default, or ``"gtc"`` (good till
        cancelled). With ``"gfd"`` an order that hasn't filled expires at the close, so a
        protective stop must pass ``"gtc"`` to stay in place.

        ``market_hours`` picks the session the order trades in; this method accepts only
        ``"regular_hours"`` and refuses any other session before anything is sent, since the
        library sends only limit orders outside regular hours.

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Each argument is checked on its own before anything is sent. The checks that need
        Robinhood's records, the instrument's tick or the quote, run after those reads and before
        the order is sent.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            quantity: The number of shares.
            limit_price: The limit price.
            stop_price: The stop price that triggers the order.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gfd"`` or ``"gtc"``.
            market_hours: ``"regular_hours"`` only.

        Returns:
            The order Robinhood accepted, as a ``StockOrder``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``account_number`` isn't a ``str``, or a number is ``None``, a
                ``float``, a ``bool`` or another refused type; nothing is sent.
            ValueError: The symbol is empty or holds a comma; a number isn't a finite number greater
                than zero; a choice isn't one of its accepted values; ``account_number`` isn't ASCII
                letters and digits; the quantity is fractional; a price is off its increment or the
                instrument's tick; ``market_hours`` isn't ``"regular_hours"``. Each is raised before
                the order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero, or the quote lacks a price the order needs; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` gives Robinhood's status and body. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed. The recent order history is
                ``get_all_stock_orders``; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
        """
        spec = quantity_order(
            symbol,
            quantity,
            "sell",
            limit_price=limit_price,
            stop_price=stop_price,
            time_in_force=time_in_force,
            market_hours=market_hours,
            named_kind="stop_limit",
        )
        return self._run(place_order(self._state, spec, account_number))

    @requires_login
    def order_sell_trailing_stop(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-2, A-4)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        trail_amount: Decimal | str | int,
        *,
        trail_type: str = "percentage",
        account_number: str | None = None,
        time_in_force: str = "gfd",
        market_hours: str = "regular_hours",
    ) -> StockOrder:
        """Sell shares with a stop price that trails the price.

        The quantity is a whole number of shares, written with or without decimals (``"10.000"`` is
        whole). Each number is a ``Decimal``, a ``str`` or an ``int``, sent exactly as given, and
        must be greater than zero; a ``float`` or a ``bool`` raises ``TypeError``.

        The stop price is computed from the last regular-hours trade price: less the trail for a
        sell, plus the trail for a buy. It is rounded toward the market to its increment, up for a
        sell and down for a buy, so the trail is never wider than asked. A buy's limit price is its
        stop price times 1.05, rounded up. The trail is sent as written. The order is refused when
        the last trade price isn't above zero, when a sell's stop price would be at or below zero,
        and when the rounded stop price isn't below the last trade price for a sell or above it for
        a buy, as a trail under one increment can make it.

        ``trail_type`` is ``"percentage"``, for a trail of ``trail_amount`` percent of the price, or
        ``"amount"``, for a trail of ``trail_amount`` dollars.

        ``time_in_force`` is ``"gfd"`` (good for the day), the default, or ``"gtc"`` (good till
        cancelled). With ``"gfd"`` an order that hasn't filled expires at the close, so a
        protective stop must pass ``"gtc"`` to stay in place.

        ``market_hours`` picks the session the order trades in; this method accepts only
        ``"regular_hours"`` and refuses any other session before anything is sent, since the
        library sends only limit orders outside regular hours.

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Each argument is checked on its own before anything is sent. The checks that need
        Robinhood's records, the instrument's tick or the quote, run after those reads and before
        the order is sent.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            quantity: The number of shares.
            trail_amount: The trail: dollars, or a percentage of the price, by ``trail_type``.
            trail_type: ``"percentage"`` or ``"amount"``.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gfd"`` or ``"gtc"``.
            market_hours: ``"regular_hours"`` only.

        Returns:
            The order Robinhood accepted, as a ``StockOrder``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``account_number`` isn't a ``str``, or a number is ``None``, a
                ``float``, a ``bool`` or another refused type; nothing is sent.
            ValueError: The symbol is empty or holds a comma; a number isn't a finite number greater
                than zero; a choice isn't one of its accepted values; ``account_number`` isn't ASCII
                letters and digits; the quantity is fractional; ``market_hours`` isn't
                ``"regular_hours"``; the stop price would be at or below zero; the rounded stop
                price isn't below the last trade price. Each is raised before the order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero, or the quote lacks a price the order needs, or its last trade price isn't
                above zero; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` gives Robinhood's status and body. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed. The recent order history is
                ``get_all_stock_orders``; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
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
        return self._run(place_order(self._state, spec, account_number))

    @requires_login
    def order_trailing_stop(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-2, A-4)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        side: str,
        trail_amount: Decimal | str | int,
        *,
        trail_type: str = "percentage",
        account_number: str | None = None,
        time_in_force: str = "gfd",
        market_hours: str = "regular_hours",
    ) -> StockOrder:
        """Buy or sell shares with a stop price that trails the price.

        The quantity is a whole number of shares, written with or without decimals (``"10.000"`` is
        whole). Each number is a ``Decimal``, a ``str`` or an ``int``, sent exactly as given, and
        must be greater than zero; a ``float`` or a ``bool`` raises ``TypeError``.

        The stop price is computed from the last regular-hours trade price: less the trail for a
        sell, plus the trail for a buy. It is rounded toward the market to its increment, up for a
        sell and down for a buy, so the trail is never wider than asked. A buy's limit price is its
        stop price times 1.05, rounded up. The trail is sent as written. The order is refused when
        the last trade price isn't above zero, when a sell's stop price would be at or below zero,
        and when the rounded stop price isn't below the last trade price for a sell or above it for
        a buy, as a trail under one increment can make it.

        ``side`` is ``"buy"`` or ``"sell"``.

        ``trail_type`` is ``"percentage"``, for a trail of ``trail_amount`` percent of the price, or
        ``"amount"``, for a trail of ``trail_amount`` dollars.

        ``time_in_force`` is ``"gfd"`` (good for the day), the default, or ``"gtc"`` (good till
        cancelled). With ``"gfd"`` an order that hasn't filled expires at the close, so a
        protective stop must pass ``"gtc"`` to stay in place.

        ``market_hours`` picks the session the order trades in; this method accepts only
        ``"regular_hours"`` and refuses any other session before anything is sent, since the
        library sends only limit orders outside regular hours.

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Each argument is checked on its own before anything is sent. The checks that need
        Robinhood's records, the instrument's tick or the quote, run after those reads and before
        the order is sent.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            quantity: The number of shares.
            side: ``"buy"`` or ``"sell"``.
            trail_amount: The trail: dollars, or a percentage of the price, by ``trail_type``.
            trail_type: ``"percentage"`` or ``"amount"``.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gfd"`` or ``"gtc"``.
            market_hours: ``"regular_hours"`` only.

        Returns:
            The order Robinhood accepted, as a ``StockOrder``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``account_number`` isn't a ``str``, or a number is ``None``, a
                ``float``, a ``bool`` or another refused type; nothing is sent.
            ValueError: The symbol is empty or holds a comma; a number isn't a finite number greater
                than zero; a choice isn't one of its accepted values; ``account_number`` isn't ASCII
                letters and digits; the quantity is fractional; ``market_hours`` isn't
                ``"regular_hours"``; a sell's stop price would be at or below zero; the rounded stop
                price isn't below the last trade price for a sell or above it for a buy. Each is
                raised before the order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero, or the quote lacks a price the order needs, or its last trade price isn't
                above zero; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` gives Robinhood's status and body. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed. The recent order history is
                ``get_all_stock_orders``; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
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
        return self._run(place_order(self._state, spec, account_number))

    @requires_login
    def order(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-2, A-4)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        side: str,
        *,
        limit_price: Decimal | str | int | None = None,
        stop_price: Decimal | str | int | None = None,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        market_hours: str = "regular_hours",
    ) -> StockOrder:
        """Place a stock order of the kind the prices given describe.

        The kind follows from the prices given: neither, a market order; ``limit_price`` alone, a
        limit order; ``stop_price`` alone, a stop-loss order; both, a stop-limit order.

        The quantity may be fractional, with at most 6 decimal places, only on a market order in
        regular hours; every other kind takes whole shares. Each number is a ``Decimal``, a ``str``
        or an ``int``, sent exactly as given, and must be greater than zero; a ``float`` or a
        ``bool`` raises ``TypeError``.

        A market buy is sent as a limit order at the ask rounded up to its increment, with a 5%
        collar (``preset_percent_limit`` ``"0.05"``).

        A price below $1 takes at most 4 decimal places and a price from $1 up at most 2; when the
        instrument has a ``min_tick_size``, a price is also a whole multiple of it. A price off its
        increment is refused with ``ValueError`` and never rounded.

        ``side`` is ``"buy"`` or ``"sell"``.

        ``time_in_force`` is ``"gfd"`` (good for the day), the default, or ``"gtc"`` (good till
        cancelled). With ``"gfd"`` an order that hasn't filled expires at the close, so a
        protective stop must pass ``"gtc"`` to stay in place. ``"gtc"`` is refused for a market
        order, buy or sell, so one can't rest and fill on a later day.

        ``market_hours`` picks the session the order trades in. This method accepts
        ``"regular_hours"``, ``"extended_hours"`` or ``"all_day_hours"`` for a limit order; for any
        other kind it accepts only ``"regular_hours"`` and refuses any other session before anything
        is sent, since the library sends only limit orders outside regular hours.

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Each argument is checked on its own before anything is sent. The checks that need
        Robinhood's records, the instrument's tick or the quote, run after those reads and before
        the order is sent.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            quantity: The number of shares.
            side: ``"buy"`` or ``"sell"``.
            limit_price: The limit price, or ``None``.
            stop_price: The stop price that triggers the order, or ``None``.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gfd"`` or ``"gtc"``.
            market_hours: ``"regular_hours"``, ``"extended_hours"`` or ``"all_day_hours"``.

        Returns:
            The order Robinhood accepted, as a ``StockOrder``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``account_number`` isn't a ``str``, or a number is a ``float``,
                a ``bool`` or another refused type; nothing is sent.
            ValueError: The symbol is empty or holds a comma; a number isn't a finite number greater
                than zero; a choice isn't one of its accepted values; ``account_number`` isn't ASCII
                letters and digits; the quantity is fractional on any kind but a market order, or
                has more than 6 decimal places; a price is off its increment or the instrument's
                tick; ``time_in_force`` is ``"gtc"`` on a market order; the order isn't a limit
                order and ``market_hours`` isn't ``"regular_hours"``. Each is raised before the
                order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero, or the quote lacks a price the order needs, or its ask is zero or negative on
                a market buy; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` gives Robinhood's status and body. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed. The recent order history is
                ``get_all_stock_orders``; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
        """
        spec = quantity_order(
            symbol,
            quantity,
            side,
            limit_price=limit_price,
            stop_price=stop_price,
            time_in_force=time_in_force,
            market_hours=market_hours,
        )
        return self._run(place_order(self._state, spec, account_number))


class AsyncMethods(AsyncCore):
    """The stock order placement methods on ``AsyncClient``, as coroutines."""

    @requires_login
    async def order_buy_market(
        self,
        symbol: str,
        quantity: Decimal | str | int,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        market_hours: str = "regular_hours",
    ) -> StockOrder:
        """Buy shares at the market price.

        The quantity may be fractional, with at most 6 decimal places. Each number is a ``Decimal``,
        a ``str`` or an ``int``, sent exactly as given, and must be greater than zero; a ``float``
        or a ``bool`` raises ``TypeError``.

        A market buy is sent as a limit order at the ask rounded up to its increment, with a 5%
        collar (``preset_percent_limit`` ``"0.05"``).

        ``time_in_force`` is ``"gfd"`` (good for the day); this method refuses ``"gtc"`` (good till
        cancelled), so a market order that hasn't filled expires at the close instead of resting and
        filling on a later day.

        ``market_hours`` picks the session the order trades in; this method accepts only
        ``"regular_hours"`` and refuses any other session before anything is sent, since the
        library sends only limit orders outside regular hours.

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Each argument is checked on its own before anything is sent. The checks that need
        Robinhood's records, the instrument's tick or the quote, run after those reads and before
        the order is sent.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            quantity: The number of shares.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gfd"`` only.
            market_hours: ``"regular_hours"`` only.

        Returns:
            The order Robinhood accepted, as a ``StockOrder``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``account_number`` isn't a ``str``, or a number is a ``float``,
                a ``bool`` or another refused type; nothing is sent.
            ValueError: The symbol is empty or holds a comma; a number isn't a finite number greater
                than zero; a choice isn't one of its accepted values; ``account_number`` isn't ASCII
                letters and digits; the quantity has more than 6 decimal places; ``market_hours``
                isn't ``"regular_hours"``; ``time_in_force`` is ``"gtc"``. Each is raised before the
                order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero, or the quote lacks a price the order needs, or its ask is zero or negative; no
                order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` gives Robinhood's status and body. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed. The recent order history is
                ``get_all_stock_orders``; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
        """
        spec = quantity_order(
            symbol, quantity, "buy", time_in_force=time_in_force, market_hours=market_hours
        )
        return await self._run(place_order(self._state, spec, account_number))

    @requires_login
    async def order_buy_fractional_by_quantity(
        self,
        symbol: str,
        quantity: Decimal | str | int,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        market_hours: str = "regular_hours",
    ) -> StockOrder:
        """Buy a fractional or whole number of shares at the market price.

        The quantity may be fractional, with at most 6 decimal places. Each number is a ``Decimal``,
        a ``str`` or an ``int``, sent exactly as given, and must be greater than zero; a ``float``
        or a ``bool`` raises ``TypeError``.

        A market buy is sent as a limit order at the ask rounded up to its increment, with a 5%
        collar (``preset_percent_limit`` ``"0.05"``).

        ``time_in_force`` is ``"gfd"`` (good for the day); this method refuses ``"gtc"`` (good till
        cancelled), so a market order that hasn't filled expires at the close instead of resting and
        filling on a later day.

        ``market_hours`` picks the session the order trades in; this method accepts only
        ``"regular_hours"`` and refuses any other session before anything is sent, since the
        library sends only limit orders outside regular hours.

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Each argument is checked on its own before anything is sent. The checks that need
        Robinhood's records, the instrument's tick or the quote, run after those reads and before
        the order is sent.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            quantity: The number of shares.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gfd"`` only.
            market_hours: ``"regular_hours"`` only.

        Returns:
            The order Robinhood accepted, as a ``StockOrder``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``account_number`` isn't a ``str``, or a number is a ``float``,
                a ``bool`` or another refused type; nothing is sent.
            ValueError: The symbol is empty or holds a comma; a number isn't a finite number greater
                than zero; a choice isn't one of its accepted values; ``account_number`` isn't ASCII
                letters and digits; the quantity has more than 6 decimal places; ``market_hours``
                isn't ``"regular_hours"``; ``time_in_force`` is ``"gtc"``. Each is raised before the
                order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero, or the quote lacks a price the order needs, or its ask is zero or negative; no
                order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` gives Robinhood's status and body. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed. The recent order history is
                ``get_all_stock_orders``; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
        """
        spec = quantity_order(
            symbol, quantity, "buy", time_in_force=time_in_force, market_hours=market_hours
        )
        return await self._run(place_order(self._state, spec, account_number))

    @requires_login
    async def order_buy_fractional_by_price(
        self,
        symbol: str,
        amount_in_dollars: Decimal | str | int,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        market_hours: str = "regular_hours",
    ) -> StockOrder:
        """Buy a dollar amount of a stock at the market price.

        The quantity is the amount divided by the ask, rounded up to 6 decimal places, so the order
        is never under the amount and is over it by at most one 0.000001-share step times the price.
        An amount under $1 is refused. Each number is a ``Decimal``, a ``str`` or an ``int``, sent
        exactly as given, and must be greater than zero; a ``float`` or a ``bool`` raises
        ``TypeError``.

        A market buy is sent as a limit order at the ask rounded up to its increment, with a 5%
        collar (``preset_percent_limit`` ``"0.05"``).

        ``time_in_force`` is ``"gfd"`` (good for the day); this method refuses ``"gtc"`` (good till
        cancelled), so a market order that hasn't filled expires at the close instead of resting and
        filling on a later day.

        ``market_hours`` picks the session the order trades in; this method accepts only
        ``"regular_hours"`` and refuses any other session before anything is sent, since the
        library sends only limit orders outside regular hours.

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Each argument is checked on its own before anything is sent. The checks that need
        Robinhood's records, the instrument's tick or the quote, run after those reads and before
        the order is sent.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            amount_in_dollars: The amount to buy, in dollars; at least $1.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gfd"`` only.
            market_hours: ``"regular_hours"`` only.

        Returns:
            The order Robinhood accepted, as a ``StockOrder``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``account_number`` isn't a ``str``, or a number is a ``float``,
                a ``bool`` or another refused type; nothing is sent.
            ValueError: The symbol is empty or holds a comma; a number isn't a finite number greater
                than zero; a choice isn't one of its accepted values; ``account_number`` isn't ASCII
                letters and digits; ``amount_in_dollars`` is under $1; ``market_hours`` isn't
                ``"regular_hours"``; ``time_in_force`` is ``"gtc"``. Each is raised before the order
                is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero, or the quote lacks a price the order needs, or its ask is zero or negative; no
                order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` gives Robinhood's status and body. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed. The recent order history is
                ``get_all_stock_orders``; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
        """
        spec = dollar_order(
            symbol, amount_in_dollars, "buy", time_in_force=time_in_force, market_hours=market_hours
        )
        return await self._run(place_order(self._state, spec, account_number))

    @requires_login
    async def order_buy_limit(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-2, A-4)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        limit_price: Decimal | str | int,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        market_hours: str = "regular_hours",
    ) -> StockOrder:
        """Buy shares at a limit price or better.

        The quantity is a whole number of shares, written with or without decimals (``"10.000"`` is
        whole). Each number is a ``Decimal``, a ``str`` or an ``int``, sent exactly as given, and
        must be greater than zero; a ``float`` or a ``bool`` raises ``TypeError``.

        A price below $1 takes at most 4 decimal places and a price from $1 up at most 2; when the
        instrument has a ``min_tick_size``, a price is also a whole multiple of it. A price off its
        increment is refused with ``ValueError`` and never rounded.

        A ``None`` price raises ``TypeError``; only ``order`` reads a ``None`` price as none given.

        ``time_in_force`` is ``"gfd"`` (good for the day), the default, or ``"gtc"`` (good till
        cancelled). With ``"gfd"`` an order that hasn't filled expires at the close; pass ``"gtc"``
        to keep it open.

        ``market_hours`` picks the session the order trades in: ``"regular_hours"``,
        ``"extended_hours"`` or ``"all_day_hours"``, each accepted here, since a limit order trades
        in every session.

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Each argument is checked on its own before anything is sent. The checks that need
        Robinhood's records, the instrument's tick or the quote, run after those reads and before
        the order is sent.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            quantity: The number of shares.
            limit_price: The limit price.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gfd"`` or ``"gtc"``.
            market_hours: ``"regular_hours"``, ``"extended_hours"`` or ``"all_day_hours"``.

        Returns:
            The order Robinhood accepted, as a ``StockOrder``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``account_number`` isn't a ``str``, or a number is ``None``, a
                ``float``, a ``bool`` or another refused type; nothing is sent.
            ValueError: The symbol is empty or holds a comma; a number isn't a finite number greater
                than zero; a choice isn't one of its accepted values; ``account_number`` isn't ASCII
                letters and digits; the quantity is fractional; a price is off its increment or the
                instrument's tick. Each is raised before the order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero, or the quote lacks a price the order needs; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` gives Robinhood's status and body. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed. The recent order history is
                ``get_all_stock_orders``; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
        """
        spec = quantity_order(
            symbol,
            quantity,
            "buy",
            limit_price=limit_price,
            time_in_force=time_in_force,
            market_hours=market_hours,
            named_kind="limit",
        )
        return await self._run(place_order(self._state, spec, account_number))

    @requires_login
    async def order_buy_stop_loss(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-2, A-4)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        stop_price: Decimal | str | int,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        market_hours: str = "regular_hours",
    ) -> StockOrder:
        """Buy shares at the market price once the price rises to a stop price.

        The quantity is a whole number of shares, written with or without decimals (``"10.000"`` is
        whole). Each number is a ``Decimal``, a ``str`` or an ``int``, sent exactly as given, and
        must be greater than zero; a ``float`` or a ``bool`` raises ``TypeError``.

        A price below $1 takes at most 4 decimal places and a price from $1 up at most 2; when the
        instrument has a ``min_tick_size``, a price is also a whole multiple of it. A price off its
        increment is refused with ``ValueError`` and never rounded.

        A ``None`` price raises ``TypeError``; only ``order`` reads a ``None`` price as none given.

        ``time_in_force`` is ``"gfd"`` (good for the day), the default, or ``"gtc"`` (good till
        cancelled). With ``"gfd"`` an order that hasn't filled expires at the close, so a
        protective stop must pass ``"gtc"`` to stay in place.

        ``market_hours`` picks the session the order trades in; this method accepts only
        ``"regular_hours"`` and refuses any other session before anything is sent, since the
        library sends only limit orders outside regular hours.

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Each argument is checked on its own before anything is sent. The checks that need
        Robinhood's records, the instrument's tick or the quote, run after those reads and before
        the order is sent.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            quantity: The number of shares.
            stop_price: The stop price that triggers the order.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gfd"`` or ``"gtc"``.
            market_hours: ``"regular_hours"`` only.

        Returns:
            The order Robinhood accepted, as a ``StockOrder``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``account_number`` isn't a ``str``, or a number is ``None``, a
                ``float``, a ``bool`` or another refused type; nothing is sent.
            ValueError: The symbol is empty or holds a comma; a number isn't a finite number greater
                than zero; a choice isn't one of its accepted values; ``account_number`` isn't ASCII
                letters and digits; the quantity is fractional; a price is off its increment or the
                instrument's tick; ``market_hours`` isn't ``"regular_hours"``. Each is raised before
                the order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero, or the quote lacks a price the order needs; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` gives Robinhood's status and body. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed. The recent order history is
                ``get_all_stock_orders``; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
        """
        spec = quantity_order(
            symbol,
            quantity,
            "buy",
            stop_price=stop_price,
            time_in_force=time_in_force,
            market_hours=market_hours,
            named_kind="stop_loss",
        )
        return await self._run(place_order(self._state, spec, account_number))

    @requires_login
    async def order_buy_stop_limit(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-2, A-4)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        limit_price: Decimal | str | int,
        stop_price: Decimal | str | int,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        market_hours: str = "regular_hours",
    ) -> StockOrder:
        """Buy shares at a limit price once the price rises to a stop price.

        The quantity is a whole number of shares, written with or without decimals (``"10.000"`` is
        whole). Each number is a ``Decimal``, a ``str`` or an ``int``, sent exactly as given, and
        must be greater than zero; a ``float`` or a ``bool`` raises ``TypeError``.

        A price below $1 takes at most 4 decimal places and a price from $1 up at most 2; when the
        instrument has a ``min_tick_size``, a price is also a whole multiple of it. A price off its
        increment is refused with ``ValueError`` and never rounded.

        A ``None`` price raises ``TypeError``; only ``order`` reads a ``None`` price as none given.

        ``time_in_force`` is ``"gfd"`` (good for the day), the default, or ``"gtc"`` (good till
        cancelled). With ``"gfd"`` an order that hasn't filled expires at the close, so a
        protective stop must pass ``"gtc"`` to stay in place.

        ``market_hours`` picks the session the order trades in; this method accepts only
        ``"regular_hours"`` and refuses any other session before anything is sent, since the
        library sends only limit orders outside regular hours.

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Each argument is checked on its own before anything is sent. The checks that need
        Robinhood's records, the instrument's tick or the quote, run after those reads and before
        the order is sent.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            quantity: The number of shares.
            limit_price: The limit price.
            stop_price: The stop price that triggers the order.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gfd"`` or ``"gtc"``.
            market_hours: ``"regular_hours"`` only.

        Returns:
            The order Robinhood accepted, as a ``StockOrder``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``account_number`` isn't a ``str``, or a number is ``None``, a
                ``float``, a ``bool`` or another refused type; nothing is sent.
            ValueError: The symbol is empty or holds a comma; a number isn't a finite number greater
                than zero; a choice isn't one of its accepted values; ``account_number`` isn't ASCII
                letters and digits; the quantity is fractional; a price is off its increment or the
                instrument's tick; ``market_hours`` isn't ``"regular_hours"``. Each is raised before
                the order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero, or the quote lacks a price the order needs; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` gives Robinhood's status and body. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed. The recent order history is
                ``get_all_stock_orders``; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
        """
        spec = quantity_order(
            symbol,
            quantity,
            "buy",
            limit_price=limit_price,
            stop_price=stop_price,
            time_in_force=time_in_force,
            market_hours=market_hours,
            named_kind="stop_limit",
        )
        return await self._run(place_order(self._state, spec, account_number))

    @requires_login
    async def order_buy_trailing_stop(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-2, A-4)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        trail_amount: Decimal | str | int,
        *,
        trail_type: str = "percentage",
        account_number: str | None = None,
        time_in_force: str = "gfd",
        market_hours: str = "regular_hours",
    ) -> StockOrder:
        """Buy shares with a stop price that trails the price.

        The quantity is a whole number of shares, written with or without decimals (``"10.000"`` is
        whole). Each number is a ``Decimal``, a ``str`` or an ``int``, sent exactly as given, and
        must be greater than zero; a ``float`` or a ``bool`` raises ``TypeError``.

        The stop price is computed from the last regular-hours trade price: less the trail for a
        sell, plus the trail for a buy. It is rounded toward the market to its increment, up for a
        sell and down for a buy, so the trail is never wider than asked. A buy's limit price is its
        stop price times 1.05, rounded up. The trail is sent as written. The order is refused when
        the last trade price isn't above zero, when a sell's stop price would be at or below zero,
        and when the rounded stop price isn't below the last trade price for a sell or above it for
        a buy, as a trail under one increment can make it.

        ``trail_type`` is ``"percentage"``, for a trail of ``trail_amount`` percent of the price, or
        ``"amount"``, for a trail of ``trail_amount`` dollars.

        ``time_in_force`` is ``"gfd"`` (good for the day), the default, or ``"gtc"`` (good till
        cancelled). With ``"gfd"`` an order that hasn't filled expires at the close, so a
        protective stop must pass ``"gtc"`` to stay in place.

        ``market_hours`` picks the session the order trades in; this method accepts only
        ``"regular_hours"`` and refuses any other session before anything is sent, since the
        library sends only limit orders outside regular hours.

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Each argument is checked on its own before anything is sent. The checks that need
        Robinhood's records, the instrument's tick or the quote, run after those reads and before
        the order is sent.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            quantity: The number of shares.
            trail_amount: The trail: dollars, or a percentage of the price, by ``trail_type``.
            trail_type: ``"percentage"`` or ``"amount"``.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gfd"`` or ``"gtc"``.
            market_hours: ``"regular_hours"`` only.

        Returns:
            The order Robinhood accepted, as a ``StockOrder``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``account_number`` isn't a ``str``, or a number is ``None``, a
                ``float``, a ``bool`` or another refused type; nothing is sent.
            ValueError: The symbol is empty or holds a comma; a number isn't a finite number greater
                than zero; a choice isn't one of its accepted values; ``account_number`` isn't ASCII
                letters and digits; the quantity is fractional; ``market_hours`` isn't
                ``"regular_hours"``; the rounded stop price isn't above the last trade price. Each
                is raised before the order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero, or the quote lacks a price the order needs, or its last trade price isn't
                above zero; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` gives Robinhood's status and body. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed. The recent order history is
                ``get_all_stock_orders``; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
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
        return await self._run(place_order(self._state, spec, account_number))

    @requires_login
    async def order_sell_market(
        self,
        symbol: str,
        quantity: Decimal | str | int,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        market_hours: str = "regular_hours",
    ) -> StockOrder:
        """Sell shares at the market price.

        The quantity may be fractional, with at most 6 decimal places. Each number is a ``Decimal``,
        a ``str`` or an ``int``, sent exactly as given, and must be greater than zero; a ``float``
        or a ``bool`` raises ``TypeError``.

        ``time_in_force`` is ``"gfd"`` (good for the day); this method refuses ``"gtc"`` (good till
        cancelled), so a market order that hasn't filled expires at the close instead of resting and
        filling on a later day.

        ``market_hours`` picks the session the order trades in; this method accepts only
        ``"regular_hours"`` and refuses any other session before anything is sent, since the
        library sends only limit orders outside regular hours.

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Each argument is checked on its own before anything is sent. The checks that need
        Robinhood's records, the instrument's tick or the quote, run after those reads and before
        the order is sent.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            quantity: The number of shares.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gfd"`` only.
            market_hours: ``"regular_hours"`` only.

        Returns:
            The order Robinhood accepted, as a ``StockOrder``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``account_number`` isn't a ``str``, or a number is a ``float``,
                a ``bool`` or another refused type; nothing is sent.
            ValueError: The symbol is empty or holds a comma; a number isn't a finite number greater
                than zero; a choice isn't one of its accepted values; ``account_number`` isn't ASCII
                letters and digits; the quantity has more than 6 decimal places; ``market_hours``
                isn't ``"regular_hours"``; ``time_in_force`` is ``"gtc"``. Each is raised before the
                order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero, or the quote lacks a price the order needs; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` gives Robinhood's status and body. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed. The recent order history is
                ``get_all_stock_orders``; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
        """
        spec = quantity_order(
            symbol, quantity, "sell", time_in_force=time_in_force, market_hours=market_hours
        )
        return await self._run(place_order(self._state, spec, account_number))

    @requires_login
    async def order_sell_fractional_by_quantity(
        self,
        symbol: str,
        quantity: Decimal | str | int,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        market_hours: str = "regular_hours",
    ) -> StockOrder:
        """Sell a fractional or whole number of shares at the market price.

        The quantity may be fractional, with at most 6 decimal places. Each number is a ``Decimal``,
        a ``str`` or an ``int``, sent exactly as given, and must be greater than zero; a ``float``
        or a ``bool`` raises ``TypeError``.

        ``time_in_force`` is ``"gfd"`` (good for the day); this method refuses ``"gtc"`` (good till
        cancelled), so a market order that hasn't filled expires at the close instead of resting and
        filling on a later day.

        ``market_hours`` picks the session the order trades in; this method accepts only
        ``"regular_hours"`` and refuses any other session before anything is sent, since the
        library sends only limit orders outside regular hours.

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Each argument is checked on its own before anything is sent. The checks that need
        Robinhood's records, the instrument's tick or the quote, run after those reads and before
        the order is sent.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            quantity: The number of shares.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gfd"`` only.
            market_hours: ``"regular_hours"`` only.

        Returns:
            The order Robinhood accepted, as a ``StockOrder``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``account_number`` isn't a ``str``, or a number is a ``float``,
                a ``bool`` or another refused type; nothing is sent.
            ValueError: The symbol is empty or holds a comma; a number isn't a finite number greater
                than zero; a choice isn't one of its accepted values; ``account_number`` isn't ASCII
                letters and digits; the quantity has more than 6 decimal places; ``market_hours``
                isn't ``"regular_hours"``; ``time_in_force`` is ``"gtc"``. Each is raised before the
                order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero, or the quote lacks a price the order needs; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` gives Robinhood's status and body. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed. The recent order history is
                ``get_all_stock_orders``; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
        """
        spec = quantity_order(
            symbol, quantity, "sell", time_in_force=time_in_force, market_hours=market_hours
        )
        return await self._run(place_order(self._state, spec, account_number))

    @requires_login
    async def order_sell_fractional_by_price(
        self,
        symbol: str,
        amount_in_dollars: Decimal | str | int,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        market_hours: str = "regular_hours",
    ) -> StockOrder:
        """Sell a dollar amount of a stock at the market price.

        The quantity is the amount divided by the bid, rounded up to 6 decimal places, so the order
        is never under the amount and is over it by at most one 0.000001-share step times the price.
        An amount under $1 is refused. The rounded-up quantity can exceed the shares held, in which
        case Robinhood refuses the order. Each number is a ``Decimal``, a ``str`` or an ``int``,
        sent exactly as given, and must be greater than zero; a ``float`` or a ``bool`` raises
        ``TypeError``.

        ``time_in_force`` is ``"gfd"`` (good for the day); this method refuses ``"gtc"`` (good till
        cancelled), so a market order that hasn't filled expires at the close instead of resting and
        filling on a later day.

        ``market_hours`` picks the session the order trades in; this method accepts only
        ``"regular_hours"`` and refuses any other session before anything is sent, since the
        library sends only limit orders outside regular hours.

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Each argument is checked on its own before anything is sent. The checks that need
        Robinhood's records, the instrument's tick or the quote, run after those reads and before
        the order is sent.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            amount_in_dollars: The amount to sell, in dollars; at least $1.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gfd"`` only.
            market_hours: ``"regular_hours"`` only.

        Returns:
            The order Robinhood accepted, as a ``StockOrder``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``account_number`` isn't a ``str``, or a number is a ``float``,
                a ``bool`` or another refused type; nothing is sent.
            ValueError: The symbol is empty or holds a comma; a number isn't a finite number greater
                than zero; a choice isn't one of its accepted values; ``account_number`` isn't ASCII
                letters and digits; ``amount_in_dollars`` is under $1; ``market_hours`` isn't
                ``"regular_hours"``; ``time_in_force`` is ``"gtc"``. Each is raised before the order
                is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero, or the quote lacks a price the order needs, or its bid is zero or negative; no
                order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` gives Robinhood's status and body. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed. The recent order history is
                ``get_all_stock_orders``; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
        """
        spec = dollar_order(
            symbol,
            amount_in_dollars,
            "sell",
            time_in_force=time_in_force,
            market_hours=market_hours,
        )
        return await self._run(place_order(self._state, spec, account_number))

    @requires_login
    async def order_sell_limit(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-2, A-4)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        limit_price: Decimal | str | int,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        market_hours: str = "regular_hours",
    ) -> StockOrder:
        """Sell shares at a limit price or better.

        The quantity is a whole number of shares, written with or without decimals (``"10.000"`` is
        whole). Each number is a ``Decimal``, a ``str`` or an ``int``, sent exactly as given, and
        must be greater than zero; a ``float`` or a ``bool`` raises ``TypeError``.

        A price below $1 takes at most 4 decimal places and a price from $1 up at most 2; when the
        instrument has a ``min_tick_size``, a price is also a whole multiple of it. A price off its
        increment is refused with ``ValueError`` and never rounded.

        A ``None`` price raises ``TypeError``; only ``order`` reads a ``None`` price as none given.

        ``time_in_force`` is ``"gfd"`` (good for the day), the default, or ``"gtc"`` (good till
        cancelled). With ``"gfd"`` an order that hasn't filled expires at the close; pass ``"gtc"``
        to keep it open.

        ``market_hours`` picks the session the order trades in: ``"regular_hours"``,
        ``"extended_hours"`` or ``"all_day_hours"``, each accepted here, since a limit order trades
        in every session.

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Each argument is checked on its own before anything is sent. The checks that need
        Robinhood's records, the instrument's tick or the quote, run after those reads and before
        the order is sent.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            quantity: The number of shares.
            limit_price: The limit price.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gfd"`` or ``"gtc"``.
            market_hours: ``"regular_hours"``, ``"extended_hours"`` or ``"all_day_hours"``.

        Returns:
            The order Robinhood accepted, as a ``StockOrder``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``account_number`` isn't a ``str``, or a number is ``None``, a
                ``float``, a ``bool`` or another refused type; nothing is sent.
            ValueError: The symbol is empty or holds a comma; a number isn't a finite number greater
                than zero; a choice isn't one of its accepted values; ``account_number`` isn't ASCII
                letters and digits; the quantity is fractional; a price is off its increment or the
                instrument's tick. Each is raised before the order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero, or the quote lacks a price the order needs; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` gives Robinhood's status and body. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed. The recent order history is
                ``get_all_stock_orders``; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
        """
        spec = quantity_order(
            symbol,
            quantity,
            "sell",
            limit_price=limit_price,
            time_in_force=time_in_force,
            market_hours=market_hours,
            named_kind="limit",
        )
        return await self._run(place_order(self._state, spec, account_number))

    @requires_login
    async def order_sell_stop_loss(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-2, A-4)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        stop_price: Decimal | str | int,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        market_hours: str = "regular_hours",
    ) -> StockOrder:
        """Sell shares at the market price once the price falls to a stop price.

        The quantity is a whole number of shares, written with or without decimals (``"10.000"`` is
        whole). Each number is a ``Decimal``, a ``str`` or an ``int``, sent exactly as given, and
        must be greater than zero; a ``float`` or a ``bool`` raises ``TypeError``.

        A price below $1 takes at most 4 decimal places and a price from $1 up at most 2; when the
        instrument has a ``min_tick_size``, a price is also a whole multiple of it. A price off its
        increment is refused with ``ValueError`` and never rounded.

        A ``None`` price raises ``TypeError``; only ``order`` reads a ``None`` price as none given.

        ``time_in_force`` is ``"gfd"`` (good for the day), the default, or ``"gtc"`` (good till
        cancelled). With ``"gfd"`` an order that hasn't filled expires at the close, so a
        protective stop must pass ``"gtc"`` to stay in place.

        ``market_hours`` picks the session the order trades in; this method accepts only
        ``"regular_hours"`` and refuses any other session before anything is sent, since the
        library sends only limit orders outside regular hours.

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Each argument is checked on its own before anything is sent. The checks that need
        Robinhood's records, the instrument's tick or the quote, run after those reads and before
        the order is sent.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            quantity: The number of shares.
            stop_price: The stop price that triggers the order.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gfd"`` or ``"gtc"``.
            market_hours: ``"regular_hours"`` only.

        Returns:
            The order Robinhood accepted, as a ``StockOrder``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``account_number`` isn't a ``str``, or a number is ``None``, a
                ``float``, a ``bool`` or another refused type; nothing is sent.
            ValueError: The symbol is empty or holds a comma; a number isn't a finite number greater
                than zero; a choice isn't one of its accepted values; ``account_number`` isn't ASCII
                letters and digits; the quantity is fractional; a price is off its increment or the
                instrument's tick; ``market_hours`` isn't ``"regular_hours"``. Each is raised before
                the order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero, or the quote lacks a price the order needs; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` gives Robinhood's status and body. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed. The recent order history is
                ``get_all_stock_orders``; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
        """
        spec = quantity_order(
            symbol,
            quantity,
            "sell",
            stop_price=stop_price,
            time_in_force=time_in_force,
            market_hours=market_hours,
            named_kind="stop_loss",
        )
        return await self._run(place_order(self._state, spec, account_number))

    @requires_login
    async def order_sell_stop_limit(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-2, A-4)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        limit_price: Decimal | str | int,
        stop_price: Decimal | str | int,
        *,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        market_hours: str = "regular_hours",
    ) -> StockOrder:
        """Sell shares at a limit price once the price falls to a stop price.

        The quantity is a whole number of shares, written with or without decimals (``"10.000"`` is
        whole). Each number is a ``Decimal``, a ``str`` or an ``int``, sent exactly as given, and
        must be greater than zero; a ``float`` or a ``bool`` raises ``TypeError``.

        A price below $1 takes at most 4 decimal places and a price from $1 up at most 2; when the
        instrument has a ``min_tick_size``, a price is also a whole multiple of it. A price off its
        increment is refused with ``ValueError`` and never rounded.

        A ``None`` price raises ``TypeError``; only ``order`` reads a ``None`` price as none given.

        ``time_in_force`` is ``"gfd"`` (good for the day), the default, or ``"gtc"`` (good till
        cancelled). With ``"gfd"`` an order that hasn't filled expires at the close, so a
        protective stop must pass ``"gtc"`` to stay in place.

        ``market_hours`` picks the session the order trades in; this method accepts only
        ``"regular_hours"`` and refuses any other session before anything is sent, since the
        library sends only limit orders outside regular hours.

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Each argument is checked on its own before anything is sent. The checks that need
        Robinhood's records, the instrument's tick or the quote, run after those reads and before
        the order is sent.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            quantity: The number of shares.
            limit_price: The limit price.
            stop_price: The stop price that triggers the order.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gfd"`` or ``"gtc"``.
            market_hours: ``"regular_hours"`` only.

        Returns:
            The order Robinhood accepted, as a ``StockOrder``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``account_number`` isn't a ``str``, or a number is ``None``, a
                ``float``, a ``bool`` or another refused type; nothing is sent.
            ValueError: The symbol is empty or holds a comma; a number isn't a finite number greater
                than zero; a choice isn't one of its accepted values; ``account_number`` isn't ASCII
                letters and digits; the quantity is fractional; a price is off its increment or the
                instrument's tick; ``market_hours`` isn't ``"regular_hours"``. Each is raised before
                the order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero, or the quote lacks a price the order needs; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` gives Robinhood's status and body. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed. The recent order history is
                ``get_all_stock_orders``; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
        """
        spec = quantity_order(
            symbol,
            quantity,
            "sell",
            limit_price=limit_price,
            stop_price=stop_price,
            time_in_force=time_in_force,
            market_hours=market_hours,
            named_kind="stop_limit",
        )
        return await self._run(place_order(self._state, spec, account_number))

    @requires_login
    async def order_sell_trailing_stop(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-2, A-4)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        trail_amount: Decimal | str | int,
        *,
        trail_type: str = "percentage",
        account_number: str | None = None,
        time_in_force: str = "gfd",
        market_hours: str = "regular_hours",
    ) -> StockOrder:
        """Sell shares with a stop price that trails the price.

        The quantity is a whole number of shares, written with or without decimals (``"10.000"`` is
        whole). Each number is a ``Decimal``, a ``str`` or an ``int``, sent exactly as given, and
        must be greater than zero; a ``float`` or a ``bool`` raises ``TypeError``.

        The stop price is computed from the last regular-hours trade price: less the trail for a
        sell, plus the trail for a buy. It is rounded toward the market to its increment, up for a
        sell and down for a buy, so the trail is never wider than asked. A buy's limit price is its
        stop price times 1.05, rounded up. The trail is sent as written. The order is refused when
        the last trade price isn't above zero, when a sell's stop price would be at or below zero,
        and when the rounded stop price isn't below the last trade price for a sell or above it for
        a buy, as a trail under one increment can make it.

        ``trail_type`` is ``"percentage"``, for a trail of ``trail_amount`` percent of the price, or
        ``"amount"``, for a trail of ``trail_amount`` dollars.

        ``time_in_force`` is ``"gfd"`` (good for the day), the default, or ``"gtc"`` (good till
        cancelled). With ``"gfd"`` an order that hasn't filled expires at the close, so a
        protective stop must pass ``"gtc"`` to stay in place.

        ``market_hours`` picks the session the order trades in; this method accepts only
        ``"regular_hours"`` and refuses any other session before anything is sent, since the
        library sends only limit orders outside regular hours.

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Each argument is checked on its own before anything is sent. The checks that need
        Robinhood's records, the instrument's tick or the quote, run after those reads and before
        the order is sent.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            quantity: The number of shares.
            trail_amount: The trail: dollars, or a percentage of the price, by ``trail_type``.
            trail_type: ``"percentage"`` or ``"amount"``.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gfd"`` or ``"gtc"``.
            market_hours: ``"regular_hours"`` only.

        Returns:
            The order Robinhood accepted, as a ``StockOrder``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``account_number`` isn't a ``str``, or a number is ``None``, a
                ``float``, a ``bool`` or another refused type; nothing is sent.
            ValueError: The symbol is empty or holds a comma; a number isn't a finite number greater
                than zero; a choice isn't one of its accepted values; ``account_number`` isn't ASCII
                letters and digits; the quantity is fractional; ``market_hours`` isn't
                ``"regular_hours"``; the stop price would be at or below zero; the rounded stop
                price isn't below the last trade price. Each is raised before the order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero, or the quote lacks a price the order needs, or its last trade price isn't
                above zero; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` gives Robinhood's status and body. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed. The recent order history is
                ``get_all_stock_orders``; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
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
        return await self._run(place_order(self._state, spec, account_number))

    @requires_login
    async def order_trailing_stop(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-2, A-4)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        side: str,
        trail_amount: Decimal | str | int,
        *,
        trail_type: str = "percentage",
        account_number: str | None = None,
        time_in_force: str = "gfd",
        market_hours: str = "regular_hours",
    ) -> StockOrder:
        """Buy or sell shares with a stop price that trails the price.

        The quantity is a whole number of shares, written with or without decimals (``"10.000"`` is
        whole). Each number is a ``Decimal``, a ``str`` or an ``int``, sent exactly as given, and
        must be greater than zero; a ``float`` or a ``bool`` raises ``TypeError``.

        The stop price is computed from the last regular-hours trade price: less the trail for a
        sell, plus the trail for a buy. It is rounded toward the market to its increment, up for a
        sell and down for a buy, so the trail is never wider than asked. A buy's limit price is its
        stop price times 1.05, rounded up. The trail is sent as written. The order is refused when
        the last trade price isn't above zero, when a sell's stop price would be at or below zero,
        and when the rounded stop price isn't below the last trade price for a sell or above it for
        a buy, as a trail under one increment can make it.

        ``side`` is ``"buy"`` or ``"sell"``.

        ``trail_type`` is ``"percentage"``, for a trail of ``trail_amount`` percent of the price, or
        ``"amount"``, for a trail of ``trail_amount`` dollars.

        ``time_in_force`` is ``"gfd"`` (good for the day), the default, or ``"gtc"`` (good till
        cancelled). With ``"gfd"`` an order that hasn't filled expires at the close, so a
        protective stop must pass ``"gtc"`` to stay in place.

        ``market_hours`` picks the session the order trades in; this method accepts only
        ``"regular_hours"`` and refuses any other session before anything is sent, since the
        library sends only limit orders outside regular hours.

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Each argument is checked on its own before anything is sent. The checks that need
        Robinhood's records, the instrument's tick or the quote, run after those reads and before
        the order is sent.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            quantity: The number of shares.
            side: ``"buy"`` or ``"sell"``.
            trail_amount: The trail: dollars, or a percentage of the price, by ``trail_type``.
            trail_type: ``"percentage"`` or ``"amount"``.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gfd"`` or ``"gtc"``.
            market_hours: ``"regular_hours"`` only.

        Returns:
            The order Robinhood accepted, as a ``StockOrder``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``account_number`` isn't a ``str``, or a number is ``None``, a
                ``float``, a ``bool`` or another refused type; nothing is sent.
            ValueError: The symbol is empty or holds a comma; a number isn't a finite number greater
                than zero; a choice isn't one of its accepted values; ``account_number`` isn't ASCII
                letters and digits; the quantity is fractional; ``market_hours`` isn't
                ``"regular_hours"``; a sell's stop price would be at or below zero; the rounded stop
                price isn't below the last trade price for a sell or above it for a buy. Each is
                raised before the order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero, or the quote lacks a price the order needs, or its last trade price isn't
                above zero; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` gives Robinhood's status and body. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed. The recent order history is
                ``get_all_stock_orders``; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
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
        return await self._run(place_order(self._state, spec, account_number))

    @requires_login
    async def order(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-2, A-4)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        side: str,
        *,
        limit_price: Decimal | str | int | None = None,
        stop_price: Decimal | str | int | None = None,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        market_hours: str = "regular_hours",
    ) -> StockOrder:
        """Place a stock order of the kind the prices given describe.

        The kind follows from the prices given: neither, a market order; ``limit_price`` alone, a
        limit order; ``stop_price`` alone, a stop-loss order; both, a stop-limit order.

        The quantity may be fractional, with at most 6 decimal places, only on a market order in
        regular hours; every other kind takes whole shares. Each number is a ``Decimal``, a ``str``
        or an ``int``, sent exactly as given, and must be greater than zero; a ``float`` or a
        ``bool`` raises ``TypeError``.

        A market buy is sent as a limit order at the ask rounded up to its increment, with a 5%
        collar (``preset_percent_limit`` ``"0.05"``).

        A price below $1 takes at most 4 decimal places and a price from $1 up at most 2; when the
        instrument has a ``min_tick_size``, a price is also a whole multiple of it. A price off its
        increment is refused with ``ValueError`` and never rounded.

        ``side`` is ``"buy"`` or ``"sell"``.

        ``time_in_force`` is ``"gfd"`` (good for the day), the default, or ``"gtc"`` (good till
        cancelled). With ``"gfd"`` an order that hasn't filled expires at the close, so a
        protective stop must pass ``"gtc"`` to stay in place. ``"gtc"`` is refused for a market
        order, buy or sell, so one can't rest and fill on a later day.

        ``market_hours`` picks the session the order trades in. This method accepts
        ``"regular_hours"``, ``"extended_hours"`` or ``"all_day_hours"`` for a limit order; for any
        other kind it accepts only ``"regular_hours"`` and refuses any other session before anything
        is sent, since the library sends only limit orders outside regular hours.

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        Each argument is checked on its own before anything is sent. The checks that need
        Robinhood's records, the instrument's tick or the quote, run after those reads and before
        the order is sent.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            quantity: The number of shares.
            side: ``"buy"`` or ``"sell"``.
            limit_price: The limit price, or ``None``.
            stop_price: The stop price that triggers the order, or ``None``.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gfd"`` or ``"gtc"``.
            market_hours: ``"regular_hours"``, ``"extended_hours"`` or ``"all_day_hours"``.

        Returns:
            The order Robinhood accepted, as a ``StockOrder``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``account_number`` isn't a ``str``, or a number is a ``float``,
                a ``bool`` or another refused type; nothing is sent.
            ValueError: The symbol is empty or holds a comma; a number isn't a finite number greater
                than zero; a choice isn't one of its accepted values; ``account_number`` isn't ASCII
                letters and digits; the quantity is fractional on any kind but a market order, or
                has more than 6 decimal places; a price is off its increment or the instrument's
                tick; ``time_in_force`` is ``"gtc"`` on a market order; the order isn't a limit
                order and ``market_hours`` isn't ``"regular_hours"``. Each is raised before the
                order is sent.
            DefaultAccountError: Without ``account_number``, the listing marks none or several
                accounts as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero, or the quote lacks a price the order needs, or its ask is zero or negative on
                a market buy; no order is sent.
            RequestFailedError: A request failed, the order's one POST included:
                ``RequestRefusedError`` gives Robinhood's status and body. A failure of the POST
                after it was sent, such as a 5xx, a read or write timeout or a dropped connection,
                carries the note "The order may have been placed, so read the open orders and the
                recent order history before placing it again." in ``__notes__``; a 4xx refusal and a
                POST never sent, such as a refused connection, carry none. A success reply to the
                POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``, its message
                ending with the same advice. Only a 401 resends the POST, once, with the same body
                and ``ref_id``, after the session is renewed. The recent order history is
                ``get_all_stock_orders``; an order that filled is no longer open, so the open orders
                alone won't show it.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
        """
        spec = quantity_order(
            symbol,
            quantity,
            side,
            limit_price=limit_price,
            stop_price=stop_price,
            time_in_force=time_in_force,
            market_hours=market_hours,
        )
        return await self._run(place_order(self._state, spec, account_number))
