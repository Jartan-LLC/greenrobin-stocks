"""The option spread methods of ``Client`` and ``AsyncClient``: each guarded, over one routine.

The two mixins hold the same methods with the same docstrings, and nothing else, so the
clients' member check finds no helper to clash with. Each method checks its arguments
after the login guard and before the routine exists, so a refusal sends nothing. Then it
resolves ``ref_id`` with ``check_ref_id``, which refuses one the same way, and runs
``place_spread`` with it.
"""

from collections.abc import Iterable, Mapping
from decimal import Decimal

from greenrobin_stocks._core import AsyncCore, SyncCore, requires_login
from greenrobin_stocks._option_orders._history import OptionOrder
from greenrobin_stocks._option_orders._spreads.legs import spread_order
from greenrobin_stocks._option_orders._spreads.pipeline import place_spread
from greenrobin_stocks._orders.ids import check_ref_id


class SyncMethods(SyncCore):
    """The option spread methods on ``Client``."""

    @requires_login
    def order_option_spread(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        direction: str,
        price: Decimal | str | int,
        *,
        spread: Iterable[Mapping[str, object]],
        account_number: str | None = None,
        time_in_force: str = "gfd",
        ref_id: str | None = None,
    ) -> OptionOrder:
        """Place a limit order on a spread: two or more option legs at one net price.

        The option-order rules in the client's docstring hold for it: how each leg names its option,
        the index rule for legs, the net-price tick, the options level and what each argument takes.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest must pass ``time_in_force="gtc"`` (good till cancelled).

        Args:
            symbol: The underlying's symbol.
            quantity: The number of spreads.
            direction: ``"credit"`` or ``"debit"``.
            price: The net price, in whole cents, on the multi-leg tick of each chain the legs
                sit on.
            spread: The legs, at least two, sent in the order given.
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
            TypeError: An argument or leg value has the wrong type; nothing is sent.
            ValueError: An argument or leg is refused, an opening leg's option isn't tradable, or
                ``account_number`` isn't one of the listed accounts; no order is sent.
            OptionNotFoundError: No option matches a leg, or a leg by contract names one that isn't
                active, whether the leg opens or closes; no order is sent.
            AmbiguousOptionError: Several options match a leg; no order is sent.
            InactiveOptionError: A leg by id with ``effect`` ``"open"`` names an option that isn't
                active; no order is sent.
            NoTradableChainError: ``symbol`` has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know ``symbol``; no order is sent.
            DefaultAccountError: Without ``account_number``, there is no default account to use; no
                order is sent.
            IncompleteResponseError: A found option has no ``id`` or ``url``, an opening leg's
                option read by id has no ``state``, an opening leg's option has no
                ``tradability``, or a chain the legs sit on has no ``id`` or an index's listed
                chain no ``symbol``; no order is sent.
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
            place_spread(
                self._state,
                spread_order(
                    symbol=symbol,
                    quantity=quantity,
                    direction=direction,
                    price=price,
                    spread=spread,
                    account_number=account_number,
                    time_in_force=time_in_force,
                ),
                ref_id=check_ref_id(ref_id),
            )
        )

    @requires_login
    def order_option_credit_spread(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        price: Decimal | str | int,
        *,
        spread: Iterable[Mapping[str, object]],
        account_number: str | None = None,
        time_in_force: str = "gfd",
        ref_id: str | None = None,
    ) -> OptionOrder:
        """Place a credit spread: ``order_option_spread`` with ``direction`` ``"credit"``.

        It takes the legs ``order_option_spread`` takes and returns what that returns, and the
        option-order rules in the client's docstring hold for it as for that method, with the
        direction fixed to ``"credit"``.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest must pass ``time_in_force="gtc"`` (good till cancelled).

        Args:
            symbol: The underlying's symbol.
            quantity: The number of spreads.
            price: The net price, in whole cents, on the multi-leg tick of each chain the legs
                sit on.
            spread: The legs, at least two, sent in the order given.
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
            TypeError: An argument or leg value has the wrong type; nothing is sent.
            ValueError: An argument or leg is refused, an opening leg's option isn't tradable, or
                ``account_number`` isn't one of the listed accounts; no order is sent.
            OptionNotFoundError: No option matches a leg, or a leg by contract names one that isn't
                active, whether the leg opens or closes; no order is sent.
            AmbiguousOptionError: Several options match a leg; no order is sent.
            InactiveOptionError: A leg by id with ``effect`` ``"open"`` names an option that isn't
                active; no order is sent.
            NoTradableChainError: ``symbol`` has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know ``symbol``; no order is sent.
            DefaultAccountError: Without ``account_number``, there is no default account to use; no
                order is sent.
            IncompleteResponseError: A found option has no ``id`` or ``url``, an opening leg's
                option read by id has no ``state``, an opening leg's option has no
                ``tradability``, or a chain the legs sit on has no ``id`` or an index's listed
                chain no ``symbol``; no order is sent.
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
            place_spread(
                self._state,
                spread_order(
                    symbol=symbol,
                    quantity=quantity,
                    direction="credit",
                    price=price,
                    spread=spread,
                    account_number=account_number,
                    time_in_force=time_in_force,
                ),
                ref_id=check_ref_id(ref_id),
            )
        )

    @requires_login
    def order_option_debit_spread(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        price: Decimal | str | int,
        *,
        spread: Iterable[Mapping[str, object]],
        account_number: str | None = None,
        time_in_force: str = "gfd",
        ref_id: str | None = None,
    ) -> OptionOrder:
        """Place a debit spread: ``order_option_spread`` with ``direction`` ``"debit"``.

        It takes the legs ``order_option_spread`` takes and returns what that returns, and the
        option-order rules in the client's docstring hold for it as for that method, with the
        direction fixed to ``"debit"``.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest must pass ``time_in_force="gtc"`` (good till cancelled).

        Args:
            symbol: The underlying's symbol.
            quantity: The number of spreads.
            price: The net price, in whole cents, on the multi-leg tick of each chain the legs
                sit on.
            spread: The legs, at least two, sent in the order given.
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
            TypeError: An argument or leg value has the wrong type; nothing is sent.
            ValueError: An argument or leg is refused, an opening leg's option isn't tradable, or
                ``account_number`` isn't one of the listed accounts; no order is sent.
            OptionNotFoundError: No option matches a leg, or a leg by contract names one that isn't
                active, whether the leg opens or closes; no order is sent.
            AmbiguousOptionError: Several options match a leg; no order is sent.
            InactiveOptionError: A leg by id with ``effect`` ``"open"`` names an option that isn't
                active; no order is sent.
            NoTradableChainError: ``symbol`` has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know ``symbol``; no order is sent.
            DefaultAccountError: Without ``account_number``, there is no default account to use; no
                order is sent.
            IncompleteResponseError: A found option has no ``id`` or ``url``, an opening leg's
                option read by id has no ``state``, an opening leg's option has no
                ``tradability``, or a chain the legs sit on has no ``id`` or an index's listed
                chain no ``symbol``; no order is sent.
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
            place_spread(
                self._state,
                spread_order(
                    symbol=symbol,
                    quantity=quantity,
                    direction="debit",
                    price=price,
                    spread=spread,
                    account_number=account_number,
                    time_in_force=time_in_force,
                ),
                ref_id=check_ref_id(ref_id),
            )
        )


class AsyncMethods(AsyncCore):
    """The option spread methods on ``AsyncClient``, as coroutines."""

    @requires_login
    async def order_option_spread(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        direction: str,
        price: Decimal | str | int,
        *,
        spread: Iterable[Mapping[str, object]],
        account_number: str | None = None,
        time_in_force: str = "gfd",
        ref_id: str | None = None,
    ) -> OptionOrder:
        """Place a limit order on a spread: two or more option legs at one net price.

        The option-order rules in the client's docstring hold for it: how each leg names its option,
        the index rule for legs, the net-price tick, the options level and what each argument takes.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest must pass ``time_in_force="gtc"`` (good till cancelled).

        Args:
            symbol: The underlying's symbol.
            quantity: The number of spreads.
            direction: ``"credit"`` or ``"debit"``.
            price: The net price, in whole cents, on the multi-leg tick of each chain the legs
                sit on.
            spread: The legs, at least two, sent in the order given.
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
            TypeError: An argument or leg value has the wrong type; nothing is sent.
            ValueError: An argument or leg is refused, an opening leg's option isn't tradable, or
                ``account_number`` isn't one of the listed accounts; no order is sent.
            OptionNotFoundError: No option matches a leg, or a leg by contract names one that isn't
                active, whether the leg opens or closes; no order is sent.
            AmbiguousOptionError: Several options match a leg; no order is sent.
            InactiveOptionError: A leg by id with ``effect`` ``"open"`` names an option that isn't
                active; no order is sent.
            NoTradableChainError: ``symbol`` has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know ``symbol``; no order is sent.
            DefaultAccountError: Without ``account_number``, there is no default account to use; no
                order is sent.
            IncompleteResponseError: A found option has no ``id`` or ``url``, an opening leg's
                option read by id has no ``state``, an opening leg's option has no
                ``tradability``, or a chain the legs sit on has no ``id`` or an index's listed
                chain no ``symbol``; no order is sent.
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
            place_spread(
                self._state,
                spread_order(
                    symbol=symbol,
                    quantity=quantity,
                    direction=direction,
                    price=price,
                    spread=spread,
                    account_number=account_number,
                    time_in_force=time_in_force,
                ),
                ref_id=check_ref_id(ref_id),
            )
        )

    @requires_login
    async def order_option_credit_spread(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        price: Decimal | str | int,
        *,
        spread: Iterable[Mapping[str, object]],
        account_number: str | None = None,
        time_in_force: str = "gfd",
        ref_id: str | None = None,
    ) -> OptionOrder:
        """Place a credit spread: ``order_option_spread`` with ``direction`` ``"credit"``.

        It takes the legs ``order_option_spread`` takes and returns what that returns, and the
        option-order rules in the client's docstring hold for it as for that method, with the
        direction fixed to ``"credit"``.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest must pass ``time_in_force="gtc"`` (good till cancelled).

        Args:
            symbol: The underlying's symbol.
            quantity: The number of spreads.
            price: The net price, in whole cents, on the multi-leg tick of each chain the legs
                sit on.
            spread: The legs, at least two, sent in the order given.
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
            TypeError: An argument or leg value has the wrong type; nothing is sent.
            ValueError: An argument or leg is refused, an opening leg's option isn't tradable, or
                ``account_number`` isn't one of the listed accounts; no order is sent.
            OptionNotFoundError: No option matches a leg, or a leg by contract names one that isn't
                active, whether the leg opens or closes; no order is sent.
            AmbiguousOptionError: Several options match a leg; no order is sent.
            InactiveOptionError: A leg by id with ``effect`` ``"open"`` names an option that isn't
                active; no order is sent.
            NoTradableChainError: ``symbol`` has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know ``symbol``; no order is sent.
            DefaultAccountError: Without ``account_number``, there is no default account to use; no
                order is sent.
            IncompleteResponseError: A found option has no ``id`` or ``url``, an opening leg's
                option read by id has no ``state``, an opening leg's option has no
                ``tradability``, or a chain the legs sit on has no ``id`` or an index's listed
                chain no ``symbol``; no order is sent.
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
            place_spread(
                self._state,
                spread_order(
                    symbol=symbol,
                    quantity=quantity,
                    direction="credit",
                    price=price,
                    spread=spread,
                    account_number=account_number,
                    time_in_force=time_in_force,
                ),
                ref_id=check_ref_id(ref_id),
            )
        )

    @requires_login
    async def order_option_debit_spread(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-4, #59)
        self,
        symbol: str,
        quantity: Decimal | str | int,
        price: Decimal | str | int,
        *,
        spread: Iterable[Mapping[str, object]],
        account_number: str | None = None,
        time_in_force: str = "gfd",
        ref_id: str | None = None,
    ) -> OptionOrder:
        """Place a debit spread: ``order_option_spread`` with ``direction`` ``"debit"``.

        It takes the legs ``order_option_spread`` takes and returns what that returns, and the
        option-order rules in the client's docstring hold for it as for that method, with the
        direction fixed to ``"debit"``.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest must pass ``time_in_force="gtc"`` (good till cancelled).

        Args:
            symbol: The underlying's symbol.
            quantity: The number of spreads.
            price: The net price, in whole cents, on the multi-leg tick of each chain the legs
                sit on.
            spread: The legs, at least two, sent in the order given.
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
            TypeError: An argument or leg value has the wrong type; nothing is sent.
            ValueError: An argument or leg is refused, an opening leg's option isn't tradable, or
                ``account_number`` isn't one of the listed accounts; no order is sent.
            OptionNotFoundError: No option matches a leg, or a leg by contract names one that isn't
                active, whether the leg opens or closes; no order is sent.
            AmbiguousOptionError: Several options match a leg; no order is sent.
            InactiveOptionError: A leg by id with ``effect`` ``"open"`` names an option that isn't
                active; no order is sent.
            NoTradableChainError: ``symbol`` has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know ``symbol``; no order is sent.
            DefaultAccountError: Without ``account_number``, there is no default account to use; no
                order is sent.
            IncompleteResponseError: A found option has no ``id`` or ``url``, an opening leg's
                option read by id has no ``state``, an opening leg's option has no
                ``tradability``, or a chain the legs sit on has no ``id`` or an index's listed
                chain no ``symbol``; no order is sent.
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
            place_spread(
                self._state,
                spread_order(
                    symbol=symbol,
                    quantity=quantity,
                    direction="debit",
                    price=price,
                    spread=spread,
                    account_number=account_number,
                    time_in_force=time_in_force,
                ),
                ref_id=check_ref_id(ref_id),
            )
        )
