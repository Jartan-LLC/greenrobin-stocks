"""The tax-lot sell on ``Client`` and ``AsyncClient``: one guarded method pair.

Each method checks its arguments with ``lots.tax_lot_sale`` before any routine exists, so a
refusal sends nothing on either client: on ``Client`` it is raised when the method is called,
on ``AsyncClient`` when the coroutine is awaited. Then the method runs ``sell_tax_lots``.
Both mixins hold the same method with the same docstring.
"""

from collections.abc import Mapping, Sequence
from decimal import Decimal

from greenrobin_stocks._core import AsyncCore, SyncCore, requires_login
from greenrobin_stocks._stock_orders._history import StockOrder
from greenrobin_stocks._stock_orders._tax_lots.lots import tax_lot_sale
from greenrobin_stocks._stock_orders._tax_lots.routine import sell_tax_lots


class SyncMethods(SyncCore):
    """The stock tax-lot sell method on ``Client``."""

    @requires_login
    def order_sell_tax_lot(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-2, A-4)
        self,
        symbol: str,
        lots: Sequence[Mapping[str, object]],
        *,
        limit_price: Decimal | str | int | None = None,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        market_hours: str = "regular_hours",
    ) -> StockOrder:
        """Sell chosen tax lots of a stock position, at the market or at a limit price.

        ``lots`` holds the lots to sell, each a mapping with exactly two keys: ``open_lot_id``,
        the lot's ``open_lot_id`` as ``get_tax_lots`` returns it, and ``quantity``, the number of
        shares to sell from that lot. The order's quantity is the sum of the lots' quantities,
        exact. Each number is a ``Decimal``, a ``str`` or an ``int``, sent exactly as given, and
        must be greater than zero; a ``float`` or a ``bool`` raises ``TypeError``. A lot's
        quantity takes at most 6 decimal places.

        Without ``limit_price`` the order is a market sell; with it, a limit sell at that price or
        better.

        ``time_in_force`` is ``"gtc"`` (good till cancelled) or ``"gfd"`` (good for the day). A
        market sell takes ``"gfd"``, the default, and ``"gtc"`` is refused for it; a limit sell
        takes either. With ``"gfd"`` a limit sell that hasn't filled expires at the close; pass
        ``"gtc"`` to keep it open.

        ``market_hours`` picks the session the order trades in: ``"regular_hours"``,
        ``"extended_hours"`` or ``"all_day_hours"``. A market sell is refused in any other
        session before anything is sent, since the library sends only limit orders outside
        regular hours. A limit sell, or a sell outside regular hours, takes whole shares in each
        lot: a fractional lot quantity is refused, even when the lots' total is whole.

        A price below $1 takes at most 4 decimal places and a price from $1 up at most 2; when the
        instrument has a ``min_tick_size``, a price is also a whole multiple of it. A price off its
        increment is refused with ``ValueError`` and never rounded.

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        The library checks the form of ``lots`` only and reads no lots before selling. Robinhood,
        not the library, refuses a lot that isn't open, is another stock's, or lacks the quantity
        asked: that refusal comes after the order's one POST and raises ``RequestRefusedError``
        with Robinhood's status and body.

        Each argument is checked on its own before anything is sent. The check that needs the
        instrument's tick runs after that read and before the order is sent.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            lots: The lots to sell, each ``{"open_lot_id": ..., "quantity": ...}``; each id is
                sent trimmed.
            limit_price: The limit price; a market sell when ``None``.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gtc"`` or ``"gfd"``.
            market_hours: ``"regular_hours"``, ``"extended_hours"`` or ``"all_day_hours"``.

        Returns:
            The order Robinhood accepted, as a ``StockOrder``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``account_number`` isn't a ``str``; ``lots`` isn't a list or
                tuple, or an entry isn't a mapping; an ``open_lot_id`` isn't a ``str``; or a number
                is a ``float``, a ``bool`` or another refused type; nothing is sent.
            ValueError: The symbol is empty or holds a comma; ``lots`` is empty, an entry lacks
                ``open_lot_id`` or ``quantity`` or has another key, or an ``open_lot_id`` is blank
                or in two entries; a number isn't a finite number greater than zero; a choice isn't
                one of its accepted values; ``account_number`` isn't ASCII letters and digits; a
                lot's quantity has more than 6 decimal places, or is fractional on a limit sell or
                outside regular hours; ``time_in_force`` is ``"gtc"`` without ``limit_price``;
                ``market_hours`` isn't ``"regular_hours"`` without ``limit_price``; the price is off
                its increment or the instrument's tick. Each is raised before the order is sent.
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
        sale = tax_lot_sale(
            symbol,
            lots,
            limit_price=limit_price,
            time_in_force=time_in_force,
            market_hours=market_hours,
        )
        return self._run(sell_tax_lots(self._state, sale, account_number))


class AsyncMethods(AsyncCore):
    """The stock tax-lot sell method on ``AsyncClient``, as a coroutine."""

    @requires_login
    async def order_sell_tax_lot(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-2, A-4)
        self,
        symbol: str,
        lots: Sequence[Mapping[str, object]],
        *,
        limit_price: Decimal | str | int | None = None,
        account_number: str | None = None,
        time_in_force: str = "gfd",
        market_hours: str = "regular_hours",
    ) -> StockOrder:
        """Sell chosen tax lots of a stock position, at the market or at a limit price.

        ``lots`` holds the lots to sell, each a mapping with exactly two keys: ``open_lot_id``,
        the lot's ``open_lot_id`` as ``get_tax_lots`` returns it, and ``quantity``, the number of
        shares to sell from that lot. The order's quantity is the sum of the lots' quantities,
        exact. Each number is a ``Decimal``, a ``str`` or an ``int``, sent exactly as given, and
        must be greater than zero; a ``float`` or a ``bool`` raises ``TypeError``. A lot's
        quantity takes at most 6 decimal places.

        Without ``limit_price`` the order is a market sell; with it, a limit sell at that price or
        better.

        ``time_in_force`` is ``"gtc"`` (good till cancelled) or ``"gfd"`` (good for the day). A
        market sell takes ``"gfd"``, the default, and ``"gtc"`` is refused for it; a limit sell
        takes either. With ``"gfd"`` a limit sell that hasn't filled expires at the close; pass
        ``"gtc"`` to keep it open.

        ``market_hours`` picks the session the order trades in: ``"regular_hours"``,
        ``"extended_hours"`` or ``"all_day_hours"``. A market sell is refused in any other
        session before anything is sent, since the library sends only limit orders outside
        regular hours. A limit sell, or a sell outside regular hours, takes whole shares in each
        lot: a fractional lot quantity is refused, even when the lots' total is whole.

        A price below $1 takes at most 4 decimal places and a price from $1 up at most 2; when the
        instrument has a ``min_tick_size``, a price is also a whole multiple of it. A price off its
        increment is refused with ``ValueError`` and never rounded.

        With no ``account_number``, the order goes to the account Robinhood marks as the default;
        ``DefaultAccountError`` is raised when the listing marks none or several.

        The library checks the form of ``lots`` only and reads no lots before selling. Robinhood,
        not the library, refuses a lot that isn't open, is another stock's, or lacks the quantity
        asked: that refusal comes after the order's one POST and raises ``RequestRefusedError``
        with Robinhood's status and body.

        Each argument is checked on its own before anything is sent. The check that needs the
        instrument's tick runs after that read and before the order is sent.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            lots: The lots to sell, each ``{"open_lot_id": ..., "quantity": ...}``; each id is
                sent trimmed.
            limit_price: The limit price; a market sell when ``None``.
            account_number: The account to place the order in; the marked default when ``None``.
            time_in_force: ``"gtc"`` or ``"gfd"``.
            market_hours: ``"regular_hours"``, ``"extended_hours"`` or ``"all_day_hours"``.

        Returns:
            The order Robinhood accepted, as a ``StockOrder``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``account_number`` isn't a ``str``; ``lots`` isn't a list or
                tuple, or an entry isn't a mapping; an ``open_lot_id`` isn't a ``str``; or a number
                is a ``float``, a ``bool`` or another refused type; nothing is sent.
            ValueError: The symbol is empty or holds a comma; ``lots`` is empty, an entry lacks
                ``open_lot_id`` or ``quantity`` or has another key, or an ``open_lot_id`` is blank
                or in two entries; a number isn't a finite number greater than zero; a choice isn't
                one of its accepted values; ``account_number`` isn't ASCII letters and digits; a
                lot's quantity has more than 6 decimal places, or is fractional on a limit sell or
                outside regular hours; ``time_in_force`` is ``"gtc"`` without ``limit_price``;
                ``market_hours`` isn't ``"regular_hours"`` without ``limit_price``; the price is off
                its increment or the instrument's tick. Each is raised before the order is sent.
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
        sale = tax_lot_sale(
            symbol,
            lots,
            limit_price=limit_price,
            time_in_force=time_in_force,
            market_hours=market_hours,
        )
        return await self._run(sell_tax_lots(self._state, sale, account_number))
