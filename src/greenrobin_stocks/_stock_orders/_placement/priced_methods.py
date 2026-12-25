"""The limit, stop-loss and stop-limit stock order methods on ``Client`` and ``AsyncClient``.

Each method checks its arguments, ``ref_id`` included, before any routine exists, so a refusal sends
nothing. The mixins hold nothing else, so the clients' member check finds no helper to clash with.
"""

from decimal import Decimal

from greenrobin_stocks._core import AsyncCore, SyncCore, requires_login
from greenrobin_stocks._orders.ids import check_ref_id
from greenrobin_stocks._stock_orders._history import StockOrder
from greenrobin_stocks._stock_orders._placement.checks import quantity_order
from greenrobin_stocks._stock_orders._placement.pipeline import place_order


class SyncMethods(SyncCore):
    """The limit, stop-loss and stop-limit order methods on ``Client``."""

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
        ref_id: str | None = None,
    ) -> StockOrder:
        """Buy shares at a limit price or better.

        The quantity is a whole number of shares; ``"10.000"`` counts as whole. Each number must be
        greater than zero; it is sent exactly as given.

        A price below $1 takes at most 4 decimal places and a price from $1 up at most 2; when the
        instrument has a ``min_tick_size``, a price is also a whole multiple of it. A price off its
        increment is refused with ``ValueError`` and never rounded.

        With ``"gfd"`` an order that hasn't filled expires at the close; pass ``"gtc"`` to keep it
        open.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            quantity: The number of shares.
            limit_price: The limit price.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gfd"`` (good for the day) or ``"gtc"`` (good till cancelled).
            market_hours: ``"regular_hours"``, ``"extended_hours"`` or ``"all_day_hours"``.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens, as
                ``str(uuid.uuid4())`` writes it, sent as given; ``None`` sends a fresh one. An error
                after which the order may have been placed holds it as ``ref_id`` and in its note or
                message.

        Returns:
            The order Robinhood accepted.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``float`` or ``bool`` number;
                nothing is sent.
            ValueError: An argument's value is invalid, such as a fractional quantity or a price off
                its increment or the instrument's tick; no order is sent. ``account_number`` isn't
                one of the listed accounts, or matches two of them only when letter case is ignored;
                no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero; no order is sent.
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
            UnreadableFieldError: A read before the order's POST answered with a value that can't be
                read, such as an account with no URL or no number; no order is sent.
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
        return self._run(
            place_order(self._state, spec, account_number, ref_id=check_ref_id(ref_id))
        )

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
        ref_id: str | None = None,
    ) -> StockOrder:
        """Buy shares at the market price once the price rises to a stop price.

        The quantity is a whole number of shares; ``"10.000"`` counts as whole. Each number must be
        greater than zero; it is sent exactly as given.

        A price below $1 takes at most 4 decimal places and a price from $1 up at most 2; when the
        instrument has a ``min_tick_size``, a price is also a whole multiple of it. A price off its
        increment is refused with ``ValueError`` and never rounded.

        With ``"gfd"`` an order that hasn't filled expires at the close, so a protective stop must
        pass ``"gtc"`` to stay in place.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            quantity: The number of shares.
            stop_price: The stop price that triggers the order.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gfd"`` (good for the day) or ``"gtc"`` (good till cancelled).
            market_hours: ``"regular_hours"`` only; outside regular hours, place a limit order.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens, as
                ``str(uuid.uuid4())`` writes it, sent as given; ``None`` sends a fresh one. An error
                after which the order may have been placed holds it as ``ref_id`` and in its note or
                message.

        Returns:
            The order Robinhood accepted.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``float`` or ``bool`` number;
                nothing is sent.
            ValueError: An argument's value is invalid, such as a fractional quantity or a price off
                its increment or the instrument's tick; no order is sent. ``account_number`` isn't
                one of the listed accounts, or matches two of them only when letter case is ignored;
                no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero; no order is sent.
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
            UnreadableFieldError: A read before the order's POST answered with a value that can't be
                read, such as an account with no URL or no number; no order is sent.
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
        return self._run(
            place_order(self._state, spec, account_number, ref_id=check_ref_id(ref_id))
        )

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
        ref_id: str | None = None,
    ) -> StockOrder:
        """Buy shares at a limit price once the price rises to a stop price.

        The quantity is a whole number of shares; ``"10.000"`` counts as whole. Each number must be
        greater than zero; it is sent exactly as given.

        A price below $1 takes at most 4 decimal places and a price from $1 up at most 2; when the
        instrument has a ``min_tick_size``, a price is also a whole multiple of it. A price off its
        increment is refused with ``ValueError`` and never rounded.

        With ``"gfd"`` an order that hasn't filled expires at the close, so a protective stop must
        pass ``"gtc"`` to stay in place.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            quantity: The number of shares.
            limit_price: The limit price.
            stop_price: The stop price that triggers the order.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gfd"`` (good for the day) or ``"gtc"`` (good till cancelled).
            market_hours: ``"regular_hours"`` only; outside regular hours, place a limit order.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens, as
                ``str(uuid.uuid4())`` writes it, sent as given; ``None`` sends a fresh one. An error
                after which the order may have been placed holds it as ``ref_id`` and in its note or
                message.

        Returns:
            The order Robinhood accepted.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``float`` or ``bool`` number;
                nothing is sent.
            ValueError: An argument's value is invalid, such as a fractional quantity or a price off
                its increment or the instrument's tick; no order is sent. ``account_number`` isn't
                one of the listed accounts, or matches two of them only when letter case is ignored;
                no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero; no order is sent.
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
            UnreadableFieldError: A read before the order's POST answered with a value that can't be
                read, such as an account with no URL or no number; no order is sent.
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
        return self._run(
            place_order(self._state, spec, account_number, ref_id=check_ref_id(ref_id))
        )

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
        ref_id: str | None = None,
    ) -> StockOrder:
        """Sell shares at a limit price or better.

        The quantity is a whole number of shares; ``"10.000"`` counts as whole. Each number must be
        greater than zero; it is sent exactly as given.

        A price below $1 takes at most 4 decimal places and a price from $1 up at most 2; when the
        instrument has a ``min_tick_size``, a price is also a whole multiple of it. A price off its
        increment is refused with ``ValueError`` and never rounded.

        With ``"gfd"`` an order that hasn't filled expires at the close; pass ``"gtc"`` to keep it
        open.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            quantity: The number of shares.
            limit_price: The limit price.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gfd"`` (good for the day) or ``"gtc"`` (good till cancelled).
            market_hours: ``"regular_hours"``, ``"extended_hours"`` or ``"all_day_hours"``.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens, as
                ``str(uuid.uuid4())`` writes it, sent as given; ``None`` sends a fresh one. An error
                after which the order may have been placed holds it as ``ref_id`` and in its note or
                message.

        Returns:
            The order Robinhood accepted.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``float`` or ``bool`` number;
                nothing is sent.
            ValueError: An argument's value is invalid, such as a fractional quantity or a price off
                its increment or the instrument's tick; no order is sent. ``account_number`` isn't
                one of the listed accounts, or matches two of them only when letter case is ignored;
                no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero; no order is sent.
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
            UnreadableFieldError: A read before the order's POST answered with a value that can't be
                read, such as an account with no URL or no number; no order is sent.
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
        return self._run(
            place_order(self._state, spec, account_number, ref_id=check_ref_id(ref_id))
        )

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
        ref_id: str | None = None,
    ) -> StockOrder:
        """Sell shares at the market price once the price falls to a stop price.

        The quantity is a whole number of shares; ``"10.000"`` counts as whole. Each number must be
        greater than zero; it is sent exactly as given.

        A price below $1 takes at most 4 decimal places and a price from $1 up at most 2; when the
        instrument has a ``min_tick_size``, a price is also a whole multiple of it. A price off its
        increment is refused with ``ValueError`` and never rounded.

        With ``"gfd"`` an order that hasn't filled expires at the close, so a protective stop must
        pass ``"gtc"`` to stay in place.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            quantity: The number of shares.
            stop_price: The stop price that triggers the order.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gfd"`` (good for the day) or ``"gtc"`` (good till cancelled).
            market_hours: ``"regular_hours"`` only; outside regular hours, place a limit order.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens, as
                ``str(uuid.uuid4())`` writes it, sent as given; ``None`` sends a fresh one. An error
                after which the order may have been placed holds it as ``ref_id`` and in its note or
                message.

        Returns:
            The order Robinhood accepted.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``float`` or ``bool`` number;
                nothing is sent.
            ValueError: An argument's value is invalid, such as a fractional quantity or a price off
                its increment or the instrument's tick; no order is sent. ``account_number`` isn't
                one of the listed accounts, or matches two of them only when letter case is ignored;
                no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero; no order is sent.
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
            UnreadableFieldError: A read before the order's POST answered with a value that can't be
                read, such as an account with no URL or no number; no order is sent.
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
        return self._run(
            place_order(self._state, spec, account_number, ref_id=check_ref_id(ref_id))
        )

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
        ref_id: str | None = None,
    ) -> StockOrder:
        """Sell shares at a limit price once the price falls to a stop price.

        The quantity is a whole number of shares; ``"10.000"`` counts as whole. Each number must be
        greater than zero; it is sent exactly as given.

        A price below $1 takes at most 4 decimal places and a price from $1 up at most 2; when the
        instrument has a ``min_tick_size``, a price is also a whole multiple of it. A price off its
        increment is refused with ``ValueError`` and never rounded.

        With ``"gfd"`` an order that hasn't filled expires at the close, so a protective stop must
        pass ``"gtc"`` to stay in place.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            quantity: The number of shares.
            limit_price: The limit price.
            stop_price: The stop price that triggers the order.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gfd"`` (good for the day) or ``"gtc"`` (good till cancelled).
            market_hours: ``"regular_hours"`` only; outside regular hours, place a limit order.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens, as
                ``str(uuid.uuid4())`` writes it, sent as given; ``None`` sends a fresh one. An error
                after which the order may have been placed holds it as ``ref_id`` and in its note or
                message.

        Returns:
            The order Robinhood accepted.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``float`` or ``bool`` number;
                nothing is sent.
            ValueError: An argument's value is invalid, such as a fractional quantity or a price off
                its increment or the instrument's tick; no order is sent. ``account_number`` isn't
                one of the listed accounts, or matches two of them only when letter case is ignored;
                no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero; no order is sent.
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
            UnreadableFieldError: A read before the order's POST answered with a value that can't be
                read, such as an account with no URL or no number; no order is sent.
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
        return self._run(
            place_order(self._state, spec, account_number, ref_id=check_ref_id(ref_id))
        )


class AsyncMethods(AsyncCore):
    """The limit, stop-loss and stop-limit order methods on ``AsyncClient``, as coroutines."""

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
        ref_id: str | None = None,
    ) -> StockOrder:
        """Buy shares at a limit price or better.

        The quantity is a whole number of shares; ``"10.000"`` counts as whole. Each number must be
        greater than zero; it is sent exactly as given.

        A price below $1 takes at most 4 decimal places and a price from $1 up at most 2; when the
        instrument has a ``min_tick_size``, a price is also a whole multiple of it. A price off its
        increment is refused with ``ValueError`` and never rounded.

        With ``"gfd"`` an order that hasn't filled expires at the close; pass ``"gtc"`` to keep it
        open.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            quantity: The number of shares.
            limit_price: The limit price.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gfd"`` (good for the day) or ``"gtc"`` (good till cancelled).
            market_hours: ``"regular_hours"``, ``"extended_hours"`` or ``"all_day_hours"``.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens, as
                ``str(uuid.uuid4())`` writes it, sent as given; ``None`` sends a fresh one. An error
                after which the order may have been placed holds it as ``ref_id`` and in its note or
                message.

        Returns:
            The order Robinhood accepted.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``float`` or ``bool`` number;
                nothing is sent.
            ValueError: An argument's value is invalid, such as a fractional quantity or a price off
                its increment or the instrument's tick; no order is sent. ``account_number`` isn't
                one of the listed accounts, or matches two of them only when letter case is ignored;
                no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero; no order is sent.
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
            UnreadableFieldError: A read before the order's POST answered with a value that can't be
                read, such as an account with no URL or no number; no order is sent.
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
        return await self._run(
            place_order(self._state, spec, account_number, ref_id=check_ref_id(ref_id))
        )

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
        ref_id: str | None = None,
    ) -> StockOrder:
        """Buy shares at the market price once the price rises to a stop price.

        The quantity is a whole number of shares; ``"10.000"`` counts as whole. Each number must be
        greater than zero; it is sent exactly as given.

        A price below $1 takes at most 4 decimal places and a price from $1 up at most 2; when the
        instrument has a ``min_tick_size``, a price is also a whole multiple of it. A price off its
        increment is refused with ``ValueError`` and never rounded.

        With ``"gfd"`` an order that hasn't filled expires at the close, so a protective stop must
        pass ``"gtc"`` to stay in place.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            quantity: The number of shares.
            stop_price: The stop price that triggers the order.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gfd"`` (good for the day) or ``"gtc"`` (good till cancelled).
            market_hours: ``"regular_hours"`` only; outside regular hours, place a limit order.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens, as
                ``str(uuid.uuid4())`` writes it, sent as given; ``None`` sends a fresh one. An error
                after which the order may have been placed holds it as ``ref_id`` and in its note or
                message.

        Returns:
            The order Robinhood accepted.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``float`` or ``bool`` number;
                nothing is sent.
            ValueError: An argument's value is invalid, such as a fractional quantity or a price off
                its increment or the instrument's tick; no order is sent. ``account_number`` isn't
                one of the listed accounts, or matches two of them only when letter case is ignored;
                no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero; no order is sent.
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
            UnreadableFieldError: A read before the order's POST answered with a value that can't be
                read, such as an account with no URL or no number; no order is sent.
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
        return await self._run(
            place_order(self._state, spec, account_number, ref_id=check_ref_id(ref_id))
        )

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
        ref_id: str | None = None,
    ) -> StockOrder:
        """Buy shares at a limit price once the price rises to a stop price.

        The quantity is a whole number of shares; ``"10.000"`` counts as whole. Each number must be
        greater than zero; it is sent exactly as given.

        A price below $1 takes at most 4 decimal places and a price from $1 up at most 2; when the
        instrument has a ``min_tick_size``, a price is also a whole multiple of it. A price off its
        increment is refused with ``ValueError`` and never rounded.

        With ``"gfd"`` an order that hasn't filled expires at the close, so a protective stop must
        pass ``"gtc"`` to stay in place.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            quantity: The number of shares.
            limit_price: The limit price.
            stop_price: The stop price that triggers the order.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gfd"`` (good for the day) or ``"gtc"`` (good till cancelled).
            market_hours: ``"regular_hours"`` only; outside regular hours, place a limit order.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens, as
                ``str(uuid.uuid4())`` writes it, sent as given; ``None`` sends a fresh one. An error
                after which the order may have been placed holds it as ``ref_id`` and in its note or
                message.

        Returns:
            The order Robinhood accepted.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``float`` or ``bool`` number;
                nothing is sent.
            ValueError: An argument's value is invalid, such as a fractional quantity or a price off
                its increment or the instrument's tick; no order is sent. ``account_number`` isn't
                one of the listed accounts, or matches two of them only when letter case is ignored;
                no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero; no order is sent.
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
            UnreadableFieldError: A read before the order's POST answered with a value that can't be
                read, such as an account with no URL or no number; no order is sent.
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
        return await self._run(
            place_order(self._state, spec, account_number, ref_id=check_ref_id(ref_id))
        )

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
        ref_id: str | None = None,
    ) -> StockOrder:
        """Sell shares at a limit price or better.

        The quantity is a whole number of shares; ``"10.000"`` counts as whole. Each number must be
        greater than zero; it is sent exactly as given.

        A price below $1 takes at most 4 decimal places and a price from $1 up at most 2; when the
        instrument has a ``min_tick_size``, a price is also a whole multiple of it. A price off its
        increment is refused with ``ValueError`` and never rounded.

        With ``"gfd"`` an order that hasn't filled expires at the close; pass ``"gtc"`` to keep it
        open.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            quantity: The number of shares.
            limit_price: The limit price.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gfd"`` (good for the day) or ``"gtc"`` (good till cancelled).
            market_hours: ``"regular_hours"``, ``"extended_hours"`` or ``"all_day_hours"``.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens, as
                ``str(uuid.uuid4())`` writes it, sent as given; ``None`` sends a fresh one. An error
                after which the order may have been placed holds it as ``ref_id`` and in its note or
                message.

        Returns:
            The order Robinhood accepted.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``float`` or ``bool`` number;
                nothing is sent.
            ValueError: An argument's value is invalid, such as a fractional quantity or a price off
                its increment or the instrument's tick; no order is sent. ``account_number`` isn't
                one of the listed accounts, or matches two of them only when letter case is ignored;
                no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero; no order is sent.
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
            UnreadableFieldError: A read before the order's POST answered with a value that can't be
                read, such as an account with no URL or no number; no order is sent.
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
        return await self._run(
            place_order(self._state, spec, account_number, ref_id=check_ref_id(ref_id))
        )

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
        ref_id: str | None = None,
    ) -> StockOrder:
        """Sell shares at the market price once the price falls to a stop price.

        The quantity is a whole number of shares; ``"10.000"`` counts as whole. Each number must be
        greater than zero; it is sent exactly as given.

        A price below $1 takes at most 4 decimal places and a price from $1 up at most 2; when the
        instrument has a ``min_tick_size``, a price is also a whole multiple of it. A price off its
        increment is refused with ``ValueError`` and never rounded.

        With ``"gfd"`` an order that hasn't filled expires at the close, so a protective stop must
        pass ``"gtc"`` to stay in place.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            quantity: The number of shares.
            stop_price: The stop price that triggers the order.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gfd"`` (good for the day) or ``"gtc"`` (good till cancelled).
            market_hours: ``"regular_hours"`` only; outside regular hours, place a limit order.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens, as
                ``str(uuid.uuid4())`` writes it, sent as given; ``None`` sends a fresh one. An error
                after which the order may have been placed holds it as ``ref_id`` and in its note or
                message.

        Returns:
            The order Robinhood accepted.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``float`` or ``bool`` number;
                nothing is sent.
            ValueError: An argument's value is invalid, such as a fractional quantity or a price off
                its increment or the instrument's tick; no order is sent. ``account_number`` isn't
                one of the listed accounts, or matches two of them only when letter case is ignored;
                no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero; no order is sent.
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
            UnreadableFieldError: A read before the order's POST answered with a value that can't be
                read, such as an account with no URL or no number; no order is sent.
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
        return await self._run(
            place_order(self._state, spec, account_number, ref_id=check_ref_id(ref_id))
        )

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
        ref_id: str | None = None,
    ) -> StockOrder:
        """Sell shares at a limit price once the price falls to a stop price.

        The quantity is a whole number of shares; ``"10.000"`` counts as whole. Each number must be
        greater than zero; it is sent exactly as given.

        A price below $1 takes at most 4 decimal places and a price from $1 up at most 2; when the
        instrument has a ``min_tick_size``, a price is also a whole multiple of it. A price off its
        increment is refused with ``ValueError`` and never rounded.

        With ``"gfd"`` an order that hasn't filled expires at the close, so a protective stop must
        pass ``"gtc"`` to stay in place.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            quantity: The number of shares.
            limit_price: The limit price.
            stop_price: The stop price that triggers the order.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gfd"`` (good for the day) or ``"gtc"`` (good till cancelled).
            market_hours: ``"regular_hours"`` only; outside regular hours, place a limit order.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens, as
                ``str(uuid.uuid4())`` writes it, sent as given; ``None`` sends a fresh one. An error
                after which the order may have been placed holds it as ``ref_id`` and in its note or
                message.

        Returns:
            The order Robinhood accepted.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``float`` or ``bool`` number;
                nothing is sent.
            ValueError: An argument's value is invalid, such as a fractional quantity or a price off
                its increment or the instrument's tick; no order is sent. ``account_number`` isn't
                one of the listed accounts, or matches two of them only when letter case is ignored;
                no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.
            IncompleteResponseError: The instrument has no URL or has a ``min_tick_size`` not above
                zero; no order is sent.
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
            UnreadableFieldError: A read before the order's POST answered with a value that can't be
                read, such as an account with no URL or no number; no order is sent.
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
        return await self._run(
            place_order(self._state, spec, account_number, ref_id=check_ref_id(ref_id))
        )
