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

        Each leg is a mapping that names its option either by ``option_id`` or by its
        contract, not both: ``expiration_date`` (a ``datetime.date`` or a ``"YYYY-MM-DD"``
        string, sent as ``YYYY-MM-DD``; a ``datetime`` is refused, since the day it falls on
        depends on its time zone), ``strike`` (a ``Decimal``, ``str`` or integral number) and
        ``option_type`` (``"call"`` or ``"put"``). Two legs giving the same day, strike and type
        name the same option, whichever form each gives its date in.
        Every leg also gives ``effect`` (``"open"`` or ``"close"``), ``action`` (``"buy"`` or
        ``"sell"``) and ``ratio_quantity`` (a positive whole number of contracts per spread). The
        3.4.16 keys ``expirationDate`` and ``optionType`` are refused, naming their new names,
        and so is any other key. Each leg's option comes from the option lookup, by contract or
        by id, and a leg named by id must be an option of ``symbol``. A leg named by id with
        ``effect`` ``"close"`` is taken whatever its option's ``state``, for Robinhood to accept or
        refuse the order. Without ``account_number``, the order goes to the account Robinhood marks
        as the default.

        The indexes SPX, NDX, VIX, RUT and XSP are taken too. On an index spread, a leg by id
        is accepted when its option is on one of the chains the index lists, whatever its
        chain symbol (an SPX spread takes an SPXW option), at the cost of one ``indexes/`` read;
        a contract leg two of the index's chains list raises ``AmbiguousOptionError``. The net
        price keeps the rule below: a whole number of cents.

        The price is the spread's net price: a positive whole number of cents, with no leg tick
        applied. The library never rounds a price; it sends the one given.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest must pass ``time_in_force="gtc"`` (good till cancelled).

        Every refusal listed under Raises comes before any request, the legs' lookups and the
        account read included, except the two that need the legs' options, which come after the
        lookups and before the account read.

        A failure of the order's POST after it was sent, except a 4xx refusal, doesn't mean nothing
        was placed, and the exception says so: a 5xx, a timeout or a dropped connection in a note,
        an unreadable answer in its message. Read the open orders and the recent order history
        (``get_all_option_orders``) before trying again. An order that filled is no longer open, so
        the open orders alone won't show it.

        Args:
            symbol: The underlying's symbol; trimmed and upper-cased.
            quantity: The number of spreads, a positive whole number.
            direction: ``"credit"`` or ``"debit"``.
            price: The net price, in whole cents.
            spread: The legs, at least two, sent in the order given.
            account_number: The account to place the order in; ``None`` for the default.
            time_in_force: ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: A number of a type the numeric-input rule refuses (``None``, ``bool``,
                ``float``), a choice that isn't a ``str``, a ``spread`` that is a ``str``,
                ``bytes``, a mapping or not iterable, a leg that isn't a mapping, or a leg's
                ``expiration_date`` that is a ``datetime`` or neither a ``datetime.date`` nor a
                ``str``; nothing is sent.
            ValueError: Before any request: fewer than two legs; a renamed or unknown leg key; a
                leg giving both ``option_id`` and its contract, or neither; a missing key; a choice
                outside its values; a ``quantity`` or ``ratio_quantity`` that isn't a positive whole
                number; a price that isn't positive or isn't a whole number of cents; two legs
                naming the same option; a leg's ``expiration_date`` string not written
                ``YYYY-MM-DD`` or naming no day; a leg's ``strike`` or ``option_id`` the lookup
                refuses; a refused ``account_number``. After the lookups, with no account
                read and no order sent: two legs whose lookups found the same option, or a leg by
                id whose option is of another symbol (on an index spread, not on a chain the
                index lists).
            OptionNotFoundError: No option matches a leg; no order is sent. Every lookup error
                reaches the caller unchanged.
            AmbiguousOptionError: Several options match a leg; no order is sent.
            InactiveOptionError: A leg by id with ``effect`` ``"open"`` names an option that isn't
                active; no order is sent.
            NoTradableChainError: ``symbol`` has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know ``symbol``; no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood marks no single account as
                the default; no order is sent.
            IncompleteResponseError: A found option has no ``id`` or ``url``, or an opening leg's
                option read by id has no ``state``; no order is sent.
            RequestFailedError: A request failed. Its kind, such as ``RequestRefusedError`` for an
                error status with Robinhood's answer, ``RequestTimeoutError`` or
                ``ConnectionFailedError``, says how. A failure of the order POST after it was sent,
                such as a 5xx, a read or write timeout or a dropped connection, carries the note
                "The order may have been placed, so read the open orders and the recent order
                history before placing it again." in ``__notes__``; a 4xx refusal and a POST never
                sent, such as a refused connection, carry none. A success reply to the POST that
                can't be read as an order, or has no order id, raises ``UnexpectedResponseError``
                with the status and the reply as ``body``, its message ending with the same advice.
                Only a 401 resends the order POST, once, with the same body and ``ref_id``, after
                the session is renewed.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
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

        It is ``order_option_spread`` with the direction fixed, and returns what that returns.

        Each leg is a mapping that names its option either by ``option_id`` or by its
        contract, not both: ``expiration_date`` (a ``datetime.date`` or a ``"YYYY-MM-DD"``
        string, sent as ``YYYY-MM-DD``; a ``datetime`` is refused, since the day it falls on
        depends on its time zone), ``strike`` (a ``Decimal``, ``str`` or integral number) and
        ``option_type`` (``"call"`` or ``"put"``). Two legs giving the same day, strike and type
        name the same option, whichever form each gives its date in.
        Every leg also gives ``effect`` (``"open"`` or ``"close"``), ``action`` (``"buy"`` or
        ``"sell"``) and ``ratio_quantity`` (a positive whole number of contracts per spread). The
        3.4.16 keys ``expirationDate`` and ``optionType`` are refused, naming their new names,
        and so is any other key. Each leg's option comes from the option lookup, by contract or
        by id, and a leg named by id must be an option of ``symbol``. A leg named by id with
        ``effect`` ``"close"`` is taken whatever its option's ``state``, for Robinhood to accept or
        refuse the order. Without ``account_number``, the order goes to the account Robinhood marks
        as the default.

        The indexes SPX, NDX, VIX, RUT and XSP are taken too. On an index spread, a leg by id
        is accepted when its option is on one of the chains the index lists, whatever its
        chain symbol (an SPX spread takes an SPXW option), at the cost of one ``indexes/`` read;
        a contract leg two of the index's chains list raises ``AmbiguousOptionError``. The net
        price keeps the rule below: a whole number of cents.

        The price is the spread's net price: a positive whole number of cents, with no leg tick
        applied. The library never rounds a price; it sends the one given.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest must pass ``time_in_force="gtc"`` (good till cancelled).

        Every refusal listed under Raises comes before any request, the legs' lookups and the
        account read included, except the two that need the legs' options, which come after the
        lookups and before the account read.

        A failure of the order's POST after it was sent, except a 4xx refusal, doesn't mean nothing
        was placed, and the exception says so: a 5xx, a timeout or a dropped connection in a note,
        an unreadable answer in its message. Read the open orders and the recent order history
        (``get_all_option_orders``) before trying again. An order that filled is no longer open, so
        the open orders alone won't show it.

        Args:
            symbol: The underlying's symbol; trimmed and upper-cased.
            quantity: The number of spreads, a positive whole number.
            price: The net price, in whole cents.
            spread: The legs, at least two, sent in the order given.
            account_number: The account to place the order in; ``None`` for the default.
            time_in_force: ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: A number of a type the numeric-input rule refuses (``None``, ``bool``,
                ``float``), a choice that isn't a ``str``, a ``spread`` that is a ``str``,
                ``bytes``, a mapping or not iterable, a leg that isn't a mapping, or a leg's
                ``expiration_date`` that is a ``datetime`` or neither a ``datetime.date`` nor a
                ``str``; nothing is sent.
            ValueError: Before any request: fewer than two legs; a renamed or unknown leg key; a
                leg giving both ``option_id`` and its contract, or neither; a missing key; a choice
                outside its values; a ``quantity`` or ``ratio_quantity`` that isn't a positive whole
                number; a price that isn't positive or isn't a whole number of cents; two legs
                naming the same option; a leg's ``expiration_date`` string not written
                ``YYYY-MM-DD`` or naming no day; a leg's ``strike`` or ``option_id`` the lookup
                refuses; a refused ``account_number``. After the lookups, with no account
                read and no order sent: two legs whose lookups found the same option, or a leg by
                id whose option is of another symbol (on an index spread, not on a chain the
                index lists).
            OptionNotFoundError: No option matches a leg; no order is sent. Every lookup error
                reaches the caller unchanged.
            AmbiguousOptionError: Several options match a leg; no order is sent.
            InactiveOptionError: A leg by id with ``effect`` ``"open"`` names an option that isn't
                active; no order is sent.
            NoTradableChainError: ``symbol`` has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know ``symbol``; no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood marks no single account as
                the default; no order is sent.
            IncompleteResponseError: A found option has no ``id`` or ``url``, or an opening leg's
                option read by id has no ``state``; no order is sent.
            RequestFailedError: A request failed. Its kind, such as ``RequestRefusedError`` for an
                error status with Robinhood's answer, ``RequestTimeoutError`` or
                ``ConnectionFailedError``, says how. A failure of the order POST after it was sent,
                such as a 5xx, a read or write timeout or a dropped connection, carries the note
                "The order may have been placed, so read the open orders and the recent order
                history before placing it again." in ``__notes__``; a 4xx refusal and a POST never
                sent, such as a refused connection, carry none. A success reply to the POST that
                can't be read as an order, or has no order id, raises ``UnexpectedResponseError``
                with the status and the reply as ``body``, its message ending with the same advice.
                Only a 401 resends the order POST, once, with the same body and ``ref_id``, after
                the session is renewed.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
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

        It is ``order_option_spread`` with the direction fixed, and returns what that returns.

        Each leg is a mapping that names its option either by ``option_id`` or by its
        contract, not both: ``expiration_date`` (a ``datetime.date`` or a ``"YYYY-MM-DD"``
        string, sent as ``YYYY-MM-DD``; a ``datetime`` is refused, since the day it falls on
        depends on its time zone), ``strike`` (a ``Decimal``, ``str`` or integral number) and
        ``option_type`` (``"call"`` or ``"put"``). Two legs giving the same day, strike and type
        name the same option, whichever form each gives its date in.
        Every leg also gives ``effect`` (``"open"`` or ``"close"``), ``action`` (``"buy"`` or
        ``"sell"``) and ``ratio_quantity`` (a positive whole number of contracts per spread). The
        3.4.16 keys ``expirationDate`` and ``optionType`` are refused, naming their new names,
        and so is any other key. Each leg's option comes from the option lookup, by contract or
        by id, and a leg named by id must be an option of ``symbol``. A leg named by id with
        ``effect`` ``"close"`` is taken whatever its option's ``state``, for Robinhood to accept or
        refuse the order. Without ``account_number``, the order goes to the account Robinhood marks
        as the default.

        The indexes SPX, NDX, VIX, RUT and XSP are taken too. On an index spread, a leg by id
        is accepted when its option is on one of the chains the index lists, whatever its
        chain symbol (an SPX spread takes an SPXW option), at the cost of one ``indexes/`` read;
        a contract leg two of the index's chains list raises ``AmbiguousOptionError``. The net
        price keeps the rule below: a whole number of cents.

        The price is the spread's net price: a positive whole number of cents, with no leg tick
        applied. The library never rounds a price; it sends the one given.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest must pass ``time_in_force="gtc"`` (good till cancelled).

        Every refusal listed under Raises comes before any request, the legs' lookups and the
        account read included, except the two that need the legs' options, which come after the
        lookups and before the account read.

        A failure of the order's POST after it was sent, except a 4xx refusal, doesn't mean nothing
        was placed, and the exception says so: a 5xx, a timeout or a dropped connection in a note,
        an unreadable answer in its message. Read the open orders and the recent order history
        (``get_all_option_orders``) before trying again. An order that filled is no longer open, so
        the open orders alone won't show it.

        Args:
            symbol: The underlying's symbol; trimmed and upper-cased.
            quantity: The number of spreads, a positive whole number.
            price: The net price, in whole cents.
            spread: The legs, at least two, sent in the order given.
            account_number: The account to place the order in; ``None`` for the default.
            time_in_force: ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: A number of a type the numeric-input rule refuses (``None``, ``bool``,
                ``float``), a choice that isn't a ``str``, a ``spread`` that is a ``str``,
                ``bytes``, a mapping or not iterable, a leg that isn't a mapping, or a leg's
                ``expiration_date`` that is a ``datetime`` or neither a ``datetime.date`` nor a
                ``str``; nothing is sent.
            ValueError: Before any request: fewer than two legs; a renamed or unknown leg key; a
                leg giving both ``option_id`` and its contract, or neither; a missing key; a choice
                outside its values; a ``quantity`` or ``ratio_quantity`` that isn't a positive whole
                number; a price that isn't positive or isn't a whole number of cents; two legs
                naming the same option; a leg's ``expiration_date`` string not written
                ``YYYY-MM-DD`` or naming no day; a leg's ``strike`` or ``option_id`` the lookup
                refuses; a refused ``account_number``. After the lookups, with no account
                read and no order sent: two legs whose lookups found the same option, or a leg by
                id whose option is of another symbol (on an index spread, not on a chain the
                index lists).
            OptionNotFoundError: No option matches a leg; no order is sent. Every lookup error
                reaches the caller unchanged.
            AmbiguousOptionError: Several options match a leg; no order is sent.
            InactiveOptionError: A leg by id with ``effect`` ``"open"`` names an option that isn't
                active; no order is sent.
            NoTradableChainError: ``symbol`` has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know ``symbol``; no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood marks no single account as
                the default; no order is sent.
            IncompleteResponseError: A found option has no ``id`` or ``url``, or an opening leg's
                option read by id has no ``state``; no order is sent.
            RequestFailedError: A request failed. Its kind, such as ``RequestRefusedError`` for an
                error status with Robinhood's answer, ``RequestTimeoutError`` or
                ``ConnectionFailedError``, says how. A failure of the order POST after it was sent,
                such as a 5xx, a read or write timeout or a dropped connection, carries the note
                "The order may have been placed, so read the open orders and the recent order
                history before placing it again." in ``__notes__``; a 4xx refusal and a POST never
                sent, such as a refused connection, carry none. A success reply to the POST that
                can't be read as an order, or has no order id, raises ``UnexpectedResponseError``
                with the status and the reply as ``body``, its message ending with the same advice.
                Only a 401 resends the order POST, once, with the same body and ``ref_id``, after
                the session is renewed.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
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

        Each leg is a mapping that names its option either by ``option_id`` or by its
        contract, not both: ``expiration_date`` (a ``datetime.date`` or a ``"YYYY-MM-DD"``
        string, sent as ``YYYY-MM-DD``; a ``datetime`` is refused, since the day it falls on
        depends on its time zone), ``strike`` (a ``Decimal``, ``str`` or integral number) and
        ``option_type`` (``"call"`` or ``"put"``). Two legs giving the same day, strike and type
        name the same option, whichever form each gives its date in.
        Every leg also gives ``effect`` (``"open"`` or ``"close"``), ``action`` (``"buy"`` or
        ``"sell"``) and ``ratio_quantity`` (a positive whole number of contracts per spread). The
        3.4.16 keys ``expirationDate`` and ``optionType`` are refused, naming their new names,
        and so is any other key. Each leg's option comes from the option lookup, by contract or
        by id, and a leg named by id must be an option of ``symbol``. A leg named by id with
        ``effect`` ``"close"`` is taken whatever its option's ``state``, for Robinhood to accept or
        refuse the order. Without ``account_number``, the order goes to the account Robinhood marks
        as the default.

        The indexes SPX, NDX, VIX, RUT and XSP are taken too. On an index spread, a leg by id
        is accepted when its option is on one of the chains the index lists, whatever its
        chain symbol (an SPX spread takes an SPXW option), at the cost of one ``indexes/`` read;
        a contract leg two of the index's chains list raises ``AmbiguousOptionError``. The net
        price keeps the rule below: a whole number of cents.

        The price is the spread's net price: a positive whole number of cents, with no leg tick
        applied. The library never rounds a price; it sends the one given.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest must pass ``time_in_force="gtc"`` (good till cancelled).

        Every refusal listed under Raises comes before any request, the legs' lookups and the
        account read included, except the two that need the legs' options, which come after the
        lookups and before the account read.

        A failure of the order's POST after it was sent, except a 4xx refusal, doesn't mean nothing
        was placed, and the exception says so: a 5xx, a timeout or a dropped connection in a note,
        an unreadable answer in its message. Read the open orders and the recent order history
        (``get_all_option_orders``) before trying again. An order that filled is no longer open, so
        the open orders alone won't show it.

        Args:
            symbol: The underlying's symbol; trimmed and upper-cased.
            quantity: The number of spreads, a positive whole number.
            direction: ``"credit"`` or ``"debit"``.
            price: The net price, in whole cents.
            spread: The legs, at least two, sent in the order given.
            account_number: The account to place the order in; ``None`` for the default.
            time_in_force: ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: A number of a type the numeric-input rule refuses (``None``, ``bool``,
                ``float``), a choice that isn't a ``str``, a ``spread`` that is a ``str``,
                ``bytes``, a mapping or not iterable, a leg that isn't a mapping, or a leg's
                ``expiration_date`` that is a ``datetime`` or neither a ``datetime.date`` nor a
                ``str``; nothing is sent.
            ValueError: Before any request: fewer than two legs; a renamed or unknown leg key; a
                leg giving both ``option_id`` and its contract, or neither; a missing key; a choice
                outside its values; a ``quantity`` or ``ratio_quantity`` that isn't a positive whole
                number; a price that isn't positive or isn't a whole number of cents; two legs
                naming the same option; a leg's ``expiration_date`` string not written
                ``YYYY-MM-DD`` or naming no day; a leg's ``strike`` or ``option_id`` the lookup
                refuses; a refused ``account_number``. After the lookups, with no account
                read and no order sent: two legs whose lookups found the same option, or a leg by
                id whose option is of another symbol (on an index spread, not on a chain the
                index lists).
            OptionNotFoundError: No option matches a leg; no order is sent. Every lookup error
                reaches the caller unchanged.
            AmbiguousOptionError: Several options match a leg; no order is sent.
            InactiveOptionError: A leg by id with ``effect`` ``"open"`` names an option that isn't
                active; no order is sent.
            NoTradableChainError: ``symbol`` has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know ``symbol``; no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood marks no single account as
                the default; no order is sent.
            IncompleteResponseError: A found option has no ``id`` or ``url``, or an opening leg's
                option read by id has no ``state``; no order is sent.
            RequestFailedError: A request failed. Its kind, such as ``RequestRefusedError`` for an
                error status with Robinhood's answer, ``RequestTimeoutError`` or
                ``ConnectionFailedError``, says how. A failure of the order POST after it was sent,
                such as a 5xx, a read or write timeout or a dropped connection, carries the note
                "The order may have been placed, so read the open orders and the recent order
                history before placing it again." in ``__notes__``; a 4xx refusal and a POST never
                sent, such as a refused connection, carry none. A success reply to the POST that
                can't be read as an order, or has no order id, raises ``UnexpectedResponseError``
                with the status and the reply as ``body``, its message ending with the same advice.
                Only a 401 resends the order POST, once, with the same body and ``ref_id``, after
                the session is renewed.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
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

        It is ``order_option_spread`` with the direction fixed, and returns what that returns.

        Each leg is a mapping that names its option either by ``option_id`` or by its
        contract, not both: ``expiration_date`` (a ``datetime.date`` or a ``"YYYY-MM-DD"``
        string, sent as ``YYYY-MM-DD``; a ``datetime`` is refused, since the day it falls on
        depends on its time zone), ``strike`` (a ``Decimal``, ``str`` or integral number) and
        ``option_type`` (``"call"`` or ``"put"``). Two legs giving the same day, strike and type
        name the same option, whichever form each gives its date in.
        Every leg also gives ``effect`` (``"open"`` or ``"close"``), ``action`` (``"buy"`` or
        ``"sell"``) and ``ratio_quantity`` (a positive whole number of contracts per spread). The
        3.4.16 keys ``expirationDate`` and ``optionType`` are refused, naming their new names,
        and so is any other key. Each leg's option comes from the option lookup, by contract or
        by id, and a leg named by id must be an option of ``symbol``. A leg named by id with
        ``effect`` ``"close"`` is taken whatever its option's ``state``, for Robinhood to accept or
        refuse the order. Without ``account_number``, the order goes to the account Robinhood marks
        as the default.

        The indexes SPX, NDX, VIX, RUT and XSP are taken too. On an index spread, a leg by id
        is accepted when its option is on one of the chains the index lists, whatever its
        chain symbol (an SPX spread takes an SPXW option), at the cost of one ``indexes/`` read;
        a contract leg two of the index's chains list raises ``AmbiguousOptionError``. The net
        price keeps the rule below: a whole number of cents.

        The price is the spread's net price: a positive whole number of cents, with no leg tick
        applied. The library never rounds a price; it sends the one given.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest must pass ``time_in_force="gtc"`` (good till cancelled).

        Every refusal listed under Raises comes before any request, the legs' lookups and the
        account read included, except the two that need the legs' options, which come after the
        lookups and before the account read.

        A failure of the order's POST after it was sent, except a 4xx refusal, doesn't mean nothing
        was placed, and the exception says so: a 5xx, a timeout or a dropped connection in a note,
        an unreadable answer in its message. Read the open orders and the recent order history
        (``get_all_option_orders``) before trying again. An order that filled is no longer open, so
        the open orders alone won't show it.

        Args:
            symbol: The underlying's symbol; trimmed and upper-cased.
            quantity: The number of spreads, a positive whole number.
            price: The net price, in whole cents.
            spread: The legs, at least two, sent in the order given.
            account_number: The account to place the order in; ``None`` for the default.
            time_in_force: ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: A number of a type the numeric-input rule refuses (``None``, ``bool``,
                ``float``), a choice that isn't a ``str``, a ``spread`` that is a ``str``,
                ``bytes``, a mapping or not iterable, a leg that isn't a mapping, or a leg's
                ``expiration_date`` that is a ``datetime`` or neither a ``datetime.date`` nor a
                ``str``; nothing is sent.
            ValueError: Before any request: fewer than two legs; a renamed or unknown leg key; a
                leg giving both ``option_id`` and its contract, or neither; a missing key; a choice
                outside its values; a ``quantity`` or ``ratio_quantity`` that isn't a positive whole
                number; a price that isn't positive or isn't a whole number of cents; two legs
                naming the same option; a leg's ``expiration_date`` string not written
                ``YYYY-MM-DD`` or naming no day; a leg's ``strike`` or ``option_id`` the lookup
                refuses; a refused ``account_number``. After the lookups, with no account
                read and no order sent: two legs whose lookups found the same option, or a leg by
                id whose option is of another symbol (on an index spread, not on a chain the
                index lists).
            OptionNotFoundError: No option matches a leg; no order is sent. Every lookup error
                reaches the caller unchanged.
            AmbiguousOptionError: Several options match a leg; no order is sent.
            InactiveOptionError: A leg by id with ``effect`` ``"open"`` names an option that isn't
                active; no order is sent.
            NoTradableChainError: ``symbol`` has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know ``symbol``; no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood marks no single account as
                the default; no order is sent.
            IncompleteResponseError: A found option has no ``id`` or ``url``, or an opening leg's
                option read by id has no ``state``; no order is sent.
            RequestFailedError: A request failed. Its kind, such as ``RequestRefusedError`` for an
                error status with Robinhood's answer, ``RequestTimeoutError`` or
                ``ConnectionFailedError``, says how. A failure of the order POST after it was sent,
                such as a 5xx, a read or write timeout or a dropped connection, carries the note
                "The order may have been placed, so read the open orders and the recent order
                history before placing it again." in ``__notes__``; a 4xx refusal and a POST never
                sent, such as a refused connection, carry none. A success reply to the POST that
                can't be read as an order, or has no order id, raises ``UnexpectedResponseError``
                with the status and the reply as ``body``, its message ending with the same advice.
                Only a 401 resends the order POST, once, with the same body and ``ref_id``, after
                the session is renewed.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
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

        It is ``order_option_spread`` with the direction fixed, and returns what that returns.

        Each leg is a mapping that names its option either by ``option_id`` or by its
        contract, not both: ``expiration_date`` (a ``datetime.date`` or a ``"YYYY-MM-DD"``
        string, sent as ``YYYY-MM-DD``; a ``datetime`` is refused, since the day it falls on
        depends on its time zone), ``strike`` (a ``Decimal``, ``str`` or integral number) and
        ``option_type`` (``"call"`` or ``"put"``). Two legs giving the same day, strike and type
        name the same option, whichever form each gives its date in.
        Every leg also gives ``effect`` (``"open"`` or ``"close"``), ``action`` (``"buy"`` or
        ``"sell"``) and ``ratio_quantity`` (a positive whole number of contracts per spread). The
        3.4.16 keys ``expirationDate`` and ``optionType`` are refused, naming their new names,
        and so is any other key. Each leg's option comes from the option lookup, by contract or
        by id, and a leg named by id must be an option of ``symbol``. A leg named by id with
        ``effect`` ``"close"`` is taken whatever its option's ``state``, for Robinhood to accept or
        refuse the order. Without ``account_number``, the order goes to the account Robinhood marks
        as the default.

        The indexes SPX, NDX, VIX, RUT and XSP are taken too. On an index spread, a leg by id
        is accepted when its option is on one of the chains the index lists, whatever its
        chain symbol (an SPX spread takes an SPXW option), at the cost of one ``indexes/`` read;
        a contract leg two of the index's chains list raises ``AmbiguousOptionError``. The net
        price keeps the rule below: a whole number of cents.

        The price is the spread's net price: a positive whole number of cents, with no leg tick
        applied. The library never rounds a price; it sends the one given.

        With the default ``"gfd"`` (good for the day), an order that hasn't filled expires at the
        close, so an order meant to rest must pass ``time_in_force="gtc"`` (good till cancelled).

        Every refusal listed under Raises comes before any request, the legs' lookups and the
        account read included, except the two that need the legs' options, which come after the
        lookups and before the account read.

        A failure of the order's POST after it was sent, except a 4xx refusal, doesn't mean nothing
        was placed, and the exception says so: a 5xx, a timeout or a dropped connection in a note,
        an unreadable answer in its message. Read the open orders and the recent order history
        (``get_all_option_orders``) before trying again. An order that filled is no longer open, so
        the open orders alone won't show it.

        Args:
            symbol: The underlying's symbol; trimmed and upper-cased.
            quantity: The number of spreads, a positive whole number.
            price: The net price, in whole cents.
            spread: The legs, at least two, sent in the order given.
            account_number: The account to place the order in; ``None`` for the default.
            time_in_force: ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.

        Returns:
            The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: A number of a type the numeric-input rule refuses (``None``, ``bool``,
                ``float``), a choice that isn't a ``str``, a ``spread`` that is a ``str``,
                ``bytes``, a mapping or not iterable, a leg that isn't a mapping, or a leg's
                ``expiration_date`` that is a ``datetime`` or neither a ``datetime.date`` nor a
                ``str``; nothing is sent.
            ValueError: Before any request: fewer than two legs; a renamed or unknown leg key; a
                leg giving both ``option_id`` and its contract, or neither; a missing key; a choice
                outside its values; a ``quantity`` or ``ratio_quantity`` that isn't a positive whole
                number; a price that isn't positive or isn't a whole number of cents; two legs
                naming the same option; a leg's ``expiration_date`` string not written
                ``YYYY-MM-DD`` or naming no day; a leg's ``strike`` or ``option_id`` the lookup
                refuses; a refused ``account_number``. After the lookups, with no account
                read and no order sent: two legs whose lookups found the same option, or a leg by
                id whose option is of another symbol (on an index spread, not on a chain the
                index lists).
            OptionNotFoundError: No option matches a leg; no order is sent. Every lookup error
                reaches the caller unchanged.
            AmbiguousOptionError: Several options match a leg; no order is sent.
            InactiveOptionError: A leg by id with ``effect`` ``"open"`` names an option that isn't
                active; no order is sent.
            NoTradableChainError: ``symbol`` has no tradable option chain; no order is sent.
            UnknownSymbolError: Robinhood doesn't know ``symbol``; no order is sent.
            DefaultAccountError: Without ``account_number``, Robinhood marks no single account as
                the default; no order is sent.
            IncompleteResponseError: A found option has no ``id`` or ``url``, or an opening leg's
                option read by id has no ``state``; no order is sent.
            RequestFailedError: A request failed. Its kind, such as ``RequestRefusedError`` for an
                error status with Robinhood's answer, ``RequestTimeoutError`` or
                ``ConnectionFailedError``, says how. A failure of the order POST after it was sent,
                such as a 5xx, a read or write timeout or a dropped connection, carries the note
                "The order may have been placed, so read the open orders and the recent order
                history before placing it again." in ``__notes__``; a 4xx refusal and a POST never
                sent, such as a refused connection, carry none. A success reply to the POST that
                can't be read as an order, or has no order id, raises ``UnexpectedResponseError``
                with the status and the reply as ``body``, its message ending with the same advice.
                Only a 401 resends the order POST, once, with the same body and ``ref_id``, after
                the session is renewed.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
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
