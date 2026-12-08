"""The crypto methods of ``Client`` and ``AsyncClient``: each guarded, over one routine.

The two mixins hold the same methods with the same docstrings, and nothing else, so the
clients' member check finds no helper to clash with.
"""

from decimal import Decimal

from greenrobin_stocks._core import AsyncCore, SyncCore, requires_login
from greenrobin_stocks._crypto.history import (
    cancel_open_orders,
    cancel_order,
    read_open_orders,
    read_order,
    read_orders,
)
from greenrobin_stocks._crypto.models import (
    CryptoAccount,
    CryptoHistoricalBar,
    CryptoOrder,
    CryptoPosition,
    CryptoQuote,
    CurrencyPair,
)
from greenrobin_stocks._crypto.placement import place_order
from greenrobin_stocks._crypto.reads import (
    checked_crypto_id,
    read_account,
    read_historicals,
    read_open_positions,
    read_pair_by_id,
    read_pair_by_symbol,
    read_pair_id,
    read_pairs,
    read_positions,
    read_quote,
    read_quote_by_id,
)


class SyncMethods(SyncCore):
    """The crypto methods on ``Client``."""

    @requires_login
    def load_crypto_profile(self) -> CryptoAccount | None:
        """Read the login's crypto account.

        Returns:
            The crypto account, or ``None`` when the login has no crypto account.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(read_account(self._state))

    @requires_login
    def get_crypto_currency_pairs(self) -> list[CurrencyPair]:
        """Read every crypto currency pair, with its exact order increments.

        Returns:
            Every pair, in Robinhood's order, from every page; ``[]`` when there are none.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(read_pairs(self._state))

    @requires_login
    def get_crypto_info(self, symbol: str) -> CurrencyPair:
        """Read the currency pair of one crypto asset, matched by its asset code.

        Every call reads the pairs again; nothing is remembered. Every listed pair's asset code
        is read, and only the pair found is built, so another pair's other fields don't stop it.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, in any case, surrounding spaces
                ignored.

        Returns:
            The first pair, in Robinhood's order, whose asset currency's code is the symbol.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: A listed pair isn't a JSON object, or its asset code can't
                be read, or the pair found holds a value a field can't read.
            UnknownCryptoPairError: No pair has the symbol as its asset code.
            TypeError: ``symbol`` isn't a ``str``; nothing is sent.
            ValueError: ``symbol`` is empty once trimmed; nothing is sent.
        """
        return self._run(read_pair_by_symbol(self._state, symbol))

    @requires_login
    def get_crypto_info_by_id(self, crypto_id: str) -> CurrencyPair:
        """Read the currency pair with one pair id.

        It reads the pairs list and picks the pair with that id; every call reads it again.
        The id is only compared with the pairs read, never sent. Every listed pair's id is
        read, and only the pair found is built, so another pair's other fields don't stop it.

        Args:
            crypto_id: The pair's id, as ``get_crypto_id`` returns it.

        Returns:
            The pair with that id.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: A listed pair isn't a JSON object, or its id isn't a
                hyphenated UUID, or the pair found holds a value a field can't read.
            UnknownCryptoPairError: No pair has the id.
            TypeError: ``crypto_id`` isn't a ``str``; nothing is sent.
        """
        return self._run(read_pair_by_id(self._state, crypto_id))

    @requires_login
    def get_crypto_id(self, symbol: str) -> str:
        """Read the pair id of one crypto asset, matched by its asset code.

        Every call reads the pairs again; nothing is remembered. Every listed pair's asset code
        is read, and only the pair found is built, so another pair's other fields don't stop it.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, in any case, surrounding spaces
                ignored.

        Returns:
            The id of the pair ``get_crypto_info`` finds.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: A listed pair isn't a JSON object, or its asset code can't
                be read, or the pair found holds a value a field can't read.
            UnknownCryptoPairError: No pair has the symbol as its asset code.
            TypeError: ``symbol`` isn't a ``str``; nothing is sent.
            ValueError: ``symbol`` is empty once trimmed; nothing is sent.
            UnexpectedResponseError: The pair found has no id, an answer the read can't use.
                An order on that pair raises ``UnusableCryptoDataError`` instead, the one error
                the order methods give for data that can't place an order.
        """
        return self._run(read_pair_id(self._state, symbol))

    @requires_login
    def get_crypto_quote(self, symbol: str) -> CryptoQuote:
        """Read the quote of one crypto asset, matched by its asset code.

        It reads the pairs to find the pair's id, then its quote; an unknown symbol sends no
        quote request. Every listed pair's asset code is read, and only the pair found is
        built, so another pair's other fields don't stop it.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, in any case, surrounding spaces
                ignored.

        Returns:
            The quote of the pair ``get_crypto_info`` finds.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: A listed pair isn't a JSON object, or its asset code can't
                be read, or the pair found or the quote holds a value a field can't read.
            UnknownCryptoPairError: No pair has the symbol as its asset code.
            TypeError: ``symbol`` isn't a ``str``; nothing is sent.
            ValueError: ``symbol`` is empty once trimmed; nothing is sent.
            UnexpectedResponseError: The pair found has no id.
        """
        return self._run(read_quote(self._state, symbol))

    @requires_login
    def get_crypto_quote_from_id(self, crypto_id: str) -> CryptoQuote:
        """Read the quote of the currency pair with one pair id.

        Args:
            crypto_id: The pair's id, as ``get_crypto_id`` returns it.

        Returns:
            The pair's quote.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            TypeError: ``crypto_id`` isn't a ``str``; nothing is sent.
            ValueError: ``crypto_id`` is empty or holds a character other than an ASCII
                letter, a digit or ``-``; nothing is sent.
        """
        return self._run(read_quote_by_id(self._state, checked_crypto_id(crypto_id)))

    @requires_login
    def get_crypto_historicals(
        self, symbol: str, *, interval: str = "hour", span: str = "week", bounds: str = "24_7"
    ) -> list[CryptoHistoricalBar]:
        """Read the historical bars of one crypto asset, matched by its asset code.

        The arguments are checked before any request, the pairs read included. It reads the
        pairs to find the pair's id, then its historicals; an unknown symbol sends no
        historicals request. Every listed pair's asset code is read, and only the pair found
        is built, so another pair's other fields don't stop it.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, in any case, surrounding spaces
                ignored.
            interval: Each bar's length: ``minute``, ``15second``, ``5minute``,
                ``10minute``, ``hour``, ``day`` or ``week``.
            span: How far back the bars go: ``hour``, ``day``, ``week``, ``month``,
                ``3month``, ``year`` or ``5year``.
            bounds: Which hours the bars cover: ``24_7``, ``extended``, ``regular`` or
                ``trading``. ``extended`` and ``trading`` need ``span="day"``.

        Returns:
            One bar per data point, in Robinhood's order, each carrying the answer's
            symbol; ``[]`` when the answer holds no data point.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: A listed pair isn't a JSON object, or its asset code can't
                be read, or the pair found or the historicals answer holds a value a field
                can't read.
            UnknownCryptoPairError: No pair has the symbol as its asset code.
            TypeError: ``symbol`` isn't a ``str``; nothing is sent.
            ValueError: ``symbol`` is empty once trimmed; nothing is sent. An ``interval``,
                ``span`` or ``bounds`` outside its list, or ``extended`` or ``trading`` bounds
                with another span, also raises it; nothing is sent.
            UnexpectedResponseError: The pair found has no id, or the answer has no
                ``data_points`` list.
        """
        return self._run(
            read_historicals(self._state, symbol, interval=interval, span=span, bounds=bounds)
        )

    @requires_login
    def get_crypto_positions(self) -> list[CryptoPosition]:
        """Read every crypto position, zero quantities included.

        Returns:
            Every position, in Robinhood's order, from every page; ``[]`` when there are
            none.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(read_positions(self._state))

    @requires_login
    def get_open_crypto_positions(self) -> list[CryptoPosition]:
        """Read the crypto positions still held: those with a non-zero quantity.

        It asks Robinhood with ``nonzero=true``, and also drops any position whose quantity
        is zero or absent, in case Robinhood ignores the parameter.

        Returns:
            The positions held, in Robinhood's order, from every page; ``[]`` when there
            are none.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(read_open_positions(self._state))

    @requires_login
    def order_buy_crypto_by_quantity(
        self, symbol: str, quantity: Decimal | str | int, *, time_in_force: str = "gtc"
    ) -> CryptoOrder | None:
        """Place a market order to buy a quantity of a crypto asset.

        It sends, in this order: the crypto account read, the currency pairs read, the quote read
        for the pair, then one POST of the order. With no crypto account it raises
        ``NoCryptoAccountError`` after the account read and sends nothing else.

        The quantity you give is sent exactly as written; one off the pair's quantity increment
        (``min_order_quantity_increment``) is refused with ``ValueError``, never rounded.

        The price sent is the ask rounded up to the pair's price increment, so the price sent never
        makes the order stricter than the quote; Robinhood sets the fill price.

        The order's POST is never resent after a timeout, a lost connection or any answer but
        a 401, which gets one resend, with the same ``ref_id``, once the session is renewed.
        When a call raises a ``RequestFailedError``, read the open orders
        (``get_all_open_crypto_orders``) and the recent order history (``get_all_crypto_orders``)
        before placing it again, because an order that filled meanwhile is no longer open.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, in any case, surrounding spaces ignored.
            quantity: The quantity to buy, a ``Decimal``, a ``str`` or an ``int``, greater than zero
                and a whole multiple of the pair's quantity step.
            time_in_force: The time in force, ``"gtc"`` (good till cancelled) by default and the
                only value crypto orders accept, in any case, surrounding spaces ignored; it is
                sent as ``"gtc"``.

        Returns:
            The order as Robinhood answered it, a ``CryptoOrder``, or ``None`` when Robinhood
            accepted the order with a reply that has no body: the order is placed, and its id is
            read from the open orders, or from the order history once it has filled. Don't
            place it again.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``time_in_force`` isn't a ``str``, an option is passed by
                position, or a number is a ``bool``, a ``float`` or any type other than
                ``Decimal``, ``str`` or an integral type such as ``int``; nothing is sent.
            ValueError: A number is malformed, not finite, zero or negative, ``symbol`` is empty
                once trimmed, or ``time_in_force`` is anything but ``"gtc"``; nothing is sent. A
                quantity off the pair's increment raises it after the account and pairs reads; no
                quote or order is sent.
            NoCryptoAccountError: The login has no crypto account, raised after the account read;
                nothing else is sent.
            UnknownCryptoPairError: No pair has the symbol as its asset code; no order is sent.
            UnusableCryptoDataError: Robinhood's account, pair or quote data can't place the order;
                no order is sent.
            RequestFailedError: A request failed, the order's POST included: its kind, such as
                ``RequestRefusedError`` for a 4xx refusal or a 5xx, with Robinhood's status and
                body, ``RequestTimeoutError`` or ``ConnectionFailedError``, says how. A failure of
                the POST after it was sent, such as a 5xx, a read or write timeout or a dropped
                connection, carries the note "The order may have been placed, so read the open
                orders and the recent order history before placing it again." in ``__notes__``; a
                4xx refusal and a POST never sent, such as a refused connection, carry none. A reply
                to the POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError``, with the reply as ``body``. Only a 401 resends the
                POST.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
        """
        return self._run(
            place_order(
                self._state,
                symbol,
                quantity,
                "buy",
                amount_name="quantity",
                amount_in="quantity",
                limit_price=None,
                limit_required=False,
                time_in_force=time_in_force,
            )
        )

    @requires_login
    def order_buy_crypto_by_price(
        self, symbol: str, amount_in_dollars: Decimal | str | int, *, time_in_force: str = "gtc"
    ) -> CryptoOrder | None:
        """Place a market order to buy a dollar amount of a crypto asset.

        It sends, in this order: the crypto account read, the currency pairs read, the quote read
        for the pair, then one POST of the order. With no crypto account it raises
        ``NoCryptoAccountError`` after the account read and sends nothing else.

        The price sent is the ask rounded up to the pair's price increment, so the price sent never
        makes the order stricter than the quote; Robinhood sets the fill price.

        The quantity sent is the dollar amount divided by the reference price, rounded up to the
        pair's quantity step: never under the amount, and over it by less than one quantity step at
        the reference price, which is the ask as read.

        The order's POST is never resent after a timeout, a lost connection or any answer but
        a 401, which gets one resend, with the same ``ref_id``, once the session is renewed.
        When a call raises a ``RequestFailedError``, read the open orders
        (``get_all_open_crypto_orders``) and the recent order history (``get_all_crypto_orders``)
        before placing it again, because an order that filled meanwhile is no longer open.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, in any case, surrounding spaces ignored.
            amount_in_dollars: The dollar amount to buy, a ``Decimal``, a ``str`` or an ``int``,
                greater than zero.
            time_in_force: The time in force, ``"gtc"`` (good till cancelled) by default and the
                only value crypto orders accept, in any case, surrounding spaces ignored; it is
                sent as ``"gtc"``.

        Returns:
            The order as Robinhood answered it, a ``CryptoOrder``, or ``None`` when Robinhood
            accepted the order with a reply that has no body: the order is placed, and its id is
            read from the open orders, or from the order history once it has filled. Don't
            place it again.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``time_in_force`` isn't a ``str``, an option is passed by
                position, or a number is a ``bool``, a ``float`` or any type other than
                ``Decimal``, ``str`` or an integral type such as ``int``; nothing is sent.
            ValueError: A number is malformed, not finite, zero or negative, ``symbol`` is empty
                once trimmed, or ``time_in_force`` is anything but ``"gtc"``; nothing is sent. An
                ``amount_in_dollars`` too large for the price, whose quantity is too long to send,
                raises it after the account, pairs and quote reads; no order is sent.
            NoCryptoAccountError: The login has no crypto account, raised after the account read;
                nothing else is sent.
            UnknownCryptoPairError: No pair has the symbol as its asset code; no order is sent.
            UnusableCryptoDataError: Robinhood's account, pair or quote data can't place the order;
                no order is sent.
            RequestFailedError: A request failed, the order's POST included: its kind, such as
                ``RequestRefusedError`` for a 4xx refusal or a 5xx, with Robinhood's status and
                body, ``RequestTimeoutError`` or ``ConnectionFailedError``, says how. A failure of
                the POST after it was sent, such as a 5xx, a read or write timeout or a dropped
                connection, carries the note "The order may have been placed, so read the open
                orders and the recent order history before placing it again." in ``__notes__``; a
                4xx refusal and a POST never sent, such as a refused connection, carry none. A reply
                to the POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError``, with the reply as ``body``. Only a 401 resends the
                POST.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
        """
        return self._run(
            place_order(
                self._state,
                symbol,
                amount_in_dollars,
                "buy",
                amount_name="amount_in_dollars",
                amount_in="price",
                limit_price=None,
                limit_required=False,
                time_in_force=time_in_force,
            )
        )

    @requires_login
    def order_buy_crypto_limit(
        self,
        symbol: str,
        quantity: Decimal | str | int,
        limit_price: Decimal | str | int,
        *,
        time_in_force: str = "gtc",
    ) -> CryptoOrder | None:
        """Place a limit order to buy a quantity of a crypto asset.

        It sends, in this order: the crypto account read, the currency pairs read, then one POST of
        the order. With no crypto account it raises ``NoCryptoAccountError`` after the account read
        and sends nothing else.

        A price or quantity you give is sent exactly as written; one off the pair's increment
        (``min_order_price_increment`` or ``min_order_quantity_increment``) is refused with
        ``ValueError``, never rounded.

        The order's POST is never resent after a timeout, a lost connection or any answer but
        a 401, which gets one resend, with the same ``ref_id``, once the session is renewed.
        When a call raises a ``RequestFailedError``, read the open orders
        (``get_all_open_crypto_orders``) and the recent order history (``get_all_crypto_orders``)
        before placing it again, because an order that filled meanwhile is no longer open.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, in any case, surrounding spaces ignored.
            quantity: The quantity to buy, a ``Decimal``, a ``str`` or an ``int``, greater than zero
                and a whole multiple of the pair's quantity step.
            limit_price: The limit price, a ``Decimal``, a ``str`` or an ``int``, greater than zero
                and a whole multiple of the pair's price increment.
            time_in_force: The time in force, ``"gtc"`` (good till cancelled) by default and the
                only value crypto orders accept, in any case, surrounding spaces ignored; it is
                sent as ``"gtc"``.

        Returns:
            The order as Robinhood answered it, a ``CryptoOrder``, or ``None`` when Robinhood
            accepted the order with a reply that has no body: the order is placed, and its id is
            read from the open orders, or from the order history once it has filled. Don't
            place it again.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``time_in_force`` isn't a ``str``, a required limit price is
                ``None``, an option is passed by position, or a number is a ``bool``, a ``float``
                or any type other than ``Decimal``, ``str`` or an integral type such as ``int``;
                nothing is sent.
            ValueError: A number is malformed, not finite, zero or negative, ``symbol`` is empty
                once trimmed, or ``time_in_force`` is anything but ``"gtc"``; nothing is sent. A
                price or quantity off the pair's increment raises it after the account and pairs
                reads; no quote or order is sent.
            NoCryptoAccountError: The login has no crypto account, raised after the account read;
                nothing else is sent.
            UnknownCryptoPairError: No pair has the symbol as its asset code; no order is sent.
            UnusableCryptoDataError: Robinhood's account, pair or quote data can't place the order;
                no order is sent.
            RequestFailedError: A request failed, the order's POST included: its kind, such as
                ``RequestRefusedError`` for a 4xx refusal or a 5xx, with Robinhood's status and
                body, ``RequestTimeoutError`` or ``ConnectionFailedError``, says how. A failure of
                the POST after it was sent, such as a 5xx, a read or write timeout or a dropped
                connection, carries the note "The order may have been placed, so read the open
                orders and the recent order history before placing it again." in ``__notes__``; a
                4xx refusal and a POST never sent, such as a refused connection, carry none. A reply
                to the POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError``, with the reply as ``body``. Only a 401 resends the
                POST.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
        """
        return self._run(
            place_order(
                self._state,
                symbol,
                quantity,
                "buy",
                amount_name="quantity",
                amount_in="quantity",
                limit_price=limit_price,
                limit_required=True,
                time_in_force=time_in_force,
            )
        )

    @requires_login
    def order_buy_crypto_limit_by_price(
        self,
        symbol: str,
        amount_in_dollars: Decimal | str | int,
        limit_price: Decimal | str | int,
        *,
        time_in_force: str = "gtc",
    ) -> CryptoOrder | None:
        """Place a limit order to buy a dollar amount of a crypto asset.

        It sends, in this order: the crypto account read, the currency pairs read, then one POST of
        the order. With no crypto account it raises ``NoCryptoAccountError`` after the account read
        and sends nothing else.

        The limit price you give is sent exactly as written; one off the pair's price increment
        (``min_order_price_increment``) is refused with ``ValueError``, never rounded.

        The quantity sent is the dollar amount divided by the reference price, rounded up to the
        pair's quantity step: never under the amount, and over it by less than one quantity step at
        the reference price, which is the limit price.

        The order's POST is never resent after a timeout, a lost connection or any answer but
        a 401, which gets one resend, with the same ``ref_id``, once the session is renewed.
        When a call raises a ``RequestFailedError``, read the open orders
        (``get_all_open_crypto_orders``) and the recent order history (``get_all_crypto_orders``)
        before placing it again, because an order that filled meanwhile is no longer open.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, in any case, surrounding spaces ignored.
            amount_in_dollars: The dollar amount to buy, a ``Decimal``, a ``str`` or an ``int``,
                greater than zero.
            limit_price: The limit price, a ``Decimal``, a ``str`` or an ``int``, greater than zero
                and a whole multiple of the pair's price increment.
            time_in_force: The time in force, ``"gtc"`` (good till cancelled) by default and the
                only value crypto orders accept, in any case, surrounding spaces ignored; it is
                sent as ``"gtc"``.

        Returns:
            The order as Robinhood answered it, a ``CryptoOrder``, or ``None`` when Robinhood
            accepted the order with a reply that has no body: the order is placed, and its id is
            read from the open orders, or from the order history once it has filled. Don't
            place it again.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``time_in_force`` isn't a ``str``, a required limit price is
                ``None``, an option is passed by position, or a number is a ``bool``, a ``float``
                or any type other than ``Decimal``, ``str`` or an integral type such as ``int``;
                nothing is sent.
            ValueError: A number is malformed, not finite, zero or negative, ``symbol`` is empty
                once trimmed, or ``time_in_force`` is anything but ``"gtc"``; nothing is sent. A
                limit price off the pair's increment raises it after the account and pairs reads; no
                quote or order is sent. An ``amount_in_dollars`` too large for the limit price,
                whose quantity is too long to send, raises it after those reads; no quote or order
                is sent.
            NoCryptoAccountError: The login has no crypto account, raised after the account read;
                nothing else is sent.
            UnknownCryptoPairError: No pair has the symbol as its asset code; no order is sent.
            UnusableCryptoDataError: Robinhood's account, pair or quote data can't place the order;
                no order is sent.
            RequestFailedError: A request failed, the order's POST included: its kind, such as
                ``RequestRefusedError`` for a 4xx refusal or a 5xx, with Robinhood's status and
                body, ``RequestTimeoutError`` or ``ConnectionFailedError``, says how. A failure of
                the POST after it was sent, such as a 5xx, a read or write timeout or a dropped
                connection, carries the note "The order may have been placed, so read the open
                orders and the recent order history before placing it again." in ``__notes__``; a
                4xx refusal and a POST never sent, such as a refused connection, carry none. A reply
                to the POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError``, with the reply as ``body``. Only a 401 resends the
                POST.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
        """
        return self._run(
            place_order(
                self._state,
                symbol,
                amount_in_dollars,
                "buy",
                amount_name="amount_in_dollars",
                amount_in="price",
                limit_price=limit_price,
                limit_required=True,
                time_in_force=time_in_force,
            )
        )

    @requires_login
    def order_sell_crypto_by_quantity(
        self, symbol: str, quantity: Decimal | str | int, *, time_in_force: str = "gtc"
    ) -> CryptoOrder | None:
        """Place a market order to sell a quantity of a crypto asset.

        It sends, in this order: the crypto account read, the currency pairs read, the quote read
        for the pair, then one POST of the order. With no crypto account it raises
        ``NoCryptoAccountError`` after the account read and sends nothing else.

        The quantity you give is sent exactly as written; one off the pair's quantity increment
        (``min_order_quantity_increment``) is refused with ``ValueError``, never rounded.

        The price sent is the bid rounded down to the pair's price increment, so the price sent
        never makes the order stricter than the quote; Robinhood sets the fill price.

        The order's POST is never resent after a timeout, a lost connection or any answer but
        a 401, which gets one resend, with the same ``ref_id``, once the session is renewed.
        When a call raises a ``RequestFailedError``, read the open orders
        (``get_all_open_crypto_orders``) and the recent order history (``get_all_crypto_orders``)
        before placing it again, because an order that filled meanwhile is no longer open.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, in any case, surrounding spaces ignored.
            quantity: The quantity to sell, a ``Decimal``, a ``str`` or an ``int``, greater than
                zero and a whole multiple of the pair's quantity step.
            time_in_force: The time in force, ``"gtc"`` (good till cancelled) by default and the
                only value crypto orders accept, in any case, surrounding spaces ignored; it is
                sent as ``"gtc"``.

        Returns:
            The order as Robinhood answered it, a ``CryptoOrder``, or ``None`` when Robinhood
            accepted the order with a reply that has no body: the order is placed, and its id is
            read from the open orders, or from the order history once it has filled. Don't
            place it again.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``time_in_force`` isn't a ``str``, an option is passed by
                position, or a number is a ``bool``, a ``float`` or any type other than
                ``Decimal``, ``str`` or an integral type such as ``int``; nothing is sent.
            ValueError: A number is malformed, not finite, zero or negative, ``symbol`` is empty
                once trimmed, or ``time_in_force`` is anything but ``"gtc"``; nothing is sent. A
                quantity off the pair's increment raises it after the account and pairs reads; no
                quote or order is sent.
            NoCryptoAccountError: The login has no crypto account, raised after the account read;
                nothing else is sent.
            UnknownCryptoPairError: No pair has the symbol as its asset code; no order is sent.
            UnusableCryptoDataError: Robinhood's account, pair or quote data can't place the order;
                no order is sent.
            RequestFailedError: A request failed, the order's POST included: its kind, such as
                ``RequestRefusedError`` for a 4xx refusal or a 5xx, with Robinhood's status and
                body, ``RequestTimeoutError`` or ``ConnectionFailedError``, says how. A failure of
                the POST after it was sent, such as a 5xx, a read or write timeout or a dropped
                connection, carries the note "The order may have been placed, so read the open
                orders and the recent order history before placing it again." in ``__notes__``; a
                4xx refusal and a POST never sent, such as a refused connection, carry none. A reply
                to the POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError``, with the reply as ``body``. Only a 401 resends the
                POST.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
        """
        return self._run(
            place_order(
                self._state,
                symbol,
                quantity,
                "sell",
                amount_name="quantity",
                amount_in="quantity",
                limit_price=None,
                limit_required=False,
                time_in_force=time_in_force,
            )
        )

    @requires_login
    def order_sell_crypto_by_price(
        self, symbol: str, amount_in_dollars: Decimal | str | int, *, time_in_force: str = "gtc"
    ) -> CryptoOrder | None:
        """Place a market order to sell a dollar amount of a crypto asset.

        It sends, in this order: the crypto account read, the currency pairs read, the quote read
        for the pair, then one POST of the order. With no crypto account it raises
        ``NoCryptoAccountError`` after the account read and sends nothing else.

        The price sent is the bid rounded down to the pair's price increment, so the price sent
        never makes the order stricter than the quote; Robinhood sets the fill price.

        The quantity sent is the dollar amount divided by the reference price, rounded up to the
        pair's quantity step: never under the amount, and over it by less than one quantity step at
        the reference price, which is the price sent. A sell rounded up may ask for more than you
        hold; that is left to Robinhood's answer, which raises ``RequestRefusedError``. To close a
        whole position, sell it with ``order_sell_crypto_by_quantity``.

        The order's POST is never resent after a timeout, a lost connection or any answer but
        a 401, which gets one resend, with the same ``ref_id``, once the session is renewed.
        When a call raises a ``RequestFailedError``, read the open orders
        (``get_all_open_crypto_orders``) and the recent order history (``get_all_crypto_orders``)
        before placing it again, because an order that filled meanwhile is no longer open.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, in any case, surrounding spaces ignored.
            amount_in_dollars: The dollar amount to sell, a ``Decimal``, a ``str`` or an ``int``,
                greater than zero.
            time_in_force: The time in force, ``"gtc"`` (good till cancelled) by default and the
                only value crypto orders accept, in any case, surrounding spaces ignored; it is
                sent as ``"gtc"``.

        Returns:
            The order as Robinhood answered it, a ``CryptoOrder``, or ``None`` when Robinhood
            accepted the order with a reply that has no body: the order is placed, and its id is
            read from the open orders, or from the order history once it has filled. Don't
            place it again.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``time_in_force`` isn't a ``str``, an option is passed by
                position, or a number is a ``bool``, a ``float`` or any type other than
                ``Decimal``, ``str`` or an integral type such as ``int``; nothing is sent.
            ValueError: A number is malformed, not finite, zero or negative, ``symbol`` is empty
                once trimmed, or ``time_in_force`` is anything but ``"gtc"``; nothing is sent. An
                ``amount_in_dollars`` too large for the price, whose quantity is too long to send,
                raises it after the account, pairs and quote reads; no order is sent.
            NoCryptoAccountError: The login has no crypto account, raised after the account read;
                nothing else is sent.
            UnknownCryptoPairError: No pair has the symbol as its asset code; no order is sent.
            UnusableCryptoDataError: Robinhood's account, pair or quote data can't place the order;
                no order is sent.
            RequestFailedError: A request failed, the order's POST included: its kind, such as
                ``RequestRefusedError`` for a 4xx refusal or a 5xx, with Robinhood's status and
                body, ``RequestTimeoutError`` or ``ConnectionFailedError``, says how. A failure of
                the POST after it was sent, such as a 5xx, a read or write timeout or a dropped
                connection, carries the note "The order may have been placed, so read the open
                orders and the recent order history before placing it again." in ``__notes__``; a
                4xx refusal and a POST never sent, such as a refused connection, carry none. A reply
                to the POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError``, with the reply as ``body``. Only a 401 resends the
                POST.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
        """
        return self._run(
            place_order(
                self._state,
                symbol,
                amount_in_dollars,
                "sell",
                amount_name="amount_in_dollars",
                amount_in="price",
                limit_price=None,
                limit_required=False,
                time_in_force=time_in_force,
            )
        )

    @requires_login
    def order_sell_crypto_limit(
        self,
        symbol: str,
        quantity: Decimal | str | int,
        limit_price: Decimal | str | int,
        *,
        time_in_force: str = "gtc",
    ) -> CryptoOrder | None:
        """Place a limit order to sell a quantity of a crypto asset.

        It sends, in this order: the crypto account read, the currency pairs read, then one POST of
        the order. With no crypto account it raises ``NoCryptoAccountError`` after the account read
        and sends nothing else.

        A price or quantity you give is sent exactly as written; one off the pair's increment
        (``min_order_price_increment`` or ``min_order_quantity_increment``) is refused with
        ``ValueError``, never rounded.

        The order's POST is never resent after a timeout, a lost connection or any answer but
        a 401, which gets one resend, with the same ``ref_id``, once the session is renewed.
        When a call raises a ``RequestFailedError``, read the open orders
        (``get_all_open_crypto_orders``) and the recent order history (``get_all_crypto_orders``)
        before placing it again, because an order that filled meanwhile is no longer open.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, in any case, surrounding spaces ignored.
            quantity: The quantity to sell, a ``Decimal``, a ``str`` or an ``int``, greater than
                zero and a whole multiple of the pair's quantity step.
            limit_price: The limit price, a ``Decimal``, a ``str`` or an ``int``, greater than zero
                and a whole multiple of the pair's price increment.
            time_in_force: The time in force, ``"gtc"`` (good till cancelled) by default and the
                only value crypto orders accept, in any case, surrounding spaces ignored; it is
                sent as ``"gtc"``.

        Returns:
            The order as Robinhood answered it, a ``CryptoOrder``, or ``None`` when Robinhood
            accepted the order with a reply that has no body: the order is placed, and its id is
            read from the open orders, or from the order history once it has filled. Don't
            place it again.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``time_in_force`` isn't a ``str``, a required limit price is
                ``None``, an option is passed by position, or a number is a ``bool``, a ``float``
                or any type other than ``Decimal``, ``str`` or an integral type such as ``int``;
                nothing is sent.
            ValueError: A number is malformed, not finite, zero or negative, ``symbol`` is empty
                once trimmed, or ``time_in_force`` is anything but ``"gtc"``; nothing is sent. A
                price or quantity off the pair's increment raises it after the account and pairs
                reads; no quote or order is sent.
            NoCryptoAccountError: The login has no crypto account, raised after the account read;
                nothing else is sent.
            UnknownCryptoPairError: No pair has the symbol as its asset code; no order is sent.
            UnusableCryptoDataError: Robinhood's account, pair or quote data can't place the order;
                no order is sent.
            RequestFailedError: A request failed, the order's POST included: its kind, such as
                ``RequestRefusedError`` for a 4xx refusal or a 5xx, with Robinhood's status and
                body, ``RequestTimeoutError`` or ``ConnectionFailedError``, says how. A failure of
                the POST after it was sent, such as a 5xx, a read or write timeout or a dropped
                connection, carries the note "The order may have been placed, so read the open
                orders and the recent order history before placing it again." in ``__notes__``; a
                4xx refusal and a POST never sent, such as a refused connection, carry none. A reply
                to the POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError``, with the reply as ``body``. Only a 401 resends the
                POST.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
        """
        return self._run(
            place_order(
                self._state,
                symbol,
                quantity,
                "sell",
                amount_name="quantity",
                amount_in="quantity",
                limit_price=limit_price,
                limit_required=True,
                time_in_force=time_in_force,
            )
        )

    @requires_login
    def order_sell_crypto_limit_by_price(
        self,
        symbol: str,
        amount_in_dollars: Decimal | str | int,
        limit_price: Decimal | str | int,
        *,
        time_in_force: str = "gtc",
    ) -> CryptoOrder | None:
        """Place a limit order to sell a dollar amount of a crypto asset.

        It sends, in this order: the crypto account read, the currency pairs read, then one POST of
        the order. With no crypto account it raises ``NoCryptoAccountError`` after the account read
        and sends nothing else.

        The limit price you give is sent exactly as written; one off the pair's price increment
        (``min_order_price_increment``) is refused with ``ValueError``, never rounded.

        The quantity sent is the dollar amount divided by the reference price, rounded up to the
        pair's quantity step: never under the amount, and over it by less than one quantity step at
        the reference price, which is the limit price. A sell rounded up may ask for more than you
        hold; that is left to Robinhood's answer, which raises ``RequestRefusedError``. To close a
        whole position, sell it with ``order_sell_crypto_by_quantity``.

        The order's POST is never resent after a timeout, a lost connection or any answer but
        a 401, which gets one resend, with the same ``ref_id``, once the session is renewed.
        When a call raises a ``RequestFailedError``, read the open orders
        (``get_all_open_crypto_orders``) and the recent order history (``get_all_crypto_orders``)
        before placing it again, because an order that filled meanwhile is no longer open.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, in any case, surrounding spaces ignored.
            amount_in_dollars: The dollar amount to sell, a ``Decimal``, a ``str`` or an ``int``,
                greater than zero.
            limit_price: The limit price, a ``Decimal``, a ``str`` or an ``int``, greater than zero
                and a whole multiple of the pair's price increment.
            time_in_force: The time in force, ``"gtc"`` (good till cancelled) by default and the
                only value crypto orders accept, in any case, surrounding spaces ignored; it is
                sent as ``"gtc"``.

        Returns:
            The order as Robinhood answered it, a ``CryptoOrder``, or ``None`` when Robinhood
            accepted the order with a reply that has no body: the order is placed, and its id is
            read from the open orders, or from the order history once it has filled. Don't
            place it again.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``time_in_force`` isn't a ``str``, a required limit price is
                ``None``, an option is passed by position, or a number is a ``bool``, a ``float``
                or any type other than ``Decimal``, ``str`` or an integral type such as ``int``;
                nothing is sent.
            ValueError: A number is malformed, not finite, zero or negative, ``symbol`` is empty
                once trimmed, or ``time_in_force`` is anything but ``"gtc"``; nothing is sent. A
                limit price off the pair's increment raises it after the account and pairs reads; no
                quote or order is sent. An ``amount_in_dollars`` too large for the limit price,
                whose quantity is too long to send, raises it after those reads; no quote or order
                is sent.
            NoCryptoAccountError: The login has no crypto account, raised after the account read;
                nothing else is sent.
            UnknownCryptoPairError: No pair has the symbol as its asset code; no order is sent.
            UnusableCryptoDataError: Robinhood's account, pair or quote data can't place the order;
                no order is sent.
            RequestFailedError: A request failed, the order's POST included: its kind, such as
                ``RequestRefusedError`` for a 4xx refusal or a 5xx, with Robinhood's status and
                body, ``RequestTimeoutError`` or ``ConnectionFailedError``, says how. A failure of
                the POST after it was sent, such as a 5xx, a read or write timeout or a dropped
                connection, carries the note "The order may have been placed, so read the open
                orders and the recent order history before placing it again." in ``__notes__``; a
                4xx refusal and a POST never sent, such as a refused connection, carry none. A reply
                to the POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError``, with the reply as ``body``. Only a 401 resends the
                POST.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
        """
        return self._run(
            place_order(
                self._state,
                symbol,
                amount_in_dollars,
                "sell",
                amount_name="amount_in_dollars",
                amount_in="price",
                limit_price=limit_price,
                limit_required=True,
                time_in_force=time_in_force,
            )
        )

    @requires_login
    def order_crypto(  # noqa: PLR0913 -- the convention's signature for this method
        self,
        symbol: str,
        quantity_or_price: Decimal | str | int,
        side: str,
        *,
        amount_in: str = "quantity",
        limit_price: Decimal | str | int | None = None,
        time_in_force: str = "gtc",
    ) -> CryptoOrder | None:
        """Place a crypto order: market or limit, by quantity or by dollar amount.

        It sends, in this order: the crypto account read, the currency pairs read, the quote read
        for the pair (market orders only), then one POST of the order. With no crypto account it
        raises ``NoCryptoAccountError`` after the account read and sends nothing else.

        A price or quantity you give is sent exactly as written; one off the pair's increment
        (``min_order_price_increment`` or ``min_order_quantity_increment``) is refused with
        ``ValueError``, never rounded.

        For a market order, the price sent is, for a buy, the ask rounded up to the pair's price
        increment, and for a sell, the bid rounded down to the pair's price increment, so the price
        sent never makes the order stricter than the quote; Robinhood sets the fill price. A limit
        order sends its limit price as written.

        With ``amount_in="price"``, the quantity sent is the dollar amount divided by the reference
        price, rounded up to the pair's quantity step: never under the amount, and over it by less
        than one quantity step at the reference price, which is the limit price for a limit order,
        the ask as read for a market buy and the price sent for a market sell. A sell rounded up may
        ask for more than you hold; that is left to Robinhood's answer, which raises
        ``RequestRefusedError``. To close a whole position, sell it with
        ``order_sell_crypto_by_quantity``.

        The order's POST is never resent after a timeout, a lost connection or any answer but
        a 401, which gets one resend, with the same ``ref_id``, once the session is renewed.
        When a call raises a ``RequestFailedError``, read the open orders
        (``get_all_open_crypto_orders``) and the recent order history (``get_all_crypto_orders``)
        before placing it again, because an order that filled meanwhile is no longer open.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, in any case, surrounding spaces ignored.
            quantity_or_price: The quantity, or the dollar amount with ``amount_in="price"``, a
                ``Decimal``, a ``str`` or an ``int``, greater than zero; a quantity must be a whole
                multiple of the pair's quantity step.
            side: ``"buy"`` or ``"sell"``.
            amount_in: ``"quantity"`` or ``"price"`` (a dollar amount).
            limit_price: The limit price, a ``Decimal``, a ``str`` or an ``int``, greater than zero
                and a whole multiple of the pair's price increment; ``None``, the default, places a
                market order. Zero is refused, never read as a market order.
            time_in_force: The time in force, ``"gtc"`` (good till cancelled) by default and the
                only value crypto orders accept, in any case, surrounding spaces ignored; it is
                sent as ``"gtc"``.

        Returns:
            The order as Robinhood answered it, a ``CryptoOrder``, or ``None`` when Robinhood
            accepted the order with a reply that has no body: the order is placed, and its id is
            read from the open orders, or from the order history once it has filled. Don't
            place it again.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``time_in_force`` isn't a ``str``, an option is passed by
                position, or a number is a ``bool``, a ``float`` or any type other than
                ``Decimal``, ``str`` or an integral type such as ``int``; nothing is sent.
            ValueError: A number is malformed, not finite, zero or negative, ``symbol`` is empty
                once trimmed, ``time_in_force`` is anything but ``"gtc"``, or ``side`` or
                ``amount_in`` is outside its values; nothing is sent. A price or quantity off the
                pair's increment raises it after the account and pairs reads; no quote or order is
                sent. A dollar ``quantity_or_price`` too large for the price, whose quantity is too
                long to send, raises it after the account and pairs reads, and the quote read for a
                market order; no order is sent.
            NoCryptoAccountError: The login has no crypto account, raised after the account read;
                nothing else is sent.
            UnknownCryptoPairError: No pair has the symbol as its asset code; no order is sent.
            UnusableCryptoDataError: Robinhood's account, pair or quote data can't place the order;
                no order is sent.
            RequestFailedError: A request failed, the order's POST included: its kind, such as
                ``RequestRefusedError`` for a 4xx refusal or a 5xx, with Robinhood's status and
                body, ``RequestTimeoutError`` or ``ConnectionFailedError``, says how. A failure of
                the POST after it was sent, such as a 5xx, a read or write timeout or a dropped
                connection, carries the note "The order may have been placed, so read the open
                orders and the recent order history before placing it again." in ``__notes__``; a
                4xx refusal and a POST never sent, such as a refused connection, carry none. A reply
                to the POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError``, with the reply as ``body``. Only a 401 resends the
                POST.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
        """
        return self._run(
            place_order(
                self._state,
                symbol,
                quantity_or_price,
                side,
                amount_name="quantity_or_price",
                amount_in=amount_in,
                limit_price=limit_price,
                limit_required=False,
                time_in_force=time_in_force,
            )
        )

    @requires_login
    def get_all_crypto_orders(self) -> list[CryptoOrder]:
        """Read every crypto order: the whole order history, from every page.

        Returns:
            Every order, in Robinhood's order; ``[]`` when there are none.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed, any page included: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that can't be
                read, says how. No partial list is returned.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(read_orders(self._state))

    @requires_login
    def get_all_open_crypto_orders(self) -> list[CryptoOrder]:
        """Read the open crypto orders.

        An order is open when its ``cancel_url`` is set, whatever its ``state``. It reads the
        whole order history, from every page, and builds only the open orders, so a closed
        order with a value a field can't read doesn't stop it.

        Returns:
            The open orders, in Robinhood's order; ``[]`` when there are none.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed, any page included: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that can't be
                read, says how. No partial list is returned.
            UnreadableFieldError: An open order holds a value a field can't read, its
                ``cancel_url`` included, or a history item isn't a JSON object.
        """
        return self._run(read_open_orders(self._state))

    @requires_login
    def get_crypto_order_info(self, order_id: str) -> CryptoOrder:
        """Read one crypto order by its id.

        Args:
            order_id: The order's id, as Robinhood gives it; sent as given.

        Returns:
            The order.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``order_id`` isn't a ``str``; nothing is sent.
            ValueError: ``order_id`` is empty or holds a character other than an ASCII letter,
                a digit or ``-``; nothing is sent.
            RequestFailedError: The request failed: its kind, such as ``RequestRefusedError``
                for an error status, ``RequestTimeoutError``, ``ConnectionFailedError`` or
                ``UnexpectedResponseError`` for a body that can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(read_order(self._state, order_id))

    @requires_login
    def cancel_crypto_order(self, order_id: str) -> CryptoOrder | None:
        """Cancel one crypto order by its id.

        The cancel is one POST with no body, never resent after a timeout, a lost connection or
        any answer but a 401, which gets one resend once the session is renewed. When it fails,
        read the order with ``get_crypto_order_info`` before cancelling again.

        Args:
            order_id: The order's id, as Robinhood gives it; sent as given.

        Returns:
            The order Robinhood sends back, or ``None`` when its answer is empty: no body, or an
            empty object.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``order_id`` isn't a ``str``; nothing is sent.
            ValueError: ``order_id`` is empty or holds a character other than an ASCII letter,
                a digit or ``-``; nothing is sent.
            RequestFailedError: The cancel failed: its kind, such as ``RequestRefusedError`` for
                a refusal with Robinhood's status and body, ``RequestTimeoutError`` or
                ``ConnectionFailedError``, says how. A reply to the POST that isn't an order
                object, holds a value a field can't read, or is a non-empty object with no order
                id, raises ``UnexpectedResponseError``, with the reply as ``body``: Robinhood may
                have cancelled the order.
        """
        return self._run(cancel_order(self._state, order_id))

    @requires_login
    def cancel_all_crypto_orders(self) -> list[CryptoOrder]:
        """Cancel every open crypto order, one at a time, in Robinhood's order.

        It reads the whole order history and builds only the open orders, so a closed order with a
        value a field can't read doesn't stop it; an order is open when its ``cancel_url`` is set,
        whatever its ``state``. An order the history lists twice is cancelled once. Each cancel is
        sent as ``cancel_crypto_order`` sends it: one POST to the URL built from the order's id,
        never to the received ``cancel_url``, resent only after a 401.

        An open order it can't name or read isn't cancelled but counted, and the others are still
        cancelled: one with no id or an id that can't name an order, one holding a value a field
        can't read, its ``cancel_url`` included, and a history item that isn't a JSON object.
        Cancel such an order in the Robinhood app.

        A cancel can fail, for example for an order that filled after the history was read.
        Its answer is read as ``cancel_crypto_order`` reads it, so a 2xx answer that isn't
        JSON, can't be read as an order or is a non-empty object with no order id also counts
        as a failed cancel, though Robinhood may have cancelled the order. A failed cancel
        doesn't stop the rest: every open order it can name is tried, then ``CancelAllError``
        holds the ids cancelled and the ids that failed. A cancel answered 429 or 503 counts as
        failed, and the next cancel goes out at once. Only a ``RequestFailedError`` counts as
        a failed cancel: any other exception, such as a session that can't be renewed, stops
        the run at once. A note on it says the cancel it stopped may have been accepted and
        counts the orders cancelled, failed, not attempted and not cancellable, naming no order
        id; a ``KeyboardInterrupt`` or a task cancellation carries no such note.

        The orders cancelled stay cancelled. Call ``get_all_open_crypto_orders`` to see what is
        left.

        Returns:
            The open orders read before cancelling, each once, as first read, when every open
            order was cancelled; ``[]`` when none is open, and then no cancel is sent.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            CancelAllError: At least one cancel failed, or at least one open order couldn't be
                named or read, after every other cancel was sent. The first failed cancel is
                its ``__cause__``, or, when no cancel failed, an ``UnexpectedResponseError``
                for the open-order read; ``uncancelled`` counts the open orders not cancelled.
            RequestFailedError: The history read failed: its kind, such as
                ``RequestRefusedError`` for an error status, with Robinhood's status and body,
                ``RequestTimeoutError`` or ``ConnectionFailedError``, says how; no cancel is
                sent.
        """
        return self._run(cancel_open_orders(self._state))


class AsyncMethods(AsyncCore):
    """The crypto methods on ``AsyncClient``, as coroutines."""

    @requires_login
    async def load_crypto_profile(self) -> CryptoAccount | None:
        """Read the login's crypto account.

        Returns:
            The crypto account, or ``None`` when the login has no crypto account.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(read_account(self._state))

    @requires_login
    async def get_crypto_currency_pairs(self) -> list[CurrencyPair]:
        """Read every crypto currency pair, with its exact order increments.

        Returns:
            Every pair, in Robinhood's order, from every page; ``[]`` when there are none.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(read_pairs(self._state))

    @requires_login
    async def get_crypto_info(self, symbol: str) -> CurrencyPair:
        """Read the currency pair of one crypto asset, matched by its asset code.

        Every call reads the pairs again; nothing is remembered. Every listed pair's asset code
        is read, and only the pair found is built, so another pair's other fields don't stop it.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, in any case, surrounding spaces
                ignored.

        Returns:
            The first pair, in Robinhood's order, whose asset currency's code is the symbol.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: A listed pair isn't a JSON object, or its asset code can't
                be read, or the pair found holds a value a field can't read.
            UnknownCryptoPairError: No pair has the symbol as its asset code.
            TypeError: ``symbol`` isn't a ``str``; nothing is sent.
            ValueError: ``symbol`` is empty once trimmed; nothing is sent.
        """
        return await self._run(read_pair_by_symbol(self._state, symbol))

    @requires_login
    async def get_crypto_info_by_id(self, crypto_id: str) -> CurrencyPair:
        """Read the currency pair with one pair id.

        It reads the pairs list and picks the pair with that id; every call reads it again.
        The id is only compared with the pairs read, never sent. Every listed pair's id is
        read, and only the pair found is built, so another pair's other fields don't stop it.

        Args:
            crypto_id: The pair's id, as ``get_crypto_id`` returns it.

        Returns:
            The pair with that id.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: A listed pair isn't a JSON object, or its id isn't a
                hyphenated UUID, or the pair found holds a value a field can't read.
            UnknownCryptoPairError: No pair has the id.
            TypeError: ``crypto_id`` isn't a ``str``; nothing is sent.
        """
        return await self._run(read_pair_by_id(self._state, crypto_id))

    @requires_login
    async def get_crypto_id(self, symbol: str) -> str:
        """Read the pair id of one crypto asset, matched by its asset code.

        Every call reads the pairs again; nothing is remembered. Every listed pair's asset code
        is read, and only the pair found is built, so another pair's other fields don't stop it.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, in any case, surrounding spaces
                ignored.

        Returns:
            The id of the pair ``get_crypto_info`` finds.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: A listed pair isn't a JSON object, or its asset code can't
                be read, or the pair found holds a value a field can't read.
            UnknownCryptoPairError: No pair has the symbol as its asset code.
            TypeError: ``symbol`` isn't a ``str``; nothing is sent.
            ValueError: ``symbol`` is empty once trimmed; nothing is sent.
            UnexpectedResponseError: The pair found has no id, an answer the read can't use.
                An order on that pair raises ``UnusableCryptoDataError`` instead, the one error
                the order methods give for data that can't place an order.
        """
        return await self._run(read_pair_id(self._state, symbol))

    @requires_login
    async def get_crypto_quote(self, symbol: str) -> CryptoQuote:
        """Read the quote of one crypto asset, matched by its asset code.

        It reads the pairs to find the pair's id, then its quote; an unknown symbol sends no
        quote request. Every listed pair's asset code is read, and only the pair found is
        built, so another pair's other fields don't stop it.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, in any case, surrounding spaces
                ignored.

        Returns:
            The quote of the pair ``get_crypto_info`` finds.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: A listed pair isn't a JSON object, or its asset code can't
                be read, or the pair found or the quote holds a value a field can't read.
            UnknownCryptoPairError: No pair has the symbol as its asset code.
            TypeError: ``symbol`` isn't a ``str``; nothing is sent.
            ValueError: ``symbol`` is empty once trimmed; nothing is sent.
            UnexpectedResponseError: The pair found has no id.
        """
        return await self._run(read_quote(self._state, symbol))

    @requires_login
    async def get_crypto_quote_from_id(self, crypto_id: str) -> CryptoQuote:
        """Read the quote of the currency pair with one pair id.

        Args:
            crypto_id: The pair's id, as ``get_crypto_id`` returns it.

        Returns:
            The pair's quote.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            TypeError: ``crypto_id`` isn't a ``str``; nothing is sent.
            ValueError: ``crypto_id`` is empty or holds a character other than an ASCII
                letter, a digit or ``-``; nothing is sent.
        """
        return await self._run(read_quote_by_id(self._state, checked_crypto_id(crypto_id)))

    @requires_login
    async def get_crypto_historicals(
        self, symbol: str, *, interval: str = "hour", span: str = "week", bounds: str = "24_7"
    ) -> list[CryptoHistoricalBar]:
        """Read the historical bars of one crypto asset, matched by its asset code.

        The arguments are checked before any request, the pairs read included. It reads the
        pairs to find the pair's id, then its historicals; an unknown symbol sends no
        historicals request. Every listed pair's asset code is read, and only the pair found
        is built, so another pair's other fields don't stop it.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, in any case, surrounding spaces
                ignored.
            interval: Each bar's length: ``minute``, ``15second``, ``5minute``,
                ``10minute``, ``hour``, ``day`` or ``week``.
            span: How far back the bars go: ``hour``, ``day``, ``week``, ``month``,
                ``3month``, ``year`` or ``5year``.
            bounds: Which hours the bars cover: ``24_7``, ``extended``, ``regular`` or
                ``trading``. ``extended`` and ``trading`` need ``span="day"``.

        Returns:
            One bar per data point, in Robinhood's order, each carrying the answer's
            symbol; ``[]`` when the answer holds no data point.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: A listed pair isn't a JSON object, or its asset code can't
                be read, or the pair found or the historicals answer holds a value a field
                can't read.
            UnknownCryptoPairError: No pair has the symbol as its asset code.
            TypeError: ``symbol`` isn't a ``str``; nothing is sent.
            ValueError: ``symbol`` is empty once trimmed; nothing is sent. An ``interval``,
                ``span`` or ``bounds`` outside its list, or ``extended`` or ``trading`` bounds
                with another span, also raises it; nothing is sent.
            UnexpectedResponseError: The pair found has no id, or the answer has no
                ``data_points`` list.
        """
        return await self._run(
            read_historicals(self._state, symbol, interval=interval, span=span, bounds=bounds)
        )

    @requires_login
    async def get_crypto_positions(self) -> list[CryptoPosition]:
        """Read every crypto position, zero quantities included.

        Returns:
            Every position, in Robinhood's order, from every page; ``[]`` when there are
            none.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(read_positions(self._state))

    @requires_login
    async def get_open_crypto_positions(self) -> list[CryptoPosition]:
        """Read the crypto positions still held: those with a non-zero quantity.

        It asks Robinhood with ``nonzero=true``, and also drops any position whose quantity
        is zero or absent, in case Robinhood ignores the parameter.

        Returns:
            The positions held, in Robinhood's order, from every page; ``[]`` when there
            are none.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(read_open_positions(self._state))

    @requires_login
    async def order_buy_crypto_by_quantity(
        self, symbol: str, quantity: Decimal | str | int, *, time_in_force: str = "gtc"
    ) -> CryptoOrder | None:
        """Place a market order to buy a quantity of a crypto asset.

        It sends, in this order: the crypto account read, the currency pairs read, the quote read
        for the pair, then one POST of the order. With no crypto account it raises
        ``NoCryptoAccountError`` after the account read and sends nothing else.

        The quantity you give is sent exactly as written; one off the pair's quantity increment
        (``min_order_quantity_increment``) is refused with ``ValueError``, never rounded.

        The price sent is the ask rounded up to the pair's price increment, so the price sent never
        makes the order stricter than the quote; Robinhood sets the fill price.

        The order's POST is never resent after a timeout, a lost connection or any answer but
        a 401, which gets one resend, with the same ``ref_id``, once the session is renewed.
        When a call raises a ``RequestFailedError``, read the open orders
        (``get_all_open_crypto_orders``) and the recent order history (``get_all_crypto_orders``)
        before placing it again, because an order that filled meanwhile is no longer open.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, in any case, surrounding spaces ignored.
            quantity: The quantity to buy, a ``Decimal``, a ``str`` or an ``int``, greater than zero
                and a whole multiple of the pair's quantity step.
            time_in_force: The time in force, ``"gtc"`` (good till cancelled) by default and the
                only value crypto orders accept, in any case, surrounding spaces ignored; it is
                sent as ``"gtc"``.

        Returns:
            The order as Robinhood answered it, a ``CryptoOrder``, or ``None`` when Robinhood
            accepted the order with a reply that has no body: the order is placed, and its id is
            read from the open orders, or from the order history once it has filled. Don't
            place it again.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``time_in_force`` isn't a ``str``, an option is passed by
                position, or a number is a ``bool``, a ``float`` or any type other than
                ``Decimal``, ``str`` or an integral type such as ``int``; nothing is sent.
            ValueError: A number is malformed, not finite, zero or negative, ``symbol`` is empty
                once trimmed, or ``time_in_force`` is anything but ``"gtc"``; nothing is sent. A
                quantity off the pair's increment raises it after the account and pairs reads; no
                quote or order is sent.
            NoCryptoAccountError: The login has no crypto account, raised after the account read;
                nothing else is sent.
            UnknownCryptoPairError: No pair has the symbol as its asset code; no order is sent.
            UnusableCryptoDataError: Robinhood's account, pair or quote data can't place the order;
                no order is sent.
            RequestFailedError: A request failed, the order's POST included: its kind, such as
                ``RequestRefusedError`` for a 4xx refusal or a 5xx, with Robinhood's status and
                body, ``RequestTimeoutError`` or ``ConnectionFailedError``, says how. A failure of
                the POST after it was sent, such as a 5xx, a read or write timeout or a dropped
                connection, carries the note "The order may have been placed, so read the open
                orders and the recent order history before placing it again." in ``__notes__``; a
                4xx refusal and a POST never sent, such as a refused connection, carry none. A reply
                to the POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError``, with the reply as ``body``. Only a 401 resends the
                POST.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
        """
        return await self._run(
            place_order(
                self._state,
                symbol,
                quantity,
                "buy",
                amount_name="quantity",
                amount_in="quantity",
                limit_price=None,
                limit_required=False,
                time_in_force=time_in_force,
            )
        )

    @requires_login
    async def order_buy_crypto_by_price(
        self, symbol: str, amount_in_dollars: Decimal | str | int, *, time_in_force: str = "gtc"
    ) -> CryptoOrder | None:
        """Place a market order to buy a dollar amount of a crypto asset.

        It sends, in this order: the crypto account read, the currency pairs read, the quote read
        for the pair, then one POST of the order. With no crypto account it raises
        ``NoCryptoAccountError`` after the account read and sends nothing else.

        The price sent is the ask rounded up to the pair's price increment, so the price sent never
        makes the order stricter than the quote; Robinhood sets the fill price.

        The quantity sent is the dollar amount divided by the reference price, rounded up to the
        pair's quantity step: never under the amount, and over it by less than one quantity step at
        the reference price, which is the ask as read.

        The order's POST is never resent after a timeout, a lost connection or any answer but
        a 401, which gets one resend, with the same ``ref_id``, once the session is renewed.
        When a call raises a ``RequestFailedError``, read the open orders
        (``get_all_open_crypto_orders``) and the recent order history (``get_all_crypto_orders``)
        before placing it again, because an order that filled meanwhile is no longer open.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, in any case, surrounding spaces ignored.
            amount_in_dollars: The dollar amount to buy, a ``Decimal``, a ``str`` or an ``int``,
                greater than zero.
            time_in_force: The time in force, ``"gtc"`` (good till cancelled) by default and the
                only value crypto orders accept, in any case, surrounding spaces ignored; it is
                sent as ``"gtc"``.

        Returns:
            The order as Robinhood answered it, a ``CryptoOrder``, or ``None`` when Robinhood
            accepted the order with a reply that has no body: the order is placed, and its id is
            read from the open orders, or from the order history once it has filled. Don't
            place it again.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``time_in_force`` isn't a ``str``, an option is passed by
                position, or a number is a ``bool``, a ``float`` or any type other than
                ``Decimal``, ``str`` or an integral type such as ``int``; nothing is sent.
            ValueError: A number is malformed, not finite, zero or negative, ``symbol`` is empty
                once trimmed, or ``time_in_force`` is anything but ``"gtc"``; nothing is sent. An
                ``amount_in_dollars`` too large for the price, whose quantity is too long to send,
                raises it after the account, pairs and quote reads; no order is sent.
            NoCryptoAccountError: The login has no crypto account, raised after the account read;
                nothing else is sent.
            UnknownCryptoPairError: No pair has the symbol as its asset code; no order is sent.
            UnusableCryptoDataError: Robinhood's account, pair or quote data can't place the order;
                no order is sent.
            RequestFailedError: A request failed, the order's POST included: its kind, such as
                ``RequestRefusedError`` for a 4xx refusal or a 5xx, with Robinhood's status and
                body, ``RequestTimeoutError`` or ``ConnectionFailedError``, says how. A failure of
                the POST after it was sent, such as a 5xx, a read or write timeout or a dropped
                connection, carries the note "The order may have been placed, so read the open
                orders and the recent order history before placing it again." in ``__notes__``; a
                4xx refusal and a POST never sent, such as a refused connection, carry none. A reply
                to the POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError``, with the reply as ``body``. Only a 401 resends the
                POST.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
        """
        return await self._run(
            place_order(
                self._state,
                symbol,
                amount_in_dollars,
                "buy",
                amount_name="amount_in_dollars",
                amount_in="price",
                limit_price=None,
                limit_required=False,
                time_in_force=time_in_force,
            )
        )

    @requires_login
    async def order_buy_crypto_limit(
        self,
        symbol: str,
        quantity: Decimal | str | int,
        limit_price: Decimal | str | int,
        *,
        time_in_force: str = "gtc",
    ) -> CryptoOrder | None:
        """Place a limit order to buy a quantity of a crypto asset.

        It sends, in this order: the crypto account read, the currency pairs read, then one POST of
        the order. With no crypto account it raises ``NoCryptoAccountError`` after the account read
        and sends nothing else.

        A price or quantity you give is sent exactly as written; one off the pair's increment
        (``min_order_price_increment`` or ``min_order_quantity_increment``) is refused with
        ``ValueError``, never rounded.

        The order's POST is never resent after a timeout, a lost connection or any answer but
        a 401, which gets one resend, with the same ``ref_id``, once the session is renewed.
        When a call raises a ``RequestFailedError``, read the open orders
        (``get_all_open_crypto_orders``) and the recent order history (``get_all_crypto_orders``)
        before placing it again, because an order that filled meanwhile is no longer open.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, in any case, surrounding spaces ignored.
            quantity: The quantity to buy, a ``Decimal``, a ``str`` or an ``int``, greater than zero
                and a whole multiple of the pair's quantity step.
            limit_price: The limit price, a ``Decimal``, a ``str`` or an ``int``, greater than zero
                and a whole multiple of the pair's price increment.
            time_in_force: The time in force, ``"gtc"`` (good till cancelled) by default and the
                only value crypto orders accept, in any case, surrounding spaces ignored; it is
                sent as ``"gtc"``.

        Returns:
            The order as Robinhood answered it, a ``CryptoOrder``, or ``None`` when Robinhood
            accepted the order with a reply that has no body: the order is placed, and its id is
            read from the open orders, or from the order history once it has filled. Don't
            place it again.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``time_in_force`` isn't a ``str``, a required limit price is
                ``None``, an option is passed by position, or a number is a ``bool``, a ``float``
                or any type other than ``Decimal``, ``str`` or an integral type such as ``int``;
                nothing is sent.
            ValueError: A number is malformed, not finite, zero or negative, ``symbol`` is empty
                once trimmed, or ``time_in_force`` is anything but ``"gtc"``; nothing is sent. A
                price or quantity off the pair's increment raises it after the account and pairs
                reads; no quote or order is sent.
            NoCryptoAccountError: The login has no crypto account, raised after the account read;
                nothing else is sent.
            UnknownCryptoPairError: No pair has the symbol as its asset code; no order is sent.
            UnusableCryptoDataError: Robinhood's account, pair or quote data can't place the order;
                no order is sent.
            RequestFailedError: A request failed, the order's POST included: its kind, such as
                ``RequestRefusedError`` for a 4xx refusal or a 5xx, with Robinhood's status and
                body, ``RequestTimeoutError`` or ``ConnectionFailedError``, says how. A failure of
                the POST after it was sent, such as a 5xx, a read or write timeout or a dropped
                connection, carries the note "The order may have been placed, so read the open
                orders and the recent order history before placing it again." in ``__notes__``; a
                4xx refusal and a POST never sent, such as a refused connection, carry none. A reply
                to the POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError``, with the reply as ``body``. Only a 401 resends the
                POST.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
        """
        return await self._run(
            place_order(
                self._state,
                symbol,
                quantity,
                "buy",
                amount_name="quantity",
                amount_in="quantity",
                limit_price=limit_price,
                limit_required=True,
                time_in_force=time_in_force,
            )
        )

    @requires_login
    async def order_buy_crypto_limit_by_price(
        self,
        symbol: str,
        amount_in_dollars: Decimal | str | int,
        limit_price: Decimal | str | int,
        *,
        time_in_force: str = "gtc",
    ) -> CryptoOrder | None:
        """Place a limit order to buy a dollar amount of a crypto asset.

        It sends, in this order: the crypto account read, the currency pairs read, then one POST of
        the order. With no crypto account it raises ``NoCryptoAccountError`` after the account read
        and sends nothing else.

        The limit price you give is sent exactly as written; one off the pair's price increment
        (``min_order_price_increment``) is refused with ``ValueError``, never rounded.

        The quantity sent is the dollar amount divided by the reference price, rounded up to the
        pair's quantity step: never under the amount, and over it by less than one quantity step at
        the reference price, which is the limit price.

        The order's POST is never resent after a timeout, a lost connection or any answer but
        a 401, which gets one resend, with the same ``ref_id``, once the session is renewed.
        When a call raises a ``RequestFailedError``, read the open orders
        (``get_all_open_crypto_orders``) and the recent order history (``get_all_crypto_orders``)
        before placing it again, because an order that filled meanwhile is no longer open.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, in any case, surrounding spaces ignored.
            amount_in_dollars: The dollar amount to buy, a ``Decimal``, a ``str`` or an ``int``,
                greater than zero.
            limit_price: The limit price, a ``Decimal``, a ``str`` or an ``int``, greater than zero
                and a whole multiple of the pair's price increment.
            time_in_force: The time in force, ``"gtc"`` (good till cancelled) by default and the
                only value crypto orders accept, in any case, surrounding spaces ignored; it is
                sent as ``"gtc"``.

        Returns:
            The order as Robinhood answered it, a ``CryptoOrder``, or ``None`` when Robinhood
            accepted the order with a reply that has no body: the order is placed, and its id is
            read from the open orders, or from the order history once it has filled. Don't
            place it again.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``time_in_force`` isn't a ``str``, a required limit price is
                ``None``, an option is passed by position, or a number is a ``bool``, a ``float``
                or any type other than ``Decimal``, ``str`` or an integral type such as ``int``;
                nothing is sent.
            ValueError: A number is malformed, not finite, zero or negative, ``symbol`` is empty
                once trimmed, or ``time_in_force`` is anything but ``"gtc"``; nothing is sent. A
                limit price off the pair's increment raises it after the account and pairs reads; no
                quote or order is sent. An ``amount_in_dollars`` too large for the limit price,
                whose quantity is too long to send, raises it after those reads; no quote or order
                is sent.
            NoCryptoAccountError: The login has no crypto account, raised after the account read;
                nothing else is sent.
            UnknownCryptoPairError: No pair has the symbol as its asset code; no order is sent.
            UnusableCryptoDataError: Robinhood's account, pair or quote data can't place the order;
                no order is sent.
            RequestFailedError: A request failed, the order's POST included: its kind, such as
                ``RequestRefusedError`` for a 4xx refusal or a 5xx, with Robinhood's status and
                body, ``RequestTimeoutError`` or ``ConnectionFailedError``, says how. A failure of
                the POST after it was sent, such as a 5xx, a read or write timeout or a dropped
                connection, carries the note "The order may have been placed, so read the open
                orders and the recent order history before placing it again." in ``__notes__``; a
                4xx refusal and a POST never sent, such as a refused connection, carry none. A reply
                to the POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError``, with the reply as ``body``. Only a 401 resends the
                POST.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
        """
        return await self._run(
            place_order(
                self._state,
                symbol,
                amount_in_dollars,
                "buy",
                amount_name="amount_in_dollars",
                amount_in="price",
                limit_price=limit_price,
                limit_required=True,
                time_in_force=time_in_force,
            )
        )

    @requires_login
    async def order_sell_crypto_by_quantity(
        self, symbol: str, quantity: Decimal | str | int, *, time_in_force: str = "gtc"
    ) -> CryptoOrder | None:
        """Place a market order to sell a quantity of a crypto asset.

        It sends, in this order: the crypto account read, the currency pairs read, the quote read
        for the pair, then one POST of the order. With no crypto account it raises
        ``NoCryptoAccountError`` after the account read and sends nothing else.

        The quantity you give is sent exactly as written; one off the pair's quantity increment
        (``min_order_quantity_increment``) is refused with ``ValueError``, never rounded.

        The price sent is the bid rounded down to the pair's price increment, so the price sent
        never makes the order stricter than the quote; Robinhood sets the fill price.

        The order's POST is never resent after a timeout, a lost connection or any answer but
        a 401, which gets one resend, with the same ``ref_id``, once the session is renewed.
        When a call raises a ``RequestFailedError``, read the open orders
        (``get_all_open_crypto_orders``) and the recent order history (``get_all_crypto_orders``)
        before placing it again, because an order that filled meanwhile is no longer open.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, in any case, surrounding spaces ignored.
            quantity: The quantity to sell, a ``Decimal``, a ``str`` or an ``int``, greater than
                zero and a whole multiple of the pair's quantity step.
            time_in_force: The time in force, ``"gtc"`` (good till cancelled) by default and the
                only value crypto orders accept, in any case, surrounding spaces ignored; it is
                sent as ``"gtc"``.

        Returns:
            The order as Robinhood answered it, a ``CryptoOrder``, or ``None`` when Robinhood
            accepted the order with a reply that has no body: the order is placed, and its id is
            read from the open orders, or from the order history once it has filled. Don't
            place it again.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``time_in_force`` isn't a ``str``, an option is passed by
                position, or a number is a ``bool``, a ``float`` or any type other than
                ``Decimal``, ``str`` or an integral type such as ``int``; nothing is sent.
            ValueError: A number is malformed, not finite, zero or negative, ``symbol`` is empty
                once trimmed, or ``time_in_force`` is anything but ``"gtc"``; nothing is sent. A
                quantity off the pair's increment raises it after the account and pairs reads; no
                quote or order is sent.
            NoCryptoAccountError: The login has no crypto account, raised after the account read;
                nothing else is sent.
            UnknownCryptoPairError: No pair has the symbol as its asset code; no order is sent.
            UnusableCryptoDataError: Robinhood's account, pair or quote data can't place the order;
                no order is sent.
            RequestFailedError: A request failed, the order's POST included: its kind, such as
                ``RequestRefusedError`` for a 4xx refusal or a 5xx, with Robinhood's status and
                body, ``RequestTimeoutError`` or ``ConnectionFailedError``, says how. A failure of
                the POST after it was sent, such as a 5xx, a read or write timeout or a dropped
                connection, carries the note "The order may have been placed, so read the open
                orders and the recent order history before placing it again." in ``__notes__``; a
                4xx refusal and a POST never sent, such as a refused connection, carry none. A reply
                to the POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError``, with the reply as ``body``. Only a 401 resends the
                POST.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
        """
        return await self._run(
            place_order(
                self._state,
                symbol,
                quantity,
                "sell",
                amount_name="quantity",
                amount_in="quantity",
                limit_price=None,
                limit_required=False,
                time_in_force=time_in_force,
            )
        )

    @requires_login
    async def order_sell_crypto_by_price(
        self, symbol: str, amount_in_dollars: Decimal | str | int, *, time_in_force: str = "gtc"
    ) -> CryptoOrder | None:
        """Place a market order to sell a dollar amount of a crypto asset.

        It sends, in this order: the crypto account read, the currency pairs read, the quote read
        for the pair, then one POST of the order. With no crypto account it raises
        ``NoCryptoAccountError`` after the account read and sends nothing else.

        The price sent is the bid rounded down to the pair's price increment, so the price sent
        never makes the order stricter than the quote; Robinhood sets the fill price.

        The quantity sent is the dollar amount divided by the reference price, rounded up to the
        pair's quantity step: never under the amount, and over it by less than one quantity step at
        the reference price, which is the price sent. A sell rounded up may ask for more than you
        hold; that is left to Robinhood's answer, which raises ``RequestRefusedError``. To close a
        whole position, sell it with ``order_sell_crypto_by_quantity``.

        The order's POST is never resent after a timeout, a lost connection or any answer but
        a 401, which gets one resend, with the same ``ref_id``, once the session is renewed.
        When a call raises a ``RequestFailedError``, read the open orders
        (``get_all_open_crypto_orders``) and the recent order history (``get_all_crypto_orders``)
        before placing it again, because an order that filled meanwhile is no longer open.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, in any case, surrounding spaces ignored.
            amount_in_dollars: The dollar amount to sell, a ``Decimal``, a ``str`` or an ``int``,
                greater than zero.
            time_in_force: The time in force, ``"gtc"`` (good till cancelled) by default and the
                only value crypto orders accept, in any case, surrounding spaces ignored; it is
                sent as ``"gtc"``.

        Returns:
            The order as Robinhood answered it, a ``CryptoOrder``, or ``None`` when Robinhood
            accepted the order with a reply that has no body: the order is placed, and its id is
            read from the open orders, or from the order history once it has filled. Don't
            place it again.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``time_in_force`` isn't a ``str``, an option is passed by
                position, or a number is a ``bool``, a ``float`` or any type other than
                ``Decimal``, ``str`` or an integral type such as ``int``; nothing is sent.
            ValueError: A number is malformed, not finite, zero or negative, ``symbol`` is empty
                once trimmed, or ``time_in_force`` is anything but ``"gtc"``; nothing is sent. An
                ``amount_in_dollars`` too large for the price, whose quantity is too long to send,
                raises it after the account, pairs and quote reads; no order is sent.
            NoCryptoAccountError: The login has no crypto account, raised after the account read;
                nothing else is sent.
            UnknownCryptoPairError: No pair has the symbol as its asset code; no order is sent.
            UnusableCryptoDataError: Robinhood's account, pair or quote data can't place the order;
                no order is sent.
            RequestFailedError: A request failed, the order's POST included: its kind, such as
                ``RequestRefusedError`` for a 4xx refusal or a 5xx, with Robinhood's status and
                body, ``RequestTimeoutError`` or ``ConnectionFailedError``, says how. A failure of
                the POST after it was sent, such as a 5xx, a read or write timeout or a dropped
                connection, carries the note "The order may have been placed, so read the open
                orders and the recent order history before placing it again." in ``__notes__``; a
                4xx refusal and a POST never sent, such as a refused connection, carry none. A reply
                to the POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError``, with the reply as ``body``. Only a 401 resends the
                POST.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
        """
        return await self._run(
            place_order(
                self._state,
                symbol,
                amount_in_dollars,
                "sell",
                amount_name="amount_in_dollars",
                amount_in="price",
                limit_price=None,
                limit_required=False,
                time_in_force=time_in_force,
            )
        )

    @requires_login
    async def order_sell_crypto_limit(
        self,
        symbol: str,
        quantity: Decimal | str | int,
        limit_price: Decimal | str | int,
        *,
        time_in_force: str = "gtc",
    ) -> CryptoOrder | None:
        """Place a limit order to sell a quantity of a crypto asset.

        It sends, in this order: the crypto account read, the currency pairs read, then one POST of
        the order. With no crypto account it raises ``NoCryptoAccountError`` after the account read
        and sends nothing else.

        A price or quantity you give is sent exactly as written; one off the pair's increment
        (``min_order_price_increment`` or ``min_order_quantity_increment``) is refused with
        ``ValueError``, never rounded.

        The order's POST is never resent after a timeout, a lost connection or any answer but
        a 401, which gets one resend, with the same ``ref_id``, once the session is renewed.
        When a call raises a ``RequestFailedError``, read the open orders
        (``get_all_open_crypto_orders``) and the recent order history (``get_all_crypto_orders``)
        before placing it again, because an order that filled meanwhile is no longer open.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, in any case, surrounding spaces ignored.
            quantity: The quantity to sell, a ``Decimal``, a ``str`` or an ``int``, greater than
                zero and a whole multiple of the pair's quantity step.
            limit_price: The limit price, a ``Decimal``, a ``str`` or an ``int``, greater than zero
                and a whole multiple of the pair's price increment.
            time_in_force: The time in force, ``"gtc"`` (good till cancelled) by default and the
                only value crypto orders accept, in any case, surrounding spaces ignored; it is
                sent as ``"gtc"``.

        Returns:
            The order as Robinhood answered it, a ``CryptoOrder``, or ``None`` when Robinhood
            accepted the order with a reply that has no body: the order is placed, and its id is
            read from the open orders, or from the order history once it has filled. Don't
            place it again.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``time_in_force`` isn't a ``str``, a required limit price is
                ``None``, an option is passed by position, or a number is a ``bool``, a ``float``
                or any type other than ``Decimal``, ``str`` or an integral type such as ``int``;
                nothing is sent.
            ValueError: A number is malformed, not finite, zero or negative, ``symbol`` is empty
                once trimmed, or ``time_in_force`` is anything but ``"gtc"``; nothing is sent. A
                price or quantity off the pair's increment raises it after the account and pairs
                reads; no quote or order is sent.
            NoCryptoAccountError: The login has no crypto account, raised after the account read;
                nothing else is sent.
            UnknownCryptoPairError: No pair has the symbol as its asset code; no order is sent.
            UnusableCryptoDataError: Robinhood's account, pair or quote data can't place the order;
                no order is sent.
            RequestFailedError: A request failed, the order's POST included: its kind, such as
                ``RequestRefusedError`` for a 4xx refusal or a 5xx, with Robinhood's status and
                body, ``RequestTimeoutError`` or ``ConnectionFailedError``, says how. A failure of
                the POST after it was sent, such as a 5xx, a read or write timeout or a dropped
                connection, carries the note "The order may have been placed, so read the open
                orders and the recent order history before placing it again." in ``__notes__``; a
                4xx refusal and a POST never sent, such as a refused connection, carry none. A reply
                to the POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError``, with the reply as ``body``. Only a 401 resends the
                POST.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
        """
        return await self._run(
            place_order(
                self._state,
                symbol,
                quantity,
                "sell",
                amount_name="quantity",
                amount_in="quantity",
                limit_price=limit_price,
                limit_required=True,
                time_in_force=time_in_force,
            )
        )

    @requires_login
    async def order_sell_crypto_limit_by_price(
        self,
        symbol: str,
        amount_in_dollars: Decimal | str | int,
        limit_price: Decimal | str | int,
        *,
        time_in_force: str = "gtc",
    ) -> CryptoOrder | None:
        """Place a limit order to sell a dollar amount of a crypto asset.

        It sends, in this order: the crypto account read, the currency pairs read, then one POST of
        the order. With no crypto account it raises ``NoCryptoAccountError`` after the account read
        and sends nothing else.

        The limit price you give is sent exactly as written; one off the pair's price increment
        (``min_order_price_increment``) is refused with ``ValueError``, never rounded.

        The quantity sent is the dollar amount divided by the reference price, rounded up to the
        pair's quantity step: never under the amount, and over it by less than one quantity step at
        the reference price, which is the limit price. A sell rounded up may ask for more than you
        hold; that is left to Robinhood's answer, which raises ``RequestRefusedError``. To close a
        whole position, sell it with ``order_sell_crypto_by_quantity``.

        The order's POST is never resent after a timeout, a lost connection or any answer but
        a 401, which gets one resend, with the same ``ref_id``, once the session is renewed.
        When a call raises a ``RequestFailedError``, read the open orders
        (``get_all_open_crypto_orders``) and the recent order history (``get_all_crypto_orders``)
        before placing it again, because an order that filled meanwhile is no longer open.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, in any case, surrounding spaces ignored.
            amount_in_dollars: The dollar amount to sell, a ``Decimal``, a ``str`` or an ``int``,
                greater than zero.
            limit_price: The limit price, a ``Decimal``, a ``str`` or an ``int``, greater than zero
                and a whole multiple of the pair's price increment.
            time_in_force: The time in force, ``"gtc"`` (good till cancelled) by default and the
                only value crypto orders accept, in any case, surrounding spaces ignored; it is
                sent as ``"gtc"``.

        Returns:
            The order as Robinhood answered it, a ``CryptoOrder``, or ``None`` when Robinhood
            accepted the order with a reply that has no body: the order is placed, and its id is
            read from the open orders, or from the order history once it has filled. Don't
            place it again.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``time_in_force`` isn't a ``str``, a required limit price is
                ``None``, an option is passed by position, or a number is a ``bool``, a ``float``
                or any type other than ``Decimal``, ``str`` or an integral type such as ``int``;
                nothing is sent.
            ValueError: A number is malformed, not finite, zero or negative, ``symbol`` is empty
                once trimmed, or ``time_in_force`` is anything but ``"gtc"``; nothing is sent. A
                limit price off the pair's increment raises it after the account and pairs reads; no
                quote or order is sent. An ``amount_in_dollars`` too large for the limit price,
                whose quantity is too long to send, raises it after those reads; no quote or order
                is sent.
            NoCryptoAccountError: The login has no crypto account, raised after the account read;
                nothing else is sent.
            UnknownCryptoPairError: No pair has the symbol as its asset code; no order is sent.
            UnusableCryptoDataError: Robinhood's account, pair or quote data can't place the order;
                no order is sent.
            RequestFailedError: A request failed, the order's POST included: its kind, such as
                ``RequestRefusedError`` for a 4xx refusal or a 5xx, with Robinhood's status and
                body, ``RequestTimeoutError`` or ``ConnectionFailedError``, says how. A failure of
                the POST after it was sent, such as a 5xx, a read or write timeout or a dropped
                connection, carries the note "The order may have been placed, so read the open
                orders and the recent order history before placing it again." in ``__notes__``; a
                4xx refusal and a POST never sent, such as a refused connection, carry none. A reply
                to the POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError``, with the reply as ``body``. Only a 401 resends the
                POST.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
        """
        return await self._run(
            place_order(
                self._state,
                symbol,
                amount_in_dollars,
                "sell",
                amount_name="amount_in_dollars",
                amount_in="price",
                limit_price=limit_price,
                limit_required=True,
                time_in_force=time_in_force,
            )
        )

    @requires_login
    async def order_crypto(  # noqa: PLR0913 -- the convention's signature for this method
        self,
        symbol: str,
        quantity_or_price: Decimal | str | int,
        side: str,
        *,
        amount_in: str = "quantity",
        limit_price: Decimal | str | int | None = None,
        time_in_force: str = "gtc",
    ) -> CryptoOrder | None:
        """Place a crypto order: market or limit, by quantity or by dollar amount.

        It sends, in this order: the crypto account read, the currency pairs read, the quote read
        for the pair (market orders only), then one POST of the order. With no crypto account it
        raises ``NoCryptoAccountError`` after the account read and sends nothing else.

        A price or quantity you give is sent exactly as written; one off the pair's increment
        (``min_order_price_increment`` or ``min_order_quantity_increment``) is refused with
        ``ValueError``, never rounded.

        For a market order, the price sent is, for a buy, the ask rounded up to the pair's price
        increment, and for a sell, the bid rounded down to the pair's price increment, so the price
        sent never makes the order stricter than the quote; Robinhood sets the fill price. A limit
        order sends its limit price as written.

        With ``amount_in="price"``, the quantity sent is the dollar amount divided by the reference
        price, rounded up to the pair's quantity step: never under the amount, and over it by less
        than one quantity step at the reference price, which is the limit price for a limit order,
        the ask as read for a market buy and the price sent for a market sell. A sell rounded up may
        ask for more than you hold; that is left to Robinhood's answer, which raises
        ``RequestRefusedError``. To close a whole position, sell it with
        ``order_sell_crypto_by_quantity``.

        The order's POST is never resent after a timeout, a lost connection or any answer but
        a 401, which gets one resend, with the same ``ref_id``, once the session is renewed.
        When a call raises a ``RequestFailedError``, read the open orders
        (``get_all_open_crypto_orders``) and the recent order history (``get_all_crypto_orders``)
        before placing it again, because an order that filled meanwhile is no longer open.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, in any case, surrounding spaces ignored.
            quantity_or_price: The quantity, or the dollar amount with ``amount_in="price"``, a
                ``Decimal``, a ``str`` or an ``int``, greater than zero; a quantity must be a whole
                multiple of the pair's quantity step.
            side: ``"buy"`` or ``"sell"``.
            amount_in: ``"quantity"`` or ``"price"`` (a dollar amount).
            limit_price: The limit price, a ``Decimal``, a ``str`` or an ``int``, greater than zero
                and a whole multiple of the pair's price increment; ``None``, the default, places a
                market order. Zero is refused, never read as a market order.
            time_in_force: The time in force, ``"gtc"`` (good till cancelled) by default and the
                only value crypto orders accept, in any case, surrounding spaces ignored; it is
                sent as ``"gtc"``.

        Returns:
            The order as Robinhood answered it, a ``CryptoOrder``, or ``None`` when Robinhood
            accepted the order with a reply that has no body: the order is placed, and its id is
            read from the open orders, or from the order history once it has filled. Don't
            place it again.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``symbol`` or ``time_in_force`` isn't a ``str``, an option is passed by
                position, or a number is a ``bool``, a ``float`` or any type other than
                ``Decimal``, ``str`` or an integral type such as ``int``; nothing is sent.
            ValueError: A number is malformed, not finite, zero or negative, ``symbol`` is empty
                once trimmed, ``time_in_force`` is anything but ``"gtc"``, or ``side`` or
                ``amount_in`` is outside its values; nothing is sent. A price or quantity off the
                pair's increment raises it after the account and pairs reads; no quote or order is
                sent. A dollar ``quantity_or_price`` too large for the price, whose quantity is too
                long to send, raises it after the account and pairs reads, and the quote read for a
                market order; no order is sent.
            NoCryptoAccountError: The login has no crypto account, raised after the account read;
                nothing else is sent.
            UnknownCryptoPairError: No pair has the symbol as its asset code; no order is sent.
            UnusableCryptoDataError: Robinhood's account, pair or quote data can't place the order;
                no order is sent.
            RequestFailedError: A request failed, the order's POST included: its kind, such as
                ``RequestRefusedError`` for a 4xx refusal or a 5xx, with Robinhood's status and
                body, ``RequestTimeoutError`` or ``ConnectionFailedError``, says how. A failure of
                the POST after it was sent, such as a 5xx, a read or write timeout or a dropped
                connection, carries the note "The order may have been placed, so read the open
                orders and the recent order history before placing it again." in ``__notes__``; a
                4xx refusal and a POST never sent, such as a refused connection, carry none. A reply
                to the POST that can't be read as an order, or has no order id, raises
                ``UnexpectedResponseError``, with the reply as ``body``. Only a 401 resends the
                POST.
            UnreadableFieldError: A read before the order's POST answered with a value a field
                can't read; no order is sent.
        """
        return await self._run(
            place_order(
                self._state,
                symbol,
                quantity_or_price,
                side,
                amount_name="quantity_or_price",
                amount_in=amount_in,
                limit_price=limit_price,
                limit_required=False,
                time_in_force=time_in_force,
            )
        )

    @requires_login
    async def get_all_crypto_orders(self) -> list[CryptoOrder]:
        """Read every crypto order: the whole order history, from every page.

        Returns:
            Every order, in Robinhood's order; ``[]`` when there are none.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed, any page included: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that can't be
                read, says how. No partial list is returned.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(read_orders(self._state))

    @requires_login
    async def get_all_open_crypto_orders(self) -> list[CryptoOrder]:
        """Read the open crypto orders.

        An order is open when its ``cancel_url`` is set, whatever its ``state``. It reads the
        whole order history, from every page, and builds only the open orders, so a closed
        order with a value a field can't read doesn't stop it.

        Returns:
            The open orders, in Robinhood's order; ``[]`` when there are none.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed, any page included: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that can't be
                read, says how. No partial list is returned.
            UnreadableFieldError: An open order holds a value a field can't read, its
                ``cancel_url`` included, or a history item isn't a JSON object.
        """
        return await self._run(read_open_orders(self._state))

    @requires_login
    async def get_crypto_order_info(self, order_id: str) -> CryptoOrder:
        """Read one crypto order by its id.

        Args:
            order_id: The order's id, as Robinhood gives it; sent as given.

        Returns:
            The order.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``order_id`` isn't a ``str``; nothing is sent.
            ValueError: ``order_id`` is empty or holds a character other than an ASCII letter,
                a digit or ``-``; nothing is sent.
            RequestFailedError: The request failed: its kind, such as ``RequestRefusedError``
                for an error status, ``RequestTimeoutError``, ``ConnectionFailedError`` or
                ``UnexpectedResponseError`` for a body that can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(read_order(self._state, order_id))

    @requires_login
    async def cancel_crypto_order(self, order_id: str) -> CryptoOrder | None:
        """Cancel one crypto order by its id.

        The cancel is one POST with no body, never resent after a timeout, a lost connection or
        any answer but a 401, which gets one resend once the session is renewed. When it fails,
        read the order with ``get_crypto_order_info`` before cancelling again.

        Args:
            order_id: The order's id, as Robinhood gives it; sent as given.

        Returns:
            The order Robinhood sends back, or ``None`` when its answer is empty: no body, or an
            empty object.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``order_id`` isn't a ``str``; nothing is sent.
            ValueError: ``order_id`` is empty or holds a character other than an ASCII letter,
                a digit or ``-``; nothing is sent.
            RequestFailedError: The cancel failed: its kind, such as ``RequestRefusedError`` for
                a refusal with Robinhood's status and body, ``RequestTimeoutError`` or
                ``ConnectionFailedError``, says how. A reply to the POST that isn't an order
                object, holds a value a field can't read, or is a non-empty object with no order
                id, raises ``UnexpectedResponseError``, with the reply as ``body``: Robinhood may
                have cancelled the order.
        """
        return await self._run(cancel_order(self._state, order_id))

    @requires_login
    async def cancel_all_crypto_orders(self) -> list[CryptoOrder]:
        """Cancel every open crypto order, one at a time, in Robinhood's order.

        It reads the whole order history and builds only the open orders, so a closed order with a
        value a field can't read doesn't stop it; an order is open when its ``cancel_url`` is set,
        whatever its ``state``. An order the history lists twice is cancelled once. Each cancel is
        sent as ``cancel_crypto_order`` sends it: one POST to the URL built from the order's id,
        never to the received ``cancel_url``, resent only after a 401.

        An open order it can't name or read isn't cancelled but counted, and the others are still
        cancelled: one with no id or an id that can't name an order, one holding a value a field
        can't read, its ``cancel_url`` included, and a history item that isn't a JSON object.
        Cancel such an order in the Robinhood app.

        A cancel can fail, for example for an order that filled after the history was read.
        Its answer is read as ``cancel_crypto_order`` reads it, so a 2xx answer that isn't
        JSON, can't be read as an order or is a non-empty object with no order id also counts
        as a failed cancel, though Robinhood may have cancelled the order. A failed cancel
        doesn't stop the rest: every open order it can name is tried, then ``CancelAllError``
        holds the ids cancelled and the ids that failed. A cancel answered 429 or 503 counts as
        failed, and the next cancel goes out at once. Only a ``RequestFailedError`` counts as
        a failed cancel: any other exception, such as a session that can't be renewed, stops
        the run at once. A note on it says the cancel it stopped may have been accepted and
        counts the orders cancelled, failed, not attempted and not cancellable, naming no order
        id; a ``KeyboardInterrupt`` or a task cancellation carries no such note.

        The orders cancelled stay cancelled. Call ``get_all_open_crypto_orders`` to see what is
        left.

        Returns:
            The open orders read before cancelling, each once, as first read, when every open
            order was cancelled; ``[]`` when none is open, and then no cancel is sent.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            CancelAllError: At least one cancel failed, or at least one open order couldn't be
                named or read, after every other cancel was sent. The first failed cancel is
                its ``__cause__``, or, when no cancel failed, an ``UnexpectedResponseError``
                for the open-order read; ``uncancelled`` counts the open orders not cancelled.
            RequestFailedError: The history read failed: its kind, such as
                ``RequestRefusedError`` for an error status, with Robinhood's status and body,
                ``RequestTimeoutError`` or ``ConnectionFailedError``, says how; no cancel is
                sent.
        """
        return await self._run(cancel_open_orders(self._state))
