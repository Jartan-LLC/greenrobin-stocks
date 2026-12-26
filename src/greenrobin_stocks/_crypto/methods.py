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
    CryptoCurrencyPair,
    CryptoHistoricalBar,
    CryptoOrder,
    CryptoPosition,
    CryptoQuote,
)
from greenrobin_stocks._crypto.order_checks import check_order
from greenrobin_stocks._crypto.placement import place_order
from greenrobin_stocks._crypto.reads import (
    CryptoBounds,
    CryptoInterval,
    CryptoSpan,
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
from greenrobin_stocks._orders.cancel_all import CancelAllProgress, noting_interrupt
from greenrobin_stocks._orders.ids import check_ref_id


class SyncMethods(SyncCore):
    """The crypto methods on ``Client``."""

    @requires_login
    def load_crypto_profile(self) -> CryptoAccount | None:
        """Read the login's one crypto account.

        Returns:
            The crypto account, or ``None`` when the login has no crypto account.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts.
            MultipleProductAccountsError: Robinhood lists several crypto accounts for the login.
        """
        return self._run(read_account(self._state))

    @requires_login
    def get_crypto_currency_pairs(self) -> list[CryptoCurrencyPair]:
        """Read every crypto currency pair, with its exact order increments.

        Returns:
            Every pair, in Robinhood's order, from every page; ``[]`` when there are none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts.
        """
        return self._run(read_pairs(self._state))

    @requires_login
    def get_crypto_info(self, symbol: str) -> CryptoCurrencyPair:
        """Read the currency pair of one crypto asset, by its asset code or pair.

        Each call reads the pairs list again; nothing is remembered.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, or a pair as ``"<ASSET>-<QUOTE>"``, such
                as ``"DOGE-USD"``; trimmed and upper-cased.

        Returns:
            The first pair, in Robinhood's order, with that asset code and, for a pair, that quote
            code.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read, such as a
                listed pair's asset code.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts.
            UnknownCryptoPairError: No pair matches the symbol.
            TypeError: ``symbol`` isn't a ``str``.
            ValueError: ``symbol`` is empty once trimmed.
        """
        return self._run(read_pair_by_symbol(self._state, symbol))

    @requires_login
    def get_crypto_info_by_id(self, crypto_id: str) -> CryptoCurrencyPair:
        """Read the currency pair with one pair id.

        Each call reads the pairs list again and picks the pair with that id.

        Args:
            crypto_id: The pair's id, as ``get_crypto_id`` returns it.

        Returns:
            The pair with that id.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read, such as a
                listed pair's id.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts.
            UnknownCryptoPairError: No pair has the id.
            TypeError: ``crypto_id`` isn't a ``str``.
            ValueError: ``crypto_id`` is empty or holds a character other than an ASCII letter, a
                digit or ``-``.
        """
        return self._run(read_pair_by_id(self._state, crypto_id))

    @requires_login
    def get_crypto_id(self, symbol: str) -> str:
        """Read the pair id of one crypto asset, by its asset code or pair.

        Each call reads the pairs list again; nothing is remembered.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, or a pair as ``"<ASSET>-<QUOTE>"``, such
                as ``"DOGE-USD"``; trimmed and upper-cased.

        Returns:
            The id of the pair ``get_crypto_info`` finds.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read, such as a
                listed pair's asset code.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts.
            UnknownCryptoPairError: No pair matches the symbol.
            TypeError: ``symbol`` isn't a ``str``.
            ValueError: ``symbol`` is empty once trimmed.
            IncompleteResponseError: The pair found has no id.
        """
        return self._run(read_pair_id(self._state, symbol))

    @requires_login
    def get_crypto_quote(self, symbol: str) -> CryptoQuote:
        """Read the quote of one crypto asset, by its asset code or pair.

        Each call reads the pairs list again to find the pair, then reads its quote.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, or a pair as ``"<ASSET>-<QUOTE>"``, such
                as ``"DOGE-USD"``; trimmed and upper-cased.

        Returns:
            The quote of the pair ``get_crypto_info`` finds.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read, such as a
                listed pair's asset code.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts.
            UnknownCryptoPairError: No pair matches the symbol.
            TypeError: ``symbol`` isn't a ``str``.
            ValueError: ``symbol`` is empty once trimmed.
            IncompleteResponseError: The pair found has no id.
        """
        return self._run(read_quote(self._state, symbol))

    @requires_login
    def get_crypto_quote_by_id(self, crypto_id: str) -> CryptoQuote:
        """Read the quote of the currency pair with one pair id.

        Args:
            crypto_id: The pair's id, as ``get_crypto_id`` returns it.

        Returns:
            The pair's quote.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            TypeError: ``crypto_id`` isn't a ``str``.
            ValueError: ``crypto_id`` is empty or holds a character other than an ASCII letter, a
                digit or ``-``.
        """
        return self._run(read_quote_by_id(self._state, checked_crypto_id(crypto_id)))

    @requires_login
    def get_crypto_historicals(
        self,
        symbol: str,
        *,
        interval: CryptoInterval = "hour",
        span: CryptoSpan = "week",
        bounds: CryptoBounds = "24_7",
    ) -> list[CryptoHistoricalBar]:
        """Read the historical bars of one crypto asset, by its asset code or pair.

        Each call reads the pairs list again to find the pair, then reads its bars.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, or a pair as ``"<ASSET>-<QUOTE>"``, such
                as ``"DOGE-USD"``; trimmed and upper-cased.
            interval: Each bar's length: ``minute``, ``15second``, ``5minute``, ``10minute``,
                ``hour``, ``day`` or ``week``.
            span: How far back the bars go: ``hour``, ``day``, ``week``, ``month``, ``3month``,
                ``year`` or ``5year``.
            bounds: Which hours the bars cover: ``24_7``, ``extended``, ``regular`` or ``trading``.
                ``extended`` and ``trading`` need ``span="day"``.

        Returns:
            One bar per data point, in Robinhood's order, each carrying the answer's symbol; ``[]``
            when the answer holds no data point.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read, such as a
                listed pair's asset code.
            UnknownCryptoPairError: No pair matches the symbol.
            TypeError: An argument isn't a ``str``.
            ValueError: An argument's value is invalid, such as an empty symbol, a value outside its
                list, or ``extended`` or ``trading`` bounds with another span.
            IncompleteResponseError: The pair found has no id.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts,
                or the bars' answer has no ``data_points`` list.
        """
        return self._run(
            read_historicals(self._state, symbol, interval=interval, span=span, bounds=bounds)
        )

    @requires_login
    def get_crypto_positions(self) -> list[CryptoPosition]:
        """Read every crypto position, zero quantities included.

        It reads the crypto account listing before the positions.

        Returns:
            Every position, in Robinhood's order, from every page; ``[]`` when there are none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts.
            MultipleProductAccountsError: Robinhood lists several crypto accounts for the login.
        """
        return self._run(read_positions(self._state))

    @requires_login
    def get_open_crypto_positions(self) -> list[CryptoPosition]:
        """Read the crypto positions still held: those whose quantity is set and not zero.

        It reads the crypto account listing before the positions.

        Returns:
            The positions held, in Robinhood's order, from every page; ``[]`` when there are none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts.
            MultipleProductAccountsError: Robinhood lists several crypto accounts for the login.
        """
        return self._run(read_open_positions(self._state))

    @requires_login
    def order_buy_crypto_by_quantity(
        self,
        symbol: str,
        quantity: Decimal | str | int,
        *,
        time_in_force: str = "gtc",
        ref_id: str | None = None,
    ) -> CryptoOrder:
        """Place a market order to buy a quantity of a crypto asset.

        The price sent is the ask plus 1%, the collar Robinhood documents for a crypto market buy,
        rounded down to the pair's price increment. Where the increment is too coarse to put a price
        between the ask and that collar, the price sent is the ask rounded up instead, which can be
        more than 1% above the ask. Robinhood fills the order at the price sent or lower, and
        refuses it if the ask rises past that price first.

        The quantity is sent exactly as written: one off the pair's quantity increment
        (``min_order_quantity_increment``) is refused with ``ValueError``, never rounded.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, or its pair quoted in US dollars, such as
                ``"DOGE-USD"``; trimmed and upper-cased. The order goes to the one pair quoted in
                USD among those the symbol names.
            quantity: The quantity to buy, greater than zero.
            time_in_force: ``"gtc"`` (good till cancelled), the only value crypto orders accept;
                letter case and surrounding spaces are ignored.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens, as
                ``str(uuid.uuid4())`` writes it, sent as given; ``None`` sends a fresh one.

        Returns:
            The order as Robinhood answered it.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``float`` or ``bool`` number;
                nothing is sent.
            ValueError: An argument's value is invalid, such as a number zero or below or more than
                100 digits long on either side of the decimal point, or a symbol naming a pair not
                quoted in USD; nothing is sent. A quantity off the pair's increment raises it after
                the account and pairs reads; no quote or order is sent.
            NoCryptoAccountError: The account read finds no crypto account; nothing else is sent.
            MultipleProductAccountsError: The account read finds several crypto accounts; nothing
                else is sent.
            UnknownCryptoPairError: No pair matches the symbol; no order is sent.
            UnusableCryptoDataError: Robinhood's account, pair or quote data can't place the order,
                such as when the pairs the symbol names hold no single pair quoted in USD; no order
                is sent.
            RequestFailedError: A request failed. After some failures, such as a timeout or a 5xx,
                the order may have been placed: the error then says so, and its ``ref_id`` holds the
                ``ref_id`` sent. Find the order as the ``CryptoOrder`` with that ``ref_id`` among
                ``get_all_crypto_orders()`` before placing it again; don't rely on Robinhood
                deduplicating a resent ``ref_id``. The Error handling page gives the full rules:
                https://jartan-llc.github.io/greenrobin-stocks/error-handling.html#when-an-order-may-have-been-placed
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts;
                no order is sent. After the POST, a success reply with no body, one that can't be
                read as an order, or one holding no order id raises it too, and the order may have
                been placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
        """
        return self._run(
            place_order(
                self._state,
                check_order(
                    symbol,
                    quantity,
                    "buy",
                    amount_name="quantity",
                    amount_in="quantity",
                    limit_price=None,
                    limit_required=False,
                    time_in_force=time_in_force,
                ),
                check_ref_id(ref_id),
            )
        )

    @requires_login
    def order_buy_crypto_by_price(
        self,
        symbol: str,
        amount_in_dollars: Decimal | str | int,
        *,
        time_in_force: str = "gtc",
        ref_id: str | None = None,
    ) -> CryptoOrder:
        """Place a market order to buy a dollar amount of a crypto asset.

        The price sent is the ask plus 1%, the collar Robinhood documents for a crypto market buy,
        rounded down to the pair's price increment. Where the increment is too coarse to put a price
        between the ask and that collar, the price sent is the ask rounded up instead, which can be
        more than 1% above the ask. Robinhood fills the order at the price sent or lower, and
        refuses it if the ask rises past that price first.

        The quantity sent is the dollar amount divided by the reference price, rounded up to the
        pair's quantity step: never under the amount, and over it by less than one quantity step at
        the reference price, which is the ask as read, not the price sent.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, or its pair quoted in US dollars, such as
                ``"DOGE-USD"``; trimmed and upper-cased. The order goes to the one pair quoted in
                USD among those the symbol names.
            amount_in_dollars: The dollar amount to buy, greater than zero.
            time_in_force: ``"gtc"`` (good till cancelled), the only value crypto orders accept;
                letter case and surrounding spaces are ignored.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens, as
                ``str(uuid.uuid4())`` writes it, sent as given; ``None`` sends a fresh one.

        Returns:
            The order as Robinhood answered it.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``float`` or ``bool`` number;
                nothing is sent.
            ValueError: An argument's value is invalid, such as a number zero or below or more than
                100 digits long on either side of the decimal point, or a symbol naming a pair not
                quoted in USD; nothing is sent. An ``amount_in_dollars`` whose quantity is too long
                to send raises it after the account, pairs and quote reads; no order is sent.
            NoCryptoAccountError: The account read finds no crypto account; nothing else is sent.
            MultipleProductAccountsError: The account read finds several crypto accounts; nothing
                else is sent.
            UnknownCryptoPairError: No pair matches the symbol; no order is sent.
            UnusableCryptoDataError: Robinhood's account, pair or quote data can't place the order,
                such as when the pairs the symbol names hold no single pair quoted in USD; no order
                is sent.
            RequestFailedError: A request failed. After some failures, such as a timeout or a 5xx,
                the order may have been placed: the error then says so, and its ``ref_id`` holds the
                ``ref_id`` sent. Find the order as the ``CryptoOrder`` with that ``ref_id`` among
                ``get_all_crypto_orders()`` before placing it again; don't rely on Robinhood
                deduplicating a resent ``ref_id``. The Error handling page gives the full rules:
                https://jartan-llc.github.io/greenrobin-stocks/error-handling.html#when-an-order-may-have-been-placed
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts;
                no order is sent. After the POST, a success reply with no body, one that can't be
                read as an order, or one holding no order id raises it too, and the order may have
                been placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
        """
        return self._run(
            place_order(
                self._state,
                check_order(
                    symbol,
                    amount_in_dollars,
                    "buy",
                    amount_name="amount_in_dollars",
                    amount_in="price",
                    limit_price=None,
                    limit_required=False,
                    time_in_force=time_in_force,
                ),
                check_ref_id(ref_id),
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
        ref_id: str | None = None,
    ) -> CryptoOrder:
        """Place a limit order to buy a quantity of a crypto asset.

        The limit price and quantity are sent exactly as written: one off the pair's increment
        (``min_order_price_increment`` or ``min_order_quantity_increment``) is refused with
        ``ValueError``, never rounded.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, or its pair quoted in US dollars, such as
                ``"DOGE-USD"``; trimmed and upper-cased. The order goes to the one pair quoted in
                USD among those the symbol names.
            quantity: The quantity to buy, greater than zero.
            limit_price: The limit price, greater than zero.
            time_in_force: ``"gtc"`` (good till cancelled), the only value crypto orders accept;
                letter case and surrounding spaces are ignored.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens, as
                ``str(uuid.uuid4())`` writes it, sent as given; ``None`` sends a fresh one.

        Returns:
            The order as Robinhood answered it.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``None``, ``float`` or ``bool``
                number; nothing is sent.
            ValueError: An argument's value is invalid, such as a number zero or below or more than
                100 digits long on either side of the decimal point, or a symbol naming a pair not
                quoted in USD; nothing is sent. A price or quantity off the pair's increment raises
                it after the account and pairs reads; no order is sent.
            NoCryptoAccountError: The account read finds no crypto account; nothing else is sent.
            MultipleProductAccountsError: The account read finds several crypto accounts; nothing
                else is sent.
            UnknownCryptoPairError: No pair matches the symbol; no order is sent.
            UnusableCryptoDataError: Robinhood's account or pair data can't place the order, such as
                when the pairs the symbol names hold no single pair quoted in USD; no order is sent.
            RequestFailedError: A request failed. After some failures, such as a timeout or a 5xx,
                the order may have been placed: the error then says so, and its ``ref_id`` holds the
                ``ref_id`` sent. Find the order as the ``CryptoOrder`` with that ``ref_id`` among
                ``get_all_crypto_orders()`` before placing it again; don't rely on Robinhood
                deduplicating a resent ``ref_id``. The Error handling page gives the full rules:
                https://jartan-llc.github.io/greenrobin-stocks/error-handling.html#when-an-order-may-have-been-placed
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts;
                no order is sent. After the POST, a success reply with no body, one that can't be
                read as an order, or one holding no order id raises it too, and the order may have
                been placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
        """
        return self._run(
            place_order(
                self._state,
                check_order(
                    symbol,
                    quantity,
                    "buy",
                    amount_name="quantity",
                    amount_in="quantity",
                    limit_price=limit_price,
                    limit_required=True,
                    time_in_force=time_in_force,
                ),
                check_ref_id(ref_id),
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
        ref_id: str | None = None,
    ) -> CryptoOrder:
        """Place a limit order to buy a dollar amount of a crypto asset.

        The limit price is sent exactly as written: one off the pair's price increment
        (``min_order_price_increment``) is refused with ``ValueError``, never rounded.

        The quantity sent is the dollar amount divided by the reference price, rounded up to the
        pair's quantity step: never under the amount, and over it by less than one quantity step at
        the reference price, which is the limit price.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, or its pair quoted in US dollars, such as
                ``"DOGE-USD"``; trimmed and upper-cased. The order goes to the one pair quoted in
                USD among those the symbol names.
            amount_in_dollars: The dollar amount to buy, greater than zero.
            limit_price: The limit price, greater than zero.
            time_in_force: ``"gtc"`` (good till cancelled), the only value crypto orders accept;
                letter case and surrounding spaces are ignored.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens, as
                ``str(uuid.uuid4())`` writes it, sent as given; ``None`` sends a fresh one.

        Returns:
            The order as Robinhood answered it.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``None``, ``float`` or ``bool``
                number; nothing is sent.
            ValueError: An argument's value is invalid, such as a number zero or below or more than
                100 digits long on either side of the decimal point, or a symbol naming a pair not
                quoted in USD; nothing is sent. A limit price off the pair's increment raises it
                after the account and pairs reads; no order is sent. An ``amount_in_dollars`` whose
                quantity is too long to send raises it after those reads; no order is sent.
            NoCryptoAccountError: The account read finds no crypto account; nothing else is sent.
            MultipleProductAccountsError: The account read finds several crypto accounts; nothing
                else is sent.
            UnknownCryptoPairError: No pair matches the symbol; no order is sent.
            UnusableCryptoDataError: Robinhood's account or pair data can't place the order, such as
                when the pairs the symbol names hold no single pair quoted in USD; no order is sent.
            RequestFailedError: A request failed. After some failures, such as a timeout or a 5xx,
                the order may have been placed: the error then says so, and its ``ref_id`` holds the
                ``ref_id`` sent. Find the order as the ``CryptoOrder`` with that ``ref_id`` among
                ``get_all_crypto_orders()`` before placing it again; don't rely on Robinhood
                deduplicating a resent ``ref_id``. The Error handling page gives the full rules:
                https://jartan-llc.github.io/greenrobin-stocks/error-handling.html#when-an-order-may-have-been-placed
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts;
                no order is sent. After the POST, a success reply with no body, one that can't be
                read as an order, or one holding no order id raises it too, and the order may have
                been placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
        """
        return self._run(
            place_order(
                self._state,
                check_order(
                    symbol,
                    amount_in_dollars,
                    "buy",
                    amount_name="amount_in_dollars",
                    amount_in="price",
                    limit_price=limit_price,
                    limit_required=True,
                    time_in_force=time_in_force,
                ),
                check_ref_id(ref_id),
            )
        )

    @requires_login
    def order_sell_crypto_by_quantity(
        self,
        symbol: str,
        quantity: Decimal | str | int,
        *,
        time_in_force: str = "gtc",
        ref_id: str | None = None,
    ) -> CryptoOrder:
        """Place a market order to sell a quantity of a crypto asset.

        The price sent is the bid less 5%, the collar Robinhood documents for a crypto market sell,
        rounded up to the pair's price increment. Where the increment is too coarse to put a price
        between the bid and that collar, the price sent is the bid rounded down instead, which can
        be more than 5% below the bid. Robinhood fills the order at the price sent or higher, and
        refuses it if the bid falls past that price first.

        The quantity is sent exactly as written: one off the pair's quantity increment
        (``min_order_quantity_increment``) is refused with ``ValueError``, never rounded.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, or its pair quoted in US dollars, such as
                ``"DOGE-USD"``; trimmed and upper-cased. The order goes to the one pair quoted in
                USD among those the symbol names.
            quantity: The quantity to sell, greater than zero.
            time_in_force: ``"gtc"`` (good till cancelled), the only value crypto orders accept;
                letter case and surrounding spaces are ignored.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens, as
                ``str(uuid.uuid4())`` writes it, sent as given; ``None`` sends a fresh one.

        Returns:
            The order as Robinhood answered it.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``float`` or ``bool`` number;
                nothing is sent.
            ValueError: An argument's value is invalid, such as a number zero or below or more than
                100 digits long on either side of the decimal point, or a symbol naming a pair not
                quoted in USD; nothing is sent. A quantity off the pair's increment raises it after
                the account and pairs reads; no quote or order is sent.
            NoCryptoAccountError: The account read finds no crypto account; nothing else is sent.
            MultipleProductAccountsError: The account read finds several crypto accounts; nothing
                else is sent.
            UnknownCryptoPairError: No pair matches the symbol; no order is sent.
            UnusableCryptoDataError: Robinhood's account, pair or quote data can't place the order,
                such as when the pairs the symbol names hold no single pair quoted in USD; no order
                is sent.
            RequestFailedError: A request failed. After some failures, such as a timeout or a 5xx,
                the order may have been placed: the error then says so, and its ``ref_id`` holds the
                ``ref_id`` sent. Find the order as the ``CryptoOrder`` with that ``ref_id`` among
                ``get_all_crypto_orders()`` before placing it again; don't rely on Robinhood
                deduplicating a resent ``ref_id``. The Error handling page gives the full rules:
                https://jartan-llc.github.io/greenrobin-stocks/error-handling.html#when-an-order-may-have-been-placed
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts;
                no order is sent. After the POST, a success reply with no body, one that can't be
                read as an order, or one holding no order id raises it too, and the order may have
                been placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
        """
        return self._run(
            place_order(
                self._state,
                check_order(
                    symbol,
                    quantity,
                    "sell",
                    amount_name="quantity",
                    amount_in="quantity",
                    limit_price=None,
                    limit_required=False,
                    time_in_force=time_in_force,
                ),
                check_ref_id(ref_id),
            )
        )

    @requires_login
    def order_sell_crypto_by_price(
        self,
        symbol: str,
        amount_in_dollars: Decimal | str | int,
        *,
        time_in_force: str = "gtc",
        ref_id: str | None = None,
    ) -> CryptoOrder:
        """Place a market order to sell a dollar amount of a crypto asset.

        The price sent is the bid less 5%, the collar Robinhood documents for a crypto market sell,
        rounded up to the pair's price increment. Where the increment is too coarse to put a price
        between the bid and that collar, the price sent is the bid rounded down instead, which can
        be more than 5% below the bid. Robinhood fills the order at the price sent or higher, and
        refuses it if the bid falls past that price first.

        The quantity sent is the dollar amount divided by the reference price, rounded up to the
        pair's quantity step: never under the amount, and over it by less than one quantity step at
        the reference price, which is the bid rounded down to the pair's price increment, not the
        price sent. A sell rounded up may ask for more than you hold; Robinhood then refuses it with
        ``RequestRefusedError``. To close a whole position, sell it with
        ``order_sell_crypto_by_quantity``.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, or its pair quoted in US dollars, such as
                ``"DOGE-USD"``; trimmed and upper-cased. The order goes to the one pair quoted in
                USD among those the symbol names.
            amount_in_dollars: The dollar amount to sell, greater than zero.
            time_in_force: ``"gtc"`` (good till cancelled), the only value crypto orders accept;
                letter case and surrounding spaces are ignored.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens, as
                ``str(uuid.uuid4())`` writes it, sent as given; ``None`` sends a fresh one.

        Returns:
            The order as Robinhood answered it.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``float`` or ``bool`` number;
                nothing is sent.
            ValueError: An argument's value is invalid, such as a number zero or below or more than
                100 digits long on either side of the decimal point, or a symbol naming a pair not
                quoted in USD; nothing is sent. An ``amount_in_dollars`` whose quantity is too long
                to send raises it after the account, pairs and quote reads; no order is sent.
            NoCryptoAccountError: The account read finds no crypto account; nothing else is sent.
            MultipleProductAccountsError: The account read finds several crypto accounts; nothing
                else is sent.
            UnknownCryptoPairError: No pair matches the symbol; no order is sent.
            UnusableCryptoDataError: Robinhood's account, pair or quote data can't place the order,
                such as when the pairs the symbol names hold no single pair quoted in USD; no order
                is sent.
            RequestFailedError: A request failed. After some failures, such as a timeout or a 5xx,
                the order may have been placed: the error then says so, and its ``ref_id`` holds the
                ``ref_id`` sent. Find the order as the ``CryptoOrder`` with that ``ref_id`` among
                ``get_all_crypto_orders()`` before placing it again; don't rely on Robinhood
                deduplicating a resent ``ref_id``. The Error handling page gives the full rules:
                https://jartan-llc.github.io/greenrobin-stocks/error-handling.html#when-an-order-may-have-been-placed
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts;
                no order is sent. After the POST, a success reply with no body, one that can't be
                read as an order, or one holding no order id raises it too, and the order may have
                been placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
        """
        return self._run(
            place_order(
                self._state,
                check_order(
                    symbol,
                    amount_in_dollars,
                    "sell",
                    amount_name="amount_in_dollars",
                    amount_in="price",
                    limit_price=None,
                    limit_required=False,
                    time_in_force=time_in_force,
                ),
                check_ref_id(ref_id),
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
        ref_id: str | None = None,
    ) -> CryptoOrder:
        """Place a limit order to sell a quantity of a crypto asset.

        The limit price and quantity are sent exactly as written: one off the pair's increment
        (``min_order_price_increment`` or ``min_order_quantity_increment``) is refused with
        ``ValueError``, never rounded.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, or its pair quoted in US dollars, such as
                ``"DOGE-USD"``; trimmed and upper-cased. The order goes to the one pair quoted in
                USD among those the symbol names.
            quantity: The quantity to sell, greater than zero.
            limit_price: The limit price, greater than zero.
            time_in_force: ``"gtc"`` (good till cancelled), the only value crypto orders accept;
                letter case and surrounding spaces are ignored.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens, as
                ``str(uuid.uuid4())`` writes it, sent as given; ``None`` sends a fresh one.

        Returns:
            The order as Robinhood answered it.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``None``, ``float`` or ``bool``
                number; nothing is sent.
            ValueError: An argument's value is invalid, such as a number zero or below or more than
                100 digits long on either side of the decimal point, or a symbol naming a pair not
                quoted in USD; nothing is sent. A price or quantity off the pair's increment raises
                it after the account and pairs reads; no order is sent.
            NoCryptoAccountError: The account read finds no crypto account; nothing else is sent.
            MultipleProductAccountsError: The account read finds several crypto accounts; nothing
                else is sent.
            UnknownCryptoPairError: No pair matches the symbol; no order is sent.
            UnusableCryptoDataError: Robinhood's account or pair data can't place the order, such as
                when the pairs the symbol names hold no single pair quoted in USD; no order is sent.
            RequestFailedError: A request failed. After some failures, such as a timeout or a 5xx,
                the order may have been placed: the error then says so, and its ``ref_id`` holds the
                ``ref_id`` sent. Find the order as the ``CryptoOrder`` with that ``ref_id`` among
                ``get_all_crypto_orders()`` before placing it again; don't rely on Robinhood
                deduplicating a resent ``ref_id``. The Error handling page gives the full rules:
                https://jartan-llc.github.io/greenrobin-stocks/error-handling.html#when-an-order-may-have-been-placed
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts;
                no order is sent. After the POST, a success reply with no body, one that can't be
                read as an order, or one holding no order id raises it too, and the order may have
                been placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
        """
        return self._run(
            place_order(
                self._state,
                check_order(
                    symbol,
                    quantity,
                    "sell",
                    amount_name="quantity",
                    amount_in="quantity",
                    limit_price=limit_price,
                    limit_required=True,
                    time_in_force=time_in_force,
                ),
                check_ref_id(ref_id),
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
        ref_id: str | None = None,
    ) -> CryptoOrder:
        """Place a limit order to sell a dollar amount of a crypto asset.

        The limit price is sent exactly as written: one off the pair's price increment
        (``min_order_price_increment``) is refused with ``ValueError``, never rounded.

        The quantity sent is the dollar amount divided by the reference price, rounded up to the
        pair's quantity step: never under the amount, and over it by less than one quantity step at
        the reference price, which is the limit price. A sell rounded up may ask for more than you
        hold; Robinhood then refuses it with ``RequestRefusedError``. To close a whole position,
        sell it with ``order_sell_crypto_by_quantity``.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, or its pair quoted in US dollars, such as
                ``"DOGE-USD"``; trimmed and upper-cased. The order goes to the one pair quoted in
                USD among those the symbol names.
            amount_in_dollars: The dollar amount to sell, greater than zero.
            limit_price: The limit price, greater than zero.
            time_in_force: ``"gtc"`` (good till cancelled), the only value crypto orders accept;
                letter case and surrounding spaces are ignored.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens, as
                ``str(uuid.uuid4())`` writes it, sent as given; ``None`` sends a fresh one.

        Returns:
            The order as Robinhood answered it.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``None``, ``float`` or ``bool``
                number; nothing is sent.
            ValueError: An argument's value is invalid, such as a number zero or below or more than
                100 digits long on either side of the decimal point, or a symbol naming a pair not
                quoted in USD; nothing is sent. A limit price off the pair's increment raises it
                after the account and pairs reads; no order is sent. An ``amount_in_dollars`` whose
                quantity is too long to send raises it after those reads; no order is sent.
            NoCryptoAccountError: The account read finds no crypto account; nothing else is sent.
            MultipleProductAccountsError: The account read finds several crypto accounts; nothing
                else is sent.
            UnknownCryptoPairError: No pair matches the symbol; no order is sent.
            UnusableCryptoDataError: Robinhood's account or pair data can't place the order, such as
                when the pairs the symbol names hold no single pair quoted in USD; no order is sent.
            RequestFailedError: A request failed. After some failures, such as a timeout or a 5xx,
                the order may have been placed: the error then says so, and its ``ref_id`` holds the
                ``ref_id`` sent. Find the order as the ``CryptoOrder`` with that ``ref_id`` among
                ``get_all_crypto_orders()`` before placing it again; don't rely on Robinhood
                deduplicating a resent ``ref_id``. The Error handling page gives the full rules:
                https://jartan-llc.github.io/greenrobin-stocks/error-handling.html#when-an-order-may-have-been-placed
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts;
                no order is sent. After the POST, a success reply with no body, one that can't be
                read as an order, or one holding no order id raises it too, and the order may have
                been placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
        """
        return self._run(
            place_order(
                self._state,
                check_order(
                    symbol,
                    amount_in_dollars,
                    "sell",
                    amount_name="amount_in_dollars",
                    amount_in="price",
                    limit_price=limit_price,
                    limit_required=True,
                    time_in_force=time_in_force,
                ),
                check_ref_id(ref_id),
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
        ref_id: str | None = None,
    ) -> CryptoOrder:
        """Place a crypto order: market or limit, by quantity or by dollar amount.

        A limit order sends its limit price as written. A market order's price carries the collar
        Robinhood documents for crypto market orders: for a buy, the ask plus 1%, rounded down to
        the pair's price increment; for a sell, the bid less 5%, rounded up to it. Where the
        increment is too coarse to put a price between the quote and its collar, a buy sends the ask
        rounded up and a sell the bid rounded down, which can be further from the quote than 1% or
        5%. Robinhood fills a market order at the price sent or better, and refuses it if the market
        moves past that price first. A quantity or limit price you give is sent exactly as written:
        one off the pair's increment (``min_order_price_increment`` or
        ``min_order_quantity_increment``) is refused with ``ValueError``, never rounded.

        With ``amount_in="price"``, the quantity sent is the dollar amount divided by the reference
        price, rounded up to the pair's quantity step: never under the amount, and over it by less
        than one quantity step at the reference price, which is the limit price for a limit order,
        the ask as read for a market buy and the bid rounded down to the pair's price increment for
        a market sell. A sell rounded up may ask for more than you hold; Robinhood then refuses it
        with ``RequestRefusedError``. To close a whole position, sell it with
        ``order_sell_crypto_by_quantity``.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, or its pair quoted in US dollars, such as
                ``"DOGE-USD"``; trimmed and upper-cased. The order goes to the one pair quoted in
                USD among those the symbol names.
            quantity_or_price: The quantity, or the dollar amount with ``amount_in="price"``,
                greater than zero.
            side: ``"buy"`` or ``"sell"``.
            amount_in: ``"quantity"`` or ``"price"`` (a dollar amount).
            limit_price: The limit price, greater than zero; ``None`` places a market order.
            time_in_force: ``"gtc"`` (good till cancelled), the only value crypto orders accept;
                letter case and surrounding spaces are ignored.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens, as
                ``str(uuid.uuid4())`` writes it, sent as given; ``None`` sends a fresh one.

        Returns:
            The order as Robinhood answered it.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``float`` or ``bool`` number;
                nothing is sent.
            ValueError: An argument's value is invalid, such as a number zero or below or more than
                100 digits long on either side of the decimal point, or a symbol naming a pair not
                quoted in USD; nothing is sent. A price or quantity off the pair's increment raises
                it after the account and pairs reads; no quote or order is sent. A dollar
                ``quantity_or_price`` whose quantity is too long to send raises it after the account
                and pairs reads, and the quote read for a market order; no order is sent.
            NoCryptoAccountError: The account read finds no crypto account; nothing else is sent.
            MultipleProductAccountsError: The account read finds several crypto accounts; nothing
                else is sent.
            UnknownCryptoPairError: No pair matches the symbol; no order is sent.
            UnusableCryptoDataError: Robinhood's account, pair or quote data can't place the order,
                such as when the pairs the symbol names hold no single pair quoted in USD; no order
                is sent.
            RequestFailedError: A request failed. After some failures, such as a timeout or a 5xx,
                the order may have been placed: the error then says so, and its ``ref_id`` holds the
                ``ref_id`` sent. Find the order as the ``CryptoOrder`` with that ``ref_id`` among
                ``get_all_crypto_orders()`` before placing it again; don't rely on Robinhood
                deduplicating a resent ``ref_id``. The Error handling page gives the full rules:
                https://jartan-llc.github.io/greenrobin-stocks/error-handling.html#when-an-order-may-have-been-placed
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts;
                no order is sent. After the POST, a success reply with no body, one that can't be
                read as an order, or one holding no order id raises it too, and the order may have
                been placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
        """
        return self._run(
            place_order(
                self._state,
                check_order(
                    symbol,
                    quantity_or_price,
                    side,
                    amount_name="quantity_or_price",
                    amount_in=amount_in,
                    limit_price=limit_price,
                    limit_required=False,
                    time_in_force=time_in_force,
                ),
                check_ref_id(ref_id),
            )
        )

    @requires_login
    def get_all_crypto_orders(self) -> list[CryptoOrder]:
        """Read every crypto order: the whole order history, from every page.

        It reads the crypto account listing before the order history.

        It includes the orders placed through the official Crypto Trading API (the ``crypto_api``
        methods, such as ``order_crypto_api_limit``): Robinhood keeps them in the same order
        history.

        Returns:
            Every order, in Robinhood's order; ``[]`` when there are none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts.
            MultipleProductAccountsError: Robinhood lists several crypto accounts for the login.
        """
        return self._run(read_orders(self._state))

    @requires_login
    def get_all_open_crypto_orders(self) -> list[CryptoOrder]:
        """Read the open crypto orders.

        It reads the crypto account listing before the order history.

        An order is open when its ``cancel_url`` is set, whatever its ``state``. It reads the whole
        order history, from every page. Like ``get_all_crypto_orders``, it includes the open orders
        placed through the official Crypto Trading API.

        Returns:
            The open orders, in Robinhood's order; ``[]`` when there are none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: An open order holds a value a field can't read, its ``cancel_url``
                included, or a history item isn't a JSON object.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts.
            MultipleProductAccountsError: Robinhood lists several crypto accounts for the login.
        """
        return self._run(read_open_orders(self._state))

    @requires_login
    def get_crypto_order_info(self, order_id: str) -> CryptoOrder:
        """Read one crypto order by its id.

        Args:
            order_id: The order's id, such as a ``CryptoOrder``'s ``id``.

        Returns:
            The order.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: ``order_id`` isn't a ``str``.
            ValueError: ``order_id`` is empty or holds a character other than an ASCII letter, a
                digit or ``-``.
            RequestFailedError: A request failed.
            RequestRefusedError: Robinhood refused the request, such as a 404 for an order id it
                doesn't know.
            UnexpectedResponseError: Robinhood answered with an object that has no order id.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(read_order(self._state, order_id))

    @requires_login
    def cancel_crypto_order(self, order_id: str) -> CryptoOrder | None:
        """Cancel one crypto order with one POST, resent only after a 401.

        Args:
            order_id: The order's id, such as a ``CryptoOrder``'s ``id``.

        Returns:
            The order Robinhood sends back, or ``None`` when its answer is empty: no body, or an
            empty object.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``order_id`` isn't a ``str``; nothing is sent.
            ValueError: ``order_id`` is empty or holds a character other than an ASCII letter, a
                digit or ``-``; nothing is sent.
            RequestFailedError: A request failed. Once the POST was sent, a failure Robinhood may
                have acted on (a 5xx, a redirect left unfollowed, a timeout, a dropped connection, a
                408 or a 409) carries a note that the cancel may have been accepted, so read the
                order with ``get_crypto_order_info`` before cancelling it again; any other 4xx
                refusal, or a failure before the POST was sent, carries none. A reply to the POST
                that isn't an order object, holds a value a field can't read, or is a non-empty
                object with no order id, raises ``UnexpectedResponseError``, with the reply as
                ``body``: Robinhood may have cancelled the order. The same outcome ends its message,
                with no note.
        """
        return self._run(cancel_order(self._state, order_id))

    @requires_login
    def cancel_all_crypto_orders(self) -> list[CryptoOrder]:
        """Cancel every open crypto order, one at a time, in Robinhood's order.

        It reads the crypto account listing before the order history.

        An order is open when its ``cancel_url`` is set, whatever its ``state``; it reads the whole
        order history to find them, and cancels an order the history lists twice once. Each cancel
        is sent as ``cancel_crypto_order`` sends it, to the URL built from the order's id, never to
        the received ``cancel_url``. It also tries to cancel the open orders placed through the
        official Crypto Trading API, which ``get_all_crypto_orders`` reads too.

        A failed cancel doesn't stop the rest: every open order it can name is tried, then
        ``CancelAllError`` holds the ids cancelled and the ids that failed. A cancel fails when it
        raises a ``RequestFailedError``, such as for an order that filled after the history was
        read, or for an answer it can't read, though Robinhood may have cancelled the order. A
        cancel answered 429 or 503 counts as failed, and the next cancel goes out at once. An open
        order it can't name or read isn't cancelled but counted; cancel such an order in the
        Robinhood app. Any other exception, such as a session that can't be renewed, stops the run
        at once, with a note in ``__notes__`` saying the cancel it stopped may have been accepted
        and counting the orders cancelled, failed, not attempted and not cancellable; a
        ``KeyboardInterrupt`` or a task cancellation that stops it once a cancel was sent carries
        the same note.

        The orders cancelled stay cancelled. Call ``get_all_open_crypto_orders`` to see what is
        left.

        Returns:
            The open orders read before cancelling, each once, as first read, when every open order
            was cancelled; ``[]`` when none is open, and then no cancel is sent.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            CancelAllError: At least one cancel failed, or at least one open order couldn't be named
                or read, after every other cancel was sent; ``uncancelled`` counts the open orders
                not cancelled. A cancel that failed once its POST was sent may have been accepted,
                so read the open orders before cancelling it again.
            RequestFailedError: The crypto account read or the history read failed; no cancel is
                sent.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts;
                no cancel is sent.
            MultipleProductAccountsError: Robinhood lists several crypto accounts for the login; no
                cancel is sent.
        """
        progress = CancelAllProgress()
        with noting_interrupt(progress):
            return self._run(cancel_open_orders(self._state, progress=progress))


class AsyncMethods(AsyncCore):
    """The crypto methods on ``AsyncClient``, as coroutines."""

    @requires_login
    async def load_crypto_profile(self) -> CryptoAccount | None:
        """Read the login's one crypto account.

        Returns:
            The crypto account, or ``None`` when the login has no crypto account.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts.
            MultipleProductAccountsError: Robinhood lists several crypto accounts for the login.
        """
        return await self._run(read_account(self._state))

    @requires_login
    async def get_crypto_currency_pairs(self) -> list[CryptoCurrencyPair]:
        """Read every crypto currency pair, with its exact order increments.

        Returns:
            Every pair, in Robinhood's order, from every page; ``[]`` when there are none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts.
        """
        return await self._run(read_pairs(self._state))

    @requires_login
    async def get_crypto_info(self, symbol: str) -> CryptoCurrencyPair:
        """Read the currency pair of one crypto asset, by its asset code or pair.

        Each call reads the pairs list again; nothing is remembered.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, or a pair as ``"<ASSET>-<QUOTE>"``, such
                as ``"DOGE-USD"``; trimmed and upper-cased.

        Returns:
            The first pair, in Robinhood's order, with that asset code and, for a pair, that quote
            code.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read, such as a
                listed pair's asset code.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts.
            UnknownCryptoPairError: No pair matches the symbol.
            TypeError: ``symbol`` isn't a ``str``.
            ValueError: ``symbol`` is empty once trimmed.
        """
        return await self._run(read_pair_by_symbol(self._state, symbol))

    @requires_login
    async def get_crypto_info_by_id(self, crypto_id: str) -> CryptoCurrencyPair:
        """Read the currency pair with one pair id.

        Each call reads the pairs list again and picks the pair with that id.

        Args:
            crypto_id: The pair's id, as ``get_crypto_id`` returns it.

        Returns:
            The pair with that id.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read, such as a
                listed pair's id.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts.
            UnknownCryptoPairError: No pair has the id.
            TypeError: ``crypto_id`` isn't a ``str``.
            ValueError: ``crypto_id`` is empty or holds a character other than an ASCII letter, a
                digit or ``-``.
        """
        return await self._run(read_pair_by_id(self._state, crypto_id))

    @requires_login
    async def get_crypto_id(self, symbol: str) -> str:
        """Read the pair id of one crypto asset, by its asset code or pair.

        Each call reads the pairs list again; nothing is remembered.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, or a pair as ``"<ASSET>-<QUOTE>"``, such
                as ``"DOGE-USD"``; trimmed and upper-cased.

        Returns:
            The id of the pair ``get_crypto_info`` finds.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read, such as a
                listed pair's asset code.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts.
            UnknownCryptoPairError: No pair matches the symbol.
            TypeError: ``symbol`` isn't a ``str``.
            ValueError: ``symbol`` is empty once trimmed.
            IncompleteResponseError: The pair found has no id.
        """
        return await self._run(read_pair_id(self._state, symbol))

    @requires_login
    async def get_crypto_quote(self, symbol: str) -> CryptoQuote:
        """Read the quote of one crypto asset, by its asset code or pair.

        Each call reads the pairs list again to find the pair, then reads its quote.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, or a pair as ``"<ASSET>-<QUOTE>"``, such
                as ``"DOGE-USD"``; trimmed and upper-cased.

        Returns:
            The quote of the pair ``get_crypto_info`` finds.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read, such as a
                listed pair's asset code.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts.
            UnknownCryptoPairError: No pair matches the symbol.
            TypeError: ``symbol`` isn't a ``str``.
            ValueError: ``symbol`` is empty once trimmed.
            IncompleteResponseError: The pair found has no id.
        """
        return await self._run(read_quote(self._state, symbol))

    @requires_login
    async def get_crypto_quote_by_id(self, crypto_id: str) -> CryptoQuote:
        """Read the quote of the currency pair with one pair id.

        Args:
            crypto_id: The pair's id, as ``get_crypto_id`` returns it.

        Returns:
            The pair's quote.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            TypeError: ``crypto_id`` isn't a ``str``.
            ValueError: ``crypto_id`` is empty or holds a character other than an ASCII letter, a
                digit or ``-``.
        """
        return await self._run(read_quote_by_id(self._state, checked_crypto_id(crypto_id)))

    @requires_login
    async def get_crypto_historicals(
        self,
        symbol: str,
        *,
        interval: CryptoInterval = "hour",
        span: CryptoSpan = "week",
        bounds: CryptoBounds = "24_7",
    ) -> list[CryptoHistoricalBar]:
        """Read the historical bars of one crypto asset, by its asset code or pair.

        Each call reads the pairs list again to find the pair, then reads its bars.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, or a pair as ``"<ASSET>-<QUOTE>"``, such
                as ``"DOGE-USD"``; trimmed and upper-cased.
            interval: Each bar's length: ``minute``, ``15second``, ``5minute``, ``10minute``,
                ``hour``, ``day`` or ``week``.
            span: How far back the bars go: ``hour``, ``day``, ``week``, ``month``, ``3month``,
                ``year`` or ``5year``.
            bounds: Which hours the bars cover: ``24_7``, ``extended``, ``regular`` or ``trading``.
                ``extended`` and ``trading`` need ``span="day"``.

        Returns:
            One bar per data point, in Robinhood's order, each carrying the answer's symbol; ``[]``
            when the answer holds no data point.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read, such as a
                listed pair's asset code.
            UnknownCryptoPairError: No pair matches the symbol.
            TypeError: An argument isn't a ``str``.
            ValueError: An argument's value is invalid, such as an empty symbol, a value outside its
                list, or ``extended`` or ``trading`` bounds with another span.
            IncompleteResponseError: The pair found has no id.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts,
                or the bars' answer has no ``data_points`` list.
        """
        return await self._run(
            read_historicals(self._state, symbol, interval=interval, span=span, bounds=bounds)
        )

    @requires_login
    async def get_crypto_positions(self) -> list[CryptoPosition]:
        """Read every crypto position, zero quantities included.

        It reads the crypto account listing before the positions.

        Returns:
            Every position, in Robinhood's order, from every page; ``[]`` when there are none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts.
            MultipleProductAccountsError: Robinhood lists several crypto accounts for the login.
        """
        return await self._run(read_positions(self._state))

    @requires_login
    async def get_open_crypto_positions(self) -> list[CryptoPosition]:
        """Read the crypto positions still held: those whose quantity is set and not zero.

        It reads the crypto account listing before the positions.

        Returns:
            The positions held, in Robinhood's order, from every page; ``[]`` when there are none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts.
            MultipleProductAccountsError: Robinhood lists several crypto accounts for the login.
        """
        return await self._run(read_open_positions(self._state))

    @requires_login
    async def order_buy_crypto_by_quantity(
        self,
        symbol: str,
        quantity: Decimal | str | int,
        *,
        time_in_force: str = "gtc",
        ref_id: str | None = None,
    ) -> CryptoOrder:
        """Place a market order to buy a quantity of a crypto asset.

        The price sent is the ask plus 1%, the collar Robinhood documents for a crypto market buy,
        rounded down to the pair's price increment. Where the increment is too coarse to put a price
        between the ask and that collar, the price sent is the ask rounded up instead, which can be
        more than 1% above the ask. Robinhood fills the order at the price sent or lower, and
        refuses it if the ask rises past that price first.

        The quantity is sent exactly as written: one off the pair's quantity increment
        (``min_order_quantity_increment``) is refused with ``ValueError``, never rounded.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, or its pair quoted in US dollars, such as
                ``"DOGE-USD"``; trimmed and upper-cased. The order goes to the one pair quoted in
                USD among those the symbol names.
            quantity: The quantity to buy, greater than zero.
            time_in_force: ``"gtc"`` (good till cancelled), the only value crypto orders accept;
                letter case and surrounding spaces are ignored.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens, as
                ``str(uuid.uuid4())`` writes it, sent as given; ``None`` sends a fresh one.

        Returns:
            The order as Robinhood answered it.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``float`` or ``bool`` number;
                nothing is sent.
            ValueError: An argument's value is invalid, such as a number zero or below or more than
                100 digits long on either side of the decimal point, or a symbol naming a pair not
                quoted in USD; nothing is sent. A quantity off the pair's increment raises it after
                the account and pairs reads; no quote or order is sent.
            NoCryptoAccountError: The account read finds no crypto account; nothing else is sent.
            MultipleProductAccountsError: The account read finds several crypto accounts; nothing
                else is sent.
            UnknownCryptoPairError: No pair matches the symbol; no order is sent.
            UnusableCryptoDataError: Robinhood's account, pair or quote data can't place the order,
                such as when the pairs the symbol names hold no single pair quoted in USD; no order
                is sent.
            RequestFailedError: A request failed. After some failures, such as a timeout or a 5xx,
                the order may have been placed: the error then says so, and its ``ref_id`` holds the
                ``ref_id`` sent. Find the order as the ``CryptoOrder`` with that ``ref_id`` among
                ``get_all_crypto_orders()`` before placing it again; don't rely on Robinhood
                deduplicating a resent ``ref_id``. The Error handling page gives the full rules:
                https://jartan-llc.github.io/greenrobin-stocks/error-handling.html#when-an-order-may-have-been-placed
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts;
                no order is sent. After the POST, a success reply with no body, one that can't be
                read as an order, or one holding no order id raises it too, and the order may have
                been placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
        """
        return await self._run(
            place_order(
                self._state,
                check_order(
                    symbol,
                    quantity,
                    "buy",
                    amount_name="quantity",
                    amount_in="quantity",
                    limit_price=None,
                    limit_required=False,
                    time_in_force=time_in_force,
                ),
                check_ref_id(ref_id),
            )
        )

    @requires_login
    async def order_buy_crypto_by_price(
        self,
        symbol: str,
        amount_in_dollars: Decimal | str | int,
        *,
        time_in_force: str = "gtc",
        ref_id: str | None = None,
    ) -> CryptoOrder:
        """Place a market order to buy a dollar amount of a crypto asset.

        The price sent is the ask plus 1%, the collar Robinhood documents for a crypto market buy,
        rounded down to the pair's price increment. Where the increment is too coarse to put a price
        between the ask and that collar, the price sent is the ask rounded up instead, which can be
        more than 1% above the ask. Robinhood fills the order at the price sent or lower, and
        refuses it if the ask rises past that price first.

        The quantity sent is the dollar amount divided by the reference price, rounded up to the
        pair's quantity step: never under the amount, and over it by less than one quantity step at
        the reference price, which is the ask as read, not the price sent.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, or its pair quoted in US dollars, such as
                ``"DOGE-USD"``; trimmed and upper-cased. The order goes to the one pair quoted in
                USD among those the symbol names.
            amount_in_dollars: The dollar amount to buy, greater than zero.
            time_in_force: ``"gtc"`` (good till cancelled), the only value crypto orders accept;
                letter case and surrounding spaces are ignored.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens, as
                ``str(uuid.uuid4())`` writes it, sent as given; ``None`` sends a fresh one.

        Returns:
            The order as Robinhood answered it.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``float`` or ``bool`` number;
                nothing is sent.
            ValueError: An argument's value is invalid, such as a number zero or below or more than
                100 digits long on either side of the decimal point, or a symbol naming a pair not
                quoted in USD; nothing is sent. An ``amount_in_dollars`` whose quantity is too long
                to send raises it after the account, pairs and quote reads; no order is sent.
            NoCryptoAccountError: The account read finds no crypto account; nothing else is sent.
            MultipleProductAccountsError: The account read finds several crypto accounts; nothing
                else is sent.
            UnknownCryptoPairError: No pair matches the symbol; no order is sent.
            UnusableCryptoDataError: Robinhood's account, pair or quote data can't place the order,
                such as when the pairs the symbol names hold no single pair quoted in USD; no order
                is sent.
            RequestFailedError: A request failed. After some failures, such as a timeout or a 5xx,
                the order may have been placed: the error then says so, and its ``ref_id`` holds the
                ``ref_id`` sent. Find the order as the ``CryptoOrder`` with that ``ref_id`` among
                ``get_all_crypto_orders()`` before placing it again; don't rely on Robinhood
                deduplicating a resent ``ref_id``. The Error handling page gives the full rules:
                https://jartan-llc.github.io/greenrobin-stocks/error-handling.html#when-an-order-may-have-been-placed
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts;
                no order is sent. After the POST, a success reply with no body, one that can't be
                read as an order, or one holding no order id raises it too, and the order may have
                been placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
        """
        return await self._run(
            place_order(
                self._state,
                check_order(
                    symbol,
                    amount_in_dollars,
                    "buy",
                    amount_name="amount_in_dollars",
                    amount_in="price",
                    limit_price=None,
                    limit_required=False,
                    time_in_force=time_in_force,
                ),
                check_ref_id(ref_id),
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
        ref_id: str | None = None,
    ) -> CryptoOrder:
        """Place a limit order to buy a quantity of a crypto asset.

        The limit price and quantity are sent exactly as written: one off the pair's increment
        (``min_order_price_increment`` or ``min_order_quantity_increment``) is refused with
        ``ValueError``, never rounded.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, or its pair quoted in US dollars, such as
                ``"DOGE-USD"``; trimmed and upper-cased. The order goes to the one pair quoted in
                USD among those the symbol names.
            quantity: The quantity to buy, greater than zero.
            limit_price: The limit price, greater than zero.
            time_in_force: ``"gtc"`` (good till cancelled), the only value crypto orders accept;
                letter case and surrounding spaces are ignored.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens, as
                ``str(uuid.uuid4())`` writes it, sent as given; ``None`` sends a fresh one.

        Returns:
            The order as Robinhood answered it.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``None``, ``float`` or ``bool``
                number; nothing is sent.
            ValueError: An argument's value is invalid, such as a number zero or below or more than
                100 digits long on either side of the decimal point, or a symbol naming a pair not
                quoted in USD; nothing is sent. A price or quantity off the pair's increment raises
                it after the account and pairs reads; no order is sent.
            NoCryptoAccountError: The account read finds no crypto account; nothing else is sent.
            MultipleProductAccountsError: The account read finds several crypto accounts; nothing
                else is sent.
            UnknownCryptoPairError: No pair matches the symbol; no order is sent.
            UnusableCryptoDataError: Robinhood's account or pair data can't place the order, such as
                when the pairs the symbol names hold no single pair quoted in USD; no order is sent.
            RequestFailedError: A request failed. After some failures, such as a timeout or a 5xx,
                the order may have been placed: the error then says so, and its ``ref_id`` holds the
                ``ref_id`` sent. Find the order as the ``CryptoOrder`` with that ``ref_id`` among
                ``get_all_crypto_orders()`` before placing it again; don't rely on Robinhood
                deduplicating a resent ``ref_id``. The Error handling page gives the full rules:
                https://jartan-llc.github.io/greenrobin-stocks/error-handling.html#when-an-order-may-have-been-placed
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts;
                no order is sent. After the POST, a success reply with no body, one that can't be
                read as an order, or one holding no order id raises it too, and the order may have
                been placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
        """
        return await self._run(
            place_order(
                self._state,
                check_order(
                    symbol,
                    quantity,
                    "buy",
                    amount_name="quantity",
                    amount_in="quantity",
                    limit_price=limit_price,
                    limit_required=True,
                    time_in_force=time_in_force,
                ),
                check_ref_id(ref_id),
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
        ref_id: str | None = None,
    ) -> CryptoOrder:
        """Place a limit order to buy a dollar amount of a crypto asset.

        The limit price is sent exactly as written: one off the pair's price increment
        (``min_order_price_increment``) is refused with ``ValueError``, never rounded.

        The quantity sent is the dollar amount divided by the reference price, rounded up to the
        pair's quantity step: never under the amount, and over it by less than one quantity step at
        the reference price, which is the limit price.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, or its pair quoted in US dollars, such as
                ``"DOGE-USD"``; trimmed and upper-cased. The order goes to the one pair quoted in
                USD among those the symbol names.
            amount_in_dollars: The dollar amount to buy, greater than zero.
            limit_price: The limit price, greater than zero.
            time_in_force: ``"gtc"`` (good till cancelled), the only value crypto orders accept;
                letter case and surrounding spaces are ignored.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens, as
                ``str(uuid.uuid4())`` writes it, sent as given; ``None`` sends a fresh one.

        Returns:
            The order as Robinhood answered it.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``None``, ``float`` or ``bool``
                number; nothing is sent.
            ValueError: An argument's value is invalid, such as a number zero or below or more than
                100 digits long on either side of the decimal point, or a symbol naming a pair not
                quoted in USD; nothing is sent. A limit price off the pair's increment raises it
                after the account and pairs reads; no order is sent. An ``amount_in_dollars`` whose
                quantity is too long to send raises it after those reads; no order is sent.
            NoCryptoAccountError: The account read finds no crypto account; nothing else is sent.
            MultipleProductAccountsError: The account read finds several crypto accounts; nothing
                else is sent.
            UnknownCryptoPairError: No pair matches the symbol; no order is sent.
            UnusableCryptoDataError: Robinhood's account or pair data can't place the order, such as
                when the pairs the symbol names hold no single pair quoted in USD; no order is sent.
            RequestFailedError: A request failed. After some failures, such as a timeout or a 5xx,
                the order may have been placed: the error then says so, and its ``ref_id`` holds the
                ``ref_id`` sent. Find the order as the ``CryptoOrder`` with that ``ref_id`` among
                ``get_all_crypto_orders()`` before placing it again; don't rely on Robinhood
                deduplicating a resent ``ref_id``. The Error handling page gives the full rules:
                https://jartan-llc.github.io/greenrobin-stocks/error-handling.html#when-an-order-may-have-been-placed
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts;
                no order is sent. After the POST, a success reply with no body, one that can't be
                read as an order, or one holding no order id raises it too, and the order may have
                been placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
        """
        return await self._run(
            place_order(
                self._state,
                check_order(
                    symbol,
                    amount_in_dollars,
                    "buy",
                    amount_name="amount_in_dollars",
                    amount_in="price",
                    limit_price=limit_price,
                    limit_required=True,
                    time_in_force=time_in_force,
                ),
                check_ref_id(ref_id),
            )
        )

    @requires_login
    async def order_sell_crypto_by_quantity(
        self,
        symbol: str,
        quantity: Decimal | str | int,
        *,
        time_in_force: str = "gtc",
        ref_id: str | None = None,
    ) -> CryptoOrder:
        """Place a market order to sell a quantity of a crypto asset.

        The price sent is the bid less 5%, the collar Robinhood documents for a crypto market sell,
        rounded up to the pair's price increment. Where the increment is too coarse to put a price
        between the bid and that collar, the price sent is the bid rounded down instead, which can
        be more than 5% below the bid. Robinhood fills the order at the price sent or higher, and
        refuses it if the bid falls past that price first.

        The quantity is sent exactly as written: one off the pair's quantity increment
        (``min_order_quantity_increment``) is refused with ``ValueError``, never rounded.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, or its pair quoted in US dollars, such as
                ``"DOGE-USD"``; trimmed and upper-cased. The order goes to the one pair quoted in
                USD among those the symbol names.
            quantity: The quantity to sell, greater than zero.
            time_in_force: ``"gtc"`` (good till cancelled), the only value crypto orders accept;
                letter case and surrounding spaces are ignored.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens, as
                ``str(uuid.uuid4())`` writes it, sent as given; ``None`` sends a fresh one.

        Returns:
            The order as Robinhood answered it.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``float`` or ``bool`` number;
                nothing is sent.
            ValueError: An argument's value is invalid, such as a number zero or below or more than
                100 digits long on either side of the decimal point, or a symbol naming a pair not
                quoted in USD; nothing is sent. A quantity off the pair's increment raises it after
                the account and pairs reads; no quote or order is sent.
            NoCryptoAccountError: The account read finds no crypto account; nothing else is sent.
            MultipleProductAccountsError: The account read finds several crypto accounts; nothing
                else is sent.
            UnknownCryptoPairError: No pair matches the symbol; no order is sent.
            UnusableCryptoDataError: Robinhood's account, pair or quote data can't place the order,
                such as when the pairs the symbol names hold no single pair quoted in USD; no order
                is sent.
            RequestFailedError: A request failed. After some failures, such as a timeout or a 5xx,
                the order may have been placed: the error then says so, and its ``ref_id`` holds the
                ``ref_id`` sent. Find the order as the ``CryptoOrder`` with that ``ref_id`` among
                ``get_all_crypto_orders()`` before placing it again; don't rely on Robinhood
                deduplicating a resent ``ref_id``. The Error handling page gives the full rules:
                https://jartan-llc.github.io/greenrobin-stocks/error-handling.html#when-an-order-may-have-been-placed
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts;
                no order is sent. After the POST, a success reply with no body, one that can't be
                read as an order, or one holding no order id raises it too, and the order may have
                been placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
        """
        return await self._run(
            place_order(
                self._state,
                check_order(
                    symbol,
                    quantity,
                    "sell",
                    amount_name="quantity",
                    amount_in="quantity",
                    limit_price=None,
                    limit_required=False,
                    time_in_force=time_in_force,
                ),
                check_ref_id(ref_id),
            )
        )

    @requires_login
    async def order_sell_crypto_by_price(
        self,
        symbol: str,
        amount_in_dollars: Decimal | str | int,
        *,
        time_in_force: str = "gtc",
        ref_id: str | None = None,
    ) -> CryptoOrder:
        """Place a market order to sell a dollar amount of a crypto asset.

        The price sent is the bid less 5%, the collar Robinhood documents for a crypto market sell,
        rounded up to the pair's price increment. Where the increment is too coarse to put a price
        between the bid and that collar, the price sent is the bid rounded down instead, which can
        be more than 5% below the bid. Robinhood fills the order at the price sent or higher, and
        refuses it if the bid falls past that price first.

        The quantity sent is the dollar amount divided by the reference price, rounded up to the
        pair's quantity step: never under the amount, and over it by less than one quantity step at
        the reference price, which is the bid rounded down to the pair's price increment, not the
        price sent. A sell rounded up may ask for more than you hold; Robinhood then refuses it with
        ``RequestRefusedError``. To close a whole position, sell it with
        ``order_sell_crypto_by_quantity``.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, or its pair quoted in US dollars, such as
                ``"DOGE-USD"``; trimmed and upper-cased. The order goes to the one pair quoted in
                USD among those the symbol names.
            amount_in_dollars: The dollar amount to sell, greater than zero.
            time_in_force: ``"gtc"`` (good till cancelled), the only value crypto orders accept;
                letter case and surrounding spaces are ignored.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens, as
                ``str(uuid.uuid4())`` writes it, sent as given; ``None`` sends a fresh one.

        Returns:
            The order as Robinhood answered it.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``float`` or ``bool`` number;
                nothing is sent.
            ValueError: An argument's value is invalid, such as a number zero or below or more than
                100 digits long on either side of the decimal point, or a symbol naming a pair not
                quoted in USD; nothing is sent. An ``amount_in_dollars`` whose quantity is too long
                to send raises it after the account, pairs and quote reads; no order is sent.
            NoCryptoAccountError: The account read finds no crypto account; nothing else is sent.
            MultipleProductAccountsError: The account read finds several crypto accounts; nothing
                else is sent.
            UnknownCryptoPairError: No pair matches the symbol; no order is sent.
            UnusableCryptoDataError: Robinhood's account, pair or quote data can't place the order,
                such as when the pairs the symbol names hold no single pair quoted in USD; no order
                is sent.
            RequestFailedError: A request failed. After some failures, such as a timeout or a 5xx,
                the order may have been placed: the error then says so, and its ``ref_id`` holds the
                ``ref_id`` sent. Find the order as the ``CryptoOrder`` with that ``ref_id`` among
                ``get_all_crypto_orders()`` before placing it again; don't rely on Robinhood
                deduplicating a resent ``ref_id``. The Error handling page gives the full rules:
                https://jartan-llc.github.io/greenrobin-stocks/error-handling.html#when-an-order-may-have-been-placed
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts;
                no order is sent. After the POST, a success reply with no body, one that can't be
                read as an order, or one holding no order id raises it too, and the order may have
                been placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
        """
        return await self._run(
            place_order(
                self._state,
                check_order(
                    symbol,
                    amount_in_dollars,
                    "sell",
                    amount_name="amount_in_dollars",
                    amount_in="price",
                    limit_price=None,
                    limit_required=False,
                    time_in_force=time_in_force,
                ),
                check_ref_id(ref_id),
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
        ref_id: str | None = None,
    ) -> CryptoOrder:
        """Place a limit order to sell a quantity of a crypto asset.

        The limit price and quantity are sent exactly as written: one off the pair's increment
        (``min_order_price_increment`` or ``min_order_quantity_increment``) is refused with
        ``ValueError``, never rounded.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, or its pair quoted in US dollars, such as
                ``"DOGE-USD"``; trimmed and upper-cased. The order goes to the one pair quoted in
                USD among those the symbol names.
            quantity: The quantity to sell, greater than zero.
            limit_price: The limit price, greater than zero.
            time_in_force: ``"gtc"`` (good till cancelled), the only value crypto orders accept;
                letter case and surrounding spaces are ignored.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens, as
                ``str(uuid.uuid4())`` writes it, sent as given; ``None`` sends a fresh one.

        Returns:
            The order as Robinhood answered it.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``None``, ``float`` or ``bool``
                number; nothing is sent.
            ValueError: An argument's value is invalid, such as a number zero or below or more than
                100 digits long on either side of the decimal point, or a symbol naming a pair not
                quoted in USD; nothing is sent. A price or quantity off the pair's increment raises
                it after the account and pairs reads; no order is sent.
            NoCryptoAccountError: The account read finds no crypto account; nothing else is sent.
            MultipleProductAccountsError: The account read finds several crypto accounts; nothing
                else is sent.
            UnknownCryptoPairError: No pair matches the symbol; no order is sent.
            UnusableCryptoDataError: Robinhood's account or pair data can't place the order, such as
                when the pairs the symbol names hold no single pair quoted in USD; no order is sent.
            RequestFailedError: A request failed. After some failures, such as a timeout or a 5xx,
                the order may have been placed: the error then says so, and its ``ref_id`` holds the
                ``ref_id`` sent. Find the order as the ``CryptoOrder`` with that ``ref_id`` among
                ``get_all_crypto_orders()`` before placing it again; don't rely on Robinhood
                deduplicating a resent ``ref_id``. The Error handling page gives the full rules:
                https://jartan-llc.github.io/greenrobin-stocks/error-handling.html#when-an-order-may-have-been-placed
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts;
                no order is sent. After the POST, a success reply with no body, one that can't be
                read as an order, or one holding no order id raises it too, and the order may have
                been placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
        """
        return await self._run(
            place_order(
                self._state,
                check_order(
                    symbol,
                    quantity,
                    "sell",
                    amount_name="quantity",
                    amount_in="quantity",
                    limit_price=limit_price,
                    limit_required=True,
                    time_in_force=time_in_force,
                ),
                check_ref_id(ref_id),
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
        ref_id: str | None = None,
    ) -> CryptoOrder:
        """Place a limit order to sell a dollar amount of a crypto asset.

        The limit price is sent exactly as written: one off the pair's price increment
        (``min_order_price_increment``) is refused with ``ValueError``, never rounded.

        The quantity sent is the dollar amount divided by the reference price, rounded up to the
        pair's quantity step: never under the amount, and over it by less than one quantity step at
        the reference price, which is the limit price. A sell rounded up may ask for more than you
        hold; Robinhood then refuses it with ``RequestRefusedError``. To close a whole position,
        sell it with ``order_sell_crypto_by_quantity``.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, or its pair quoted in US dollars, such as
                ``"DOGE-USD"``; trimmed and upper-cased. The order goes to the one pair quoted in
                USD among those the symbol names.
            amount_in_dollars: The dollar amount to sell, greater than zero.
            limit_price: The limit price, greater than zero.
            time_in_force: ``"gtc"`` (good till cancelled), the only value crypto orders accept;
                letter case and surrounding spaces are ignored.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens, as
                ``str(uuid.uuid4())`` writes it, sent as given; ``None`` sends a fresh one.

        Returns:
            The order as Robinhood answered it.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``None``, ``float`` or ``bool``
                number; nothing is sent.
            ValueError: An argument's value is invalid, such as a number zero or below or more than
                100 digits long on either side of the decimal point, or a symbol naming a pair not
                quoted in USD; nothing is sent. A limit price off the pair's increment raises it
                after the account and pairs reads; no order is sent. An ``amount_in_dollars`` whose
                quantity is too long to send raises it after those reads; no order is sent.
            NoCryptoAccountError: The account read finds no crypto account; nothing else is sent.
            MultipleProductAccountsError: The account read finds several crypto accounts; nothing
                else is sent.
            UnknownCryptoPairError: No pair matches the symbol; no order is sent.
            UnusableCryptoDataError: Robinhood's account or pair data can't place the order, such as
                when the pairs the symbol names hold no single pair quoted in USD; no order is sent.
            RequestFailedError: A request failed. After some failures, such as a timeout or a 5xx,
                the order may have been placed: the error then says so, and its ``ref_id`` holds the
                ``ref_id`` sent. Find the order as the ``CryptoOrder`` with that ``ref_id`` among
                ``get_all_crypto_orders()`` before placing it again; don't rely on Robinhood
                deduplicating a resent ``ref_id``. The Error handling page gives the full rules:
                https://jartan-llc.github.io/greenrobin-stocks/error-handling.html#when-an-order-may-have-been-placed
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts;
                no order is sent. After the POST, a success reply with no body, one that can't be
                read as an order, or one holding no order id raises it too, and the order may have
                been placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
        """
        return await self._run(
            place_order(
                self._state,
                check_order(
                    symbol,
                    amount_in_dollars,
                    "sell",
                    amount_name="amount_in_dollars",
                    amount_in="price",
                    limit_price=limit_price,
                    limit_required=True,
                    time_in_force=time_in_force,
                ),
                check_ref_id(ref_id),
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
        ref_id: str | None = None,
    ) -> CryptoOrder:
        """Place a crypto order: market or limit, by quantity or by dollar amount.

        A limit order sends its limit price as written. A market order's price carries the collar
        Robinhood documents for crypto market orders: for a buy, the ask plus 1%, rounded down to
        the pair's price increment; for a sell, the bid less 5%, rounded up to it. Where the
        increment is too coarse to put a price between the quote and its collar, a buy sends the ask
        rounded up and a sell the bid rounded down, which can be further from the quote than 1% or
        5%. Robinhood fills a market order at the price sent or better, and refuses it if the market
        moves past that price first. A quantity or limit price you give is sent exactly as written:
        one off the pair's increment (``min_order_price_increment`` or
        ``min_order_quantity_increment``) is refused with ``ValueError``, never rounded.

        With ``amount_in="price"``, the quantity sent is the dollar amount divided by the reference
        price, rounded up to the pair's quantity step: never under the amount, and over it by less
        than one quantity step at the reference price, which is the limit price for a limit order,
        the ask as read for a market buy and the bid rounded down to the pair's price increment for
        a market sell. A sell rounded up may ask for more than you hold; Robinhood then refuses it
        with ``RequestRefusedError``. To close a whole position, sell it with
        ``order_sell_crypto_by_quantity``.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, or its pair quoted in US dollars, such as
                ``"DOGE-USD"``; trimmed and upper-cased. The order goes to the one pair quoted in
                USD among those the symbol names.
            quantity_or_price: The quantity, or the dollar amount with ``amount_in="price"``,
                greater than zero.
            side: ``"buy"`` or ``"sell"``.
            amount_in: ``"quantity"`` or ``"price"`` (a dollar amount).
            limit_price: The limit price, greater than zero; ``None`` places a market order.
            time_in_force: ``"gtc"`` (good till cancelled), the only value crypto orders accept;
                letter case and surrounding spaces are ignored.
            ref_id: The order's ``ref_id``, a UUID in lower case with hyphens, as
                ``str(uuid.uuid4())`` writes it, sent as given; ``None`` sends a fresh one.

        Returns:
            The order as Robinhood answered it.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``float`` or ``bool`` number;
                nothing is sent.
            ValueError: An argument's value is invalid, such as a number zero or below or more than
                100 digits long on either side of the decimal point, or a symbol naming a pair not
                quoted in USD; nothing is sent. A price or quantity off the pair's increment raises
                it after the account and pairs reads; no quote or order is sent. A dollar
                ``quantity_or_price`` whose quantity is too long to send raises it after the account
                and pairs reads, and the quote read for a market order; no order is sent.
            NoCryptoAccountError: The account read finds no crypto account; nothing else is sent.
            MultipleProductAccountsError: The account read finds several crypto accounts; nothing
                else is sent.
            UnknownCryptoPairError: No pair matches the symbol; no order is sent.
            UnusableCryptoDataError: Robinhood's account, pair or quote data can't place the order,
                such as when the pairs the symbol names hold no single pair quoted in USD; no order
                is sent.
            RequestFailedError: A request failed. After some failures, such as a timeout or a 5xx,
                the order may have been placed: the error then says so, and its ``ref_id`` holds the
                ``ref_id`` sent. Find the order as the ``CryptoOrder`` with that ``ref_id`` among
                ``get_all_crypto_orders()`` before placing it again; don't rely on Robinhood
                deduplicating a resent ``ref_id``. The Error handling page gives the full rules:
                https://jartan-llc.github.io/greenrobin-stocks/error-handling.html#when-an-order-may-have-been-placed
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts;
                no order is sent. After the POST, a success reply with no body, one that can't be
                read as an order, or one holding no order id raises it too, and the order may have
                been placed: see ``RequestFailedError``.
            UnreadableFieldError: A read before the order's POST answered with a value a field can't
                read; no order is sent.
        """
        return await self._run(
            place_order(
                self._state,
                check_order(
                    symbol,
                    quantity_or_price,
                    side,
                    amount_name="quantity_or_price",
                    amount_in=amount_in,
                    limit_price=limit_price,
                    limit_required=False,
                    time_in_force=time_in_force,
                ),
                check_ref_id(ref_id),
            )
        )

    @requires_login
    async def get_all_crypto_orders(self) -> list[CryptoOrder]:
        """Read every crypto order: the whole order history, from every page.

        It reads the crypto account listing before the order history.

        It includes the orders placed through the official Crypto Trading API (the ``crypto_api``
        methods, such as ``order_crypto_api_limit``): Robinhood keeps them in the same order
        history.

        Returns:
            Every order, in Robinhood's order; ``[]`` when there are none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts.
            MultipleProductAccountsError: Robinhood lists several crypto accounts for the login.
        """
        return await self._run(read_orders(self._state))

    @requires_login
    async def get_all_open_crypto_orders(self) -> list[CryptoOrder]:
        """Read the open crypto orders.

        It reads the crypto account listing before the order history.

        An order is open when its ``cancel_url`` is set, whatever its ``state``. It reads the whole
        order history, from every page. Like ``get_all_crypto_orders``, it includes the open orders
        placed through the official Crypto Trading API.

        Returns:
            The open orders, in Robinhood's order; ``[]`` when there are none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: An open order holds a value a field can't read, its ``cancel_url``
                included, or a history item isn't a JSON object.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts.
            MultipleProductAccountsError: Robinhood lists several crypto accounts for the login.
        """
        return await self._run(read_open_orders(self._state))

    @requires_login
    async def get_crypto_order_info(self, order_id: str) -> CryptoOrder:
        """Read one crypto order by its id.

        Args:
            order_id: The order's id, such as a ``CryptoOrder``'s ``id``.

        Returns:
            The order.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: ``order_id`` isn't a ``str``.
            ValueError: ``order_id`` is empty or holds a character other than an ASCII letter, a
                digit or ``-``.
            RequestFailedError: A request failed.
            RequestRefusedError: Robinhood refused the request, such as a 404 for an order id it
                doesn't know.
            UnexpectedResponseError: Robinhood answered with an object that has no order id.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(read_order(self._state, order_id))

    @requires_login
    async def cancel_crypto_order(self, order_id: str) -> CryptoOrder | None:
        """Cancel one crypto order with one POST, resent only after a 401.

        Args:
            order_id: The order's id, such as a ``CryptoOrder``'s ``id``.

        Returns:
            The order Robinhood sends back, or ``None`` when its answer is empty: no body, or an
            empty object.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``order_id`` isn't a ``str``; nothing is sent.
            ValueError: ``order_id`` is empty or holds a character other than an ASCII letter, a
                digit or ``-``; nothing is sent.
            RequestFailedError: A request failed. Once the POST was sent, a failure Robinhood may
                have acted on (a 5xx, a redirect left unfollowed, a timeout, a dropped connection, a
                408 or a 409) carries a note that the cancel may have been accepted, so read the
                order with ``get_crypto_order_info`` before cancelling it again; any other 4xx
                refusal, or a failure before the POST was sent, carries none. A reply to the POST
                that isn't an order object, holds a value a field can't read, or is a non-empty
                object with no order id, raises ``UnexpectedResponseError``, with the reply as
                ``body``: Robinhood may have cancelled the order. The same outcome ends its message,
                with no note.
        """
        return await self._run(cancel_order(self._state, order_id))

    @requires_login
    async def cancel_all_crypto_orders(self) -> list[CryptoOrder]:
        """Cancel every open crypto order, one at a time, in Robinhood's order.

        It reads the crypto account listing before the order history.

        An order is open when its ``cancel_url`` is set, whatever its ``state``; it reads the whole
        order history to find them, and cancels an order the history lists twice once. Each cancel
        is sent as ``cancel_crypto_order`` sends it, to the URL built from the order's id, never to
        the received ``cancel_url``. It also tries to cancel the open orders placed through the
        official Crypto Trading API, which ``get_all_crypto_orders`` reads too.

        A failed cancel doesn't stop the rest: every open order it can name is tried, then
        ``CancelAllError`` holds the ids cancelled and the ids that failed. A cancel fails when it
        raises a ``RequestFailedError``, such as for an order that filled after the history was
        read, or for an answer it can't read, though Robinhood may have cancelled the order. A
        cancel answered 429 or 503 counts as failed, and the next cancel goes out at once. An open
        order it can't name or read isn't cancelled but counted; cancel such an order in the
        Robinhood app. Any other exception, such as a session that can't be renewed, stops the run
        at once, with a note in ``__notes__`` saying the cancel it stopped may have been accepted
        and counting the orders cancelled, failed, not attempted and not cancellable; a
        ``KeyboardInterrupt`` or a task cancellation that stops it once a cancel was sent carries
        the same note.

        The orders cancelled stay cancelled. Call ``get_all_open_crypto_orders`` to see what is
        left.

        Returns:
            The open orders read before cancelling, each once, as first read, when every open order
            was cancelled; ``[]`` when none is open, and then no cancel is sent.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            CancelAllError: At least one cancel failed, or at least one open order couldn't be named
                or read, after every other cancel was sent; ``uncancelled`` counts the open orders
                not cancelled. A cancel that failed once its POST was sent may have been accepted,
                so read the open orders before cancelling it again.
            RequestFailedError: The crypto account read or the history read failed; no cancel is
                sent.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts;
                no cancel is sent.
            MultipleProductAccountsError: Robinhood lists several crypto accounts for the login; no
                cancel is sent.
        """
        progress = CancelAllProgress()
        with noting_interrupt(progress):
            return await self._run(cancel_open_orders(self._state, progress=progress))
