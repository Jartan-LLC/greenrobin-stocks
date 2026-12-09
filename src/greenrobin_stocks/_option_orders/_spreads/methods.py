"""The option spread methods of ``Client`` and ``AsyncClient``: each guarded, over one routine.

The two mixins hold the same methods with the same docstrings, and nothing else, so the
clients' member check finds no helper to clash with. Each method checks its arguments
after the login guard and before the routine exists, so a refusal sends nothing.
"""

from collections.abc import Iterable, Mapping
from decimal import Decimal

from greenrobin_stocks._core import AsyncCore, SyncCore, requires_login
from greenrobin_stocks._option_orders._history import OptionOrder
from greenrobin_stocks._option_orders._spreads.legs import spread_order
from greenrobin_stocks._option_orders._spreads.pipeline import place_spread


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
    ) -> OptionOrder:
        """Place a limit order on a spread: two or more option legs at one net price.

        Each leg is a mapping that names its option either by ``option_id`` or by its contract, not
        both. A contract is ``expiration_date`` (a ``datetime.date`` or a ``"YYYY-MM-DD"`` string;
        for a ``datetime``, pass its ``.date()``), ``strike`` (a ``Decimal``, ``str`` or integral
        number) and ``option_type`` (``"call"`` or ``"put"``). Every leg also gives ``effect``
        (``"open"`` or ``"close"``), ``action`` (``"buy"`` or ``"sell"``) and ``ratio_quantity`` (a
        positive whole number of contracts per spread); any other key is refused. Each leg's option
        comes from the option lookup, by contract or by id, and a leg named by id must be an option
        of ``symbol``. A leg named by id with ``effect`` ``"close"`` is taken whatever its option's
        ``state``, for Robinhood to accept or refuse the order.

        The indexes SPX, NDX, VIX, RUT and XSP are taken too. On an index spread, a leg by id may
        name an option on any of the chains the index lists (an SPX spread takes an SPXW option); a
        contract leg two of the index's chains list raises ``AmbiguousOptionError``.

        The price is the spread's net price: a positive whole number of cents, with no leg tick
        applied. The library never rounds a price; it sends the one given.

        The library sends a spread as given, without checking the account's options level;
        ``load_account_profile(account_number=...)`` gives that level as
        ``effective_option_level``. The Limitations page's "Option spread orders" section gives the
        level Robinhood requires for spreads.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest must pass ``time_in_force="gtc"`` (good till cancelled).

        Args:
            symbol: The underlying's symbol; trimmed and upper-cased.
            quantity: The number of spreads, a positive whole number.
            direction: ``"credit"`` or ``"debit"``.
            price: The net price, in whole cents.
            spread: The legs, at least two, sent in the order given.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument or leg value has a type its rule refuses, such as a ``None``,
                ``bool`` or ``float`` number, a ``spread`` that is a ``str`` or a mapping, a leg
                that isn't a mapping, or a ``datetime`` expiration date; nothing is sent.
            ValueError: An argument or leg is refused, such as fewer than two legs, an unknown leg
                key, a leg giving both ``option_id`` and its contract, a price that isn't a whole
                number of cents, two legs whose lookups found the same option, or a leg by id whose
                option is of another symbol (on an index spread, not on a chain the index lists); no
                order is sent. ``account_number`` isn't one of the listed accounts, or matches two
                of them only when letter case is ignored; no order is sent.
            OptionNotFoundError: No option matches a leg; no order is sent.
            AmbiguousOptionError: Several options match a leg; no order is sent.
            InactiveOptionError: A leg by id with ``effect`` ``"open"`` names an option that isn't
                active; no order is sent.
            NoTradableChainError: ``symbol`` has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know ``symbol``; no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            IncompleteResponseError: A found option has no ``id`` or ``url``, or an opening leg's
                option read by id has no ``state``; no order is sent.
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
    ) -> OptionOrder:
        """Place a credit spread: ``order_option_spread`` with ``direction`` ``"credit"``.

        It is ``order_option_spread`` with the direction fixed: it takes the same legs, follows the
        same rules and returns what that returns. A leg named by id with ``effect`` ``"close"`` is
        taken whatever its option's ``state``, for Robinhood to accept or refuse the order.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest must pass ``time_in_force="gtc"`` (good till cancelled).

        Args:
            symbol: The underlying's symbol; trimmed and upper-cased.
            quantity: The number of spreads, a positive whole number.
            price: The net price, in whole cents.
            spread: The legs, at least two, sent in the order given.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument or leg value has a type its rule refuses, such as a ``None``,
                ``bool`` or ``float`` number, a ``spread`` that is a ``str`` or a mapping, a leg
                that isn't a mapping, or a ``datetime`` expiration date; nothing is sent.
            ValueError: An argument or leg is refused, such as fewer than two legs, an unknown leg
                key, a leg giving both ``option_id`` and its contract, a price that isn't a whole
                number of cents, two legs whose lookups found the same option, or a leg by id whose
                option is of another symbol (on an index spread, not on a chain the index lists); no
                order is sent. ``account_number`` isn't one of the listed accounts, or matches two
                of them only when letter case is ignored; no order is sent.
            OptionNotFoundError: No option matches a leg; no order is sent.
            AmbiguousOptionError: Several options match a leg; no order is sent.
            InactiveOptionError: A leg by id with ``effect`` ``"open"`` names an option that isn't
                active; no order is sent.
            NoTradableChainError: ``symbol`` has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know ``symbol``; no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            IncompleteResponseError: A found option has no ``id`` or ``url``, or an opening leg's
                option read by id has no ``state``; no order is sent.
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
    ) -> OptionOrder:
        """Place a debit spread: ``order_option_spread`` with ``direction`` ``"debit"``.

        It is ``order_option_spread`` with the direction fixed: it takes the same legs, follows the
        same rules and returns what that returns. A leg named by id with ``effect`` ``"close"`` is
        taken whatever its option's ``state``, for Robinhood to accept or refuse the order.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest must pass ``time_in_force="gtc"`` (good till cancelled).

        Args:
            symbol: The underlying's symbol; trimmed and upper-cased.
            quantity: The number of spreads, a positive whole number.
            price: The net price, in whole cents.
            spread: The legs, at least two, sent in the order given.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument or leg value has a type its rule refuses, such as a ``None``,
                ``bool`` or ``float`` number, a ``spread`` that is a ``str`` or a mapping, a leg
                that isn't a mapping, or a ``datetime`` expiration date; nothing is sent.
            ValueError: An argument or leg is refused, such as fewer than two legs, an unknown leg
                key, a leg giving both ``option_id`` and its contract, a price that isn't a whole
                number of cents, two legs whose lookups found the same option, or a leg by id whose
                option is of another symbol (on an index spread, not on a chain the index lists); no
                order is sent. ``account_number`` isn't one of the listed accounts, or matches two
                of them only when letter case is ignored; no order is sent.
            OptionNotFoundError: No option matches a leg; no order is sent.
            AmbiguousOptionError: Several options match a leg; no order is sent.
            InactiveOptionError: A leg by id with ``effect`` ``"open"`` names an option that isn't
                active; no order is sent.
            NoTradableChainError: ``symbol`` has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know ``symbol``; no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            IncompleteResponseError: A found option has no ``id`` or ``url``, or an opening leg's
                option read by id has no ``state``; no order is sent.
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
    ) -> OptionOrder:
        """Place a limit order on a spread: two or more option legs at one net price.

        Each leg is a mapping that names its option either by ``option_id`` or by its contract, not
        both. A contract is ``expiration_date`` (a ``datetime.date`` or a ``"YYYY-MM-DD"`` string;
        for a ``datetime``, pass its ``.date()``), ``strike`` (a ``Decimal``, ``str`` or integral
        number) and ``option_type`` (``"call"`` or ``"put"``). Every leg also gives ``effect``
        (``"open"`` or ``"close"``), ``action`` (``"buy"`` or ``"sell"``) and ``ratio_quantity`` (a
        positive whole number of contracts per spread); any other key is refused. Each leg's option
        comes from the option lookup, by contract or by id, and a leg named by id must be an option
        of ``symbol``. A leg named by id with ``effect`` ``"close"`` is taken whatever its option's
        ``state``, for Robinhood to accept or refuse the order.

        The indexes SPX, NDX, VIX, RUT and XSP are taken too. On an index spread, a leg by id may
        name an option on any of the chains the index lists (an SPX spread takes an SPXW option); a
        contract leg two of the index's chains list raises ``AmbiguousOptionError``.

        The price is the spread's net price: a positive whole number of cents, with no leg tick
        applied. The library never rounds a price; it sends the one given.

        The library sends a spread as given, without checking the account's options level;
        ``load_account_profile(account_number=...)`` gives that level as
        ``effective_option_level``. The Limitations page's "Option spread orders" section gives the
        level Robinhood requires for spreads.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest must pass ``time_in_force="gtc"`` (good till cancelled).

        Args:
            symbol: The underlying's symbol; trimmed and upper-cased.
            quantity: The number of spreads, a positive whole number.
            direction: ``"credit"`` or ``"debit"``.
            price: The net price, in whole cents.
            spread: The legs, at least two, sent in the order given.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument or leg value has a type its rule refuses, such as a ``None``,
                ``bool`` or ``float`` number, a ``spread`` that is a ``str`` or a mapping, a leg
                that isn't a mapping, or a ``datetime`` expiration date; nothing is sent.
            ValueError: An argument or leg is refused, such as fewer than two legs, an unknown leg
                key, a leg giving both ``option_id`` and its contract, a price that isn't a whole
                number of cents, two legs whose lookups found the same option, or a leg by id whose
                option is of another symbol (on an index spread, not on a chain the index lists); no
                order is sent. ``account_number`` isn't one of the listed accounts, or matches two
                of them only when letter case is ignored; no order is sent.
            OptionNotFoundError: No option matches a leg; no order is sent.
            AmbiguousOptionError: Several options match a leg; no order is sent.
            InactiveOptionError: A leg by id with ``effect`` ``"open"`` names an option that isn't
                active; no order is sent.
            NoTradableChainError: ``symbol`` has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know ``symbol``; no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            IncompleteResponseError: A found option has no ``id`` or ``url``, or an opening leg's
                option read by id has no ``state``; no order is sent.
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
    ) -> OptionOrder:
        """Place a credit spread: ``order_option_spread`` with ``direction`` ``"credit"``.

        It is ``order_option_spread`` with the direction fixed: it takes the same legs, follows the
        same rules and returns what that returns. A leg named by id with ``effect`` ``"close"`` is
        taken whatever its option's ``state``, for Robinhood to accept or refuse the order.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest must pass ``time_in_force="gtc"`` (good till cancelled).

        Args:
            symbol: The underlying's symbol; trimmed and upper-cased.
            quantity: The number of spreads, a positive whole number.
            price: The net price, in whole cents.
            spread: The legs, at least two, sent in the order given.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument or leg value has a type its rule refuses, such as a ``None``,
                ``bool`` or ``float`` number, a ``spread`` that is a ``str`` or a mapping, a leg
                that isn't a mapping, or a ``datetime`` expiration date; nothing is sent.
            ValueError: An argument or leg is refused, such as fewer than two legs, an unknown leg
                key, a leg giving both ``option_id`` and its contract, a price that isn't a whole
                number of cents, two legs whose lookups found the same option, or a leg by id whose
                option is of another symbol (on an index spread, not on a chain the index lists); no
                order is sent. ``account_number`` isn't one of the listed accounts, or matches two
                of them only when letter case is ignored; no order is sent.
            OptionNotFoundError: No option matches a leg; no order is sent.
            AmbiguousOptionError: Several options match a leg; no order is sent.
            InactiveOptionError: A leg by id with ``effect`` ``"open"`` names an option that isn't
                active; no order is sent.
            NoTradableChainError: ``symbol`` has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know ``symbol``; no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            IncompleteResponseError: A found option has no ``id`` or ``url``, or an opening leg's
                option read by id has no ``state``; no order is sent.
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
    ) -> OptionOrder:
        """Place a debit spread: ``order_option_spread`` with ``direction`` ``"debit"``.

        It is ``order_option_spread`` with the direction fixed: it takes the same legs, follows the
        same rules and returns what that returns. A leg named by id with ``effect`` ``"close"`` is
        taken whatever its option's ``state``, for Robinhood to accept or refuse the order.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest must pass ``time_in_force="gtc"`` (good till cancelled).

        Args:
            symbol: The underlying's symbol; trimmed and upper-cased.
            quantity: The number of spreads, a positive whole number.
            price: The net price, in whole cents.
            spread: The legs, at least two, sent in the order given.
            account_number: The account to place the order in; ``None`` uses the default account:
                the one Robinhood marks, or the only listed account.
            time_in_force: ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument or leg value has a type its rule refuses, such as a ``None``,
                ``bool`` or ``float`` number, a ``spread`` that is a ``str`` or a mapping, a leg
                that isn't a mapping, or a ``datetime`` expiration date; nothing is sent.
            ValueError: An argument or leg is refused, such as fewer than two legs, an unknown leg
                key, a leg giving both ``option_id`` and its contract, a price that isn't a whole
                number of cents, two legs whose lookups found the same option, or a leg by id whose
                option is of another symbol (on an index spread, not on a chain the index lists); no
                order is sent. ``account_number`` isn't one of the listed accounts, or matches two
                of them only when letter case is ignored; no order is sent.
            OptionNotFoundError: No option matches a leg; no order is sent.
            AmbiguousOptionError: Several options match a leg; no order is sent.
            InactiveOptionError: A leg by id with ``effect`` ``"open"`` names an option that isn't
                active; no order is sent.
            NoTradableChainError: ``symbol`` has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know ``symbol``; no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no order is sent.
            IncompleteResponseError: A found option has no ``id`` or ``url``, or an opening leg's
                option read by id has no ``state``; no order is sent.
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
            )
        )
