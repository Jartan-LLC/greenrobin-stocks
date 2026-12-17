"""The stock order history methods of ``Client`` and ``AsyncClient``, each guarded.

Each method runs one routine. Both mixins hold the same methods with the same
docstrings, and nothing else, so the clients' member check finds no helper to clash with.
"""

import datetime
from collections.abc import Sequence
from typing import Unpack

from greenrobin_stocks._core import AsyncCore, SyncCore, requires_login
from greenrobin_stocks._stock_orders._history.matching import StockOrderFilters, find_orders
from greenrobin_stocks._stock_orders._history.models import StockOrder
from greenrobin_stocks._stock_orders._history.vocabulary import (
    read_stock_order,
    read_stock_orders,
)


class SyncMethods(SyncCore):
    """The stock order history methods on ``Client``."""

    @requires_login
    def get_all_stock_orders(
        self,
        *,
        account_number: str | Sequence[str] | None = None,
        start_date: str | datetime.date | None = None,
    ) -> list[StockOrder]:
        """Read the stock order history, every page of it.

        The history covers the default account, or the account or accounts given. The account
        listing is read first, to find the default or to match each number given; up to 12
        accounts are read with one request.

        Args:
            account_number: The account or accounts to read (a ``str``, or a sequence of ``str``);
                ``None`` reads the default account.
            start_date: Only the orders updated at or after this point in time. A ``datetime``
                must have a time zone; a ``datetime.date`` means midnight UTC that day; a ``str``,
                such as ``"2026-01-02"``, is sent as given, surrounding whitespace removed.

        Returns:
            Every order, in the order of the accounts given, each account's records in
            Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; a set or a
                generator raises it too. Also when ``start_date`` is a ``datetime`` with no time
                zone or isn't a ``datetime``, ``datetime.date`` or ``str``.
            ValueError: A number in ``account_number`` isn't ASCII letters and digits, the sequence
                is empty, or a number isn't one the listing holds, or matches two listed numbers
                only when letter case is ignored; a sequence's entry is named ``account_number[i]``.
                Also when ``start_date`` is an empty or blank string or a ``datetime`` outside the
                years 1 to 9999 once in UTC.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or
                lists several and marks none or several as the default.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts, or an order is of an account not asked for, or names none.
            UnreadableFieldError: Robinhood answered with a value a field can't read; or a
                listed entry isn't a JSON object, or, without ``account_number``, has an
                ``is_default`` that can't be read, or, given ``account_number``, has an
                ``account_number`` that isn't a string; or, without ``account_number``, the
                default account has no number or one that isn't ASCII letters and digits.
        """
        return self._run(
            read_stock_orders(self._state, account_number=account_number, start_date=start_date)
        )

    @requires_login
    def get_stock_order_info(self, order_id: str) -> StockOrder:
        """Read one stock order, with one request.

        Args:
            order_id: The order's id, such as a ``StockOrder``'s ``id``.

        Returns:
            The order.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: ``order_id`` isn't a ``str``.
            ValueError: ``order_id`` is empty or holds a character other than an ASCII
                letter, a digit or ``-``.
            RequestFailedError: A request failed.
            RequestRefusedError: No order has that id (a 404).
            UnexpectedResponseError: Robinhood answered with an object that has no order id.
            UnreadableFieldError: Robinhood answered with a value a field can't read, or with a
                success answer that isn't a JSON object, such as an empty body.
        """
        return self._run(read_stock_order(self._state, order_id))

    @requires_login
    def find_stock_orders(
        self,
        *,
        account_number: str | Sequence[str] | None = None,
        **filters: Unpack[StockOrderFilters],
    ) -> list[StockOrder]:
        """Read the stock orders that match every keyword given.

        The orders read are the default account's, or those of the account or accounts given.

        Every other keyword is a ``StockOrder`` field name, matched when the order's field
        equals the value (``cancel=None`` keeps the orders with no cancel URL), or ``symbol``,
        matched when the order is for that stock's instrument. A number field, such as
        ``quantity``, is compared as a number, so ``quantity=1`` matches ``"1.00000000"``; a time
        field takes a ``datetime`` with a time zone. A field that holds a list or a nested record,
        such as ``executions`` or ``executed_notional``, matches only ``None``. With no keyword
        but ``account_number``, every order read matches. A ``symbol`` costs one instrument
        request, sent before the account listing and the history's pages.

        Args:
            account_number: The account or accounts to read (a ``str``, or a sequence of ``str``);
                ``None`` reads the default account.
            **filters: Only these keywords, as ``StockOrderFilters`` types them, each optional;
                any other raises ``ValueError``. Each field also takes ``None``, matching an
                order where the field is absent:

                - ``id``: a ``str``.
                - ``ref_id``: a ``str``.
                - ``instrument_id``: a ``str``.
                - ``url``: a ``str``.
                - ``account``: a ``str``.
                - ``instrument``: a ``str``.
                - ``cancel``: a ``str``.
                - ``position``: a ``str``.
                - ``state``: a ``str``.
                - ``derived_state``: a ``str``.
                - ``side``: a ``str``.
                - ``type``: a ``str``.
                - ``time_in_force``: a ``str``.
                - ``trigger``: a ``str``.
                - ``market_hours``: a ``str``.
                - ``position_effect``: a ``str``.
                - ``extended_hours``: a ``bool``.
                - ``quantity``: a number: a ``Decimal``, ``str`` or ``int``.
                - ``cumulative_quantity``: a number: a ``Decimal``, ``str`` or ``int``.
                - ``average_price``: a number: a ``Decimal``, ``str`` or ``int``.
                - ``price``: a number: a ``Decimal``, ``str`` or ``int``.
                - ``stop_price``: a number: a ``Decimal``, ``str`` or ``int``.
                - ``preset_percent_limit``: a number: a ``Decimal``, ``str`` or ``int``.
                - ``fees``: a number: a ``Decimal``, ``str`` or ``int``.
                - ``sec_fees``: a number: a ``Decimal``, ``str`` or ``int``.
                - ``taf_fees``: a number: a ``Decimal``, ``str`` or ``int``.
                - ``cat_fees``: a number: a ``Decimal``, ``str`` or ``int``.
                - ``executions``: ``None`` only.
                - ``executed_notional``: ``None`` only.
                - ``dollar_based_amount``: ``None`` only.
                - ``total_notional``: ``None`` only.
                - ``created_at``: a ``datetime`` with a time zone.
                - ``updated_at``: a ``datetime`` with a time zone.
                - ``last_transaction_at``: a ``datetime`` with a time zone.
                - ``account_number_rhs``: a ``str``.
                - ``has_ipo_access_custom_price_limit``: a ``bool``.
                - ``ipo_access_cancellation_reason``: a ``str``.
                - ``is_editable``: a ``bool``.
                - ``is_ipo_access_order``: a ``bool``.
                - ``is_ipo_access_price_finalized``: a ``bool``.
                - ``is_primary_account``: a ``bool``.
                - ``is_visible_to_user``: a ``bool``.
                - ``last_update_version``: an ``int``.
                - ``order_form_type``: a ``str``.
                - ``order_form_version``: an ``int``.
                - ``override_day_trade_checks``: a ``bool``.
                - ``override_dtbp_checks``: a ``bool``.
                - ``placed_agent``: a ``str``.
                - ``response_category``: a ``str``.
                - ``tax_lot_selection_type``: a ``str``.
                - ``user_cancel_request_state``: a ``str``.
                - ``user_uuid``: a ``str``.
                - ``symbol``: a ticker, matched by its instrument.

        Returns:
            The matching orders, in the order of the accounts given, each account's records in
            Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            ValueError: A number in ``account_number`` isn't ASCII letters and digits, the sequence
                is empty, or a number isn't one the listing holds, or matches two listed numbers
                only when letter case is ignored; a sequence's entry is named ``account_number[i]``.
                Also when another keyword is neither a ``StockOrder`` field nor ``symbol``, such as
                one only in ``.raw``, or the symbol is empty or holds a comma.
            TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; a set or a
                generator raises it too. Also when a number field's value is a ``float``, a ``bool``
                or another type that can't be read exactly, a list or nested-record field's value
                isn't ``None``, another field's value is neither ``None`` nor of the field's type, a
                whole-number field's value is a ``bool``, a time field's ``datetime`` has no time
                zone, or ``symbol`` isn't a ``str``.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or
                lists several and marks none or several as the default.
            UnknownSymbolError: Robinhood doesn't know the symbol.
            IncompleteResponseError: The symbol's instrument has no id; its ``subject`` is the
                symbol as sent, trimmed and upper-cased.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts; the instrument lookup's answer has no ``results`` list, more than one
                instrument, or a result that isn't an object; or an order is of an account not
                asked for, or names none.
            UnreadableFieldError: Robinhood answered with a value a field can't read; or a
                listed entry isn't a JSON object, or, without ``account_number``, has an
                ``is_default`` that can't be read, or, given ``account_number``, has an
                ``account_number`` that isn't a string; or, without ``account_number``, the
                default account has no number or one that isn't ASCII letters and digits.
        """
        return self._run(find_orders(self._state, filters, account_number))


class AsyncMethods(AsyncCore):
    """The stock order history methods on ``AsyncClient``, as coroutines."""

    @requires_login
    async def get_all_stock_orders(
        self,
        *,
        account_number: str | Sequence[str] | None = None,
        start_date: str | datetime.date | None = None,
    ) -> list[StockOrder]:
        """Read the stock order history, every page of it.

        The history covers the default account, or the account or accounts given. The account
        listing is read first, to find the default or to match each number given; up to 12
        accounts are read with one request.

        Args:
            account_number: The account or accounts to read (a ``str``, or a sequence of ``str``);
                ``None`` reads the default account.
            start_date: Only the orders updated at or after this point in time. A ``datetime``
                must have a time zone; a ``datetime.date`` means midnight UTC that day; a ``str``,
                such as ``"2026-01-02"``, is sent as given, surrounding whitespace removed.

        Returns:
            Every order, in the order of the accounts given, each account's records in
            Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; a set or a
                generator raises it too. Also when ``start_date`` is a ``datetime`` with no time
                zone or isn't a ``datetime``, ``datetime.date`` or ``str``.
            ValueError: A number in ``account_number`` isn't ASCII letters and digits, the sequence
                is empty, or a number isn't one the listing holds, or matches two listed numbers
                only when letter case is ignored; a sequence's entry is named ``account_number[i]``.
                Also when ``start_date`` is an empty or blank string or a ``datetime`` outside the
                years 1 to 9999 once in UTC.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or
                lists several and marks none or several as the default.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts, or an order is of an account not asked for, or names none.
            UnreadableFieldError: Robinhood answered with a value a field can't read; or a
                listed entry isn't a JSON object, or, without ``account_number``, has an
                ``is_default`` that can't be read, or, given ``account_number``, has an
                ``account_number`` that isn't a string; or, without ``account_number``, the
                default account has no number or one that isn't ASCII letters and digits.
        """
        return await self._run(
            read_stock_orders(self._state, account_number=account_number, start_date=start_date)
        )

    @requires_login
    async def get_stock_order_info(self, order_id: str) -> StockOrder:
        """Read one stock order, with one request.

        Args:
            order_id: The order's id, such as a ``StockOrder``'s ``id``.

        Returns:
            The order.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: ``order_id`` isn't a ``str``.
            ValueError: ``order_id`` is empty or holds a character other than an ASCII
                letter, a digit or ``-``.
            RequestFailedError: A request failed.
            RequestRefusedError: No order has that id (a 404).
            UnexpectedResponseError: Robinhood answered with an object that has no order id.
            UnreadableFieldError: Robinhood answered with a value a field can't read, or with a
                success answer that isn't a JSON object, such as an empty body.
        """
        return await self._run(read_stock_order(self._state, order_id))

    @requires_login
    async def find_stock_orders(
        self,
        *,
        account_number: str | Sequence[str] | None = None,
        **filters: Unpack[StockOrderFilters],
    ) -> list[StockOrder]:
        """Read the stock orders that match every keyword given.

        The orders read are the default account's, or those of the account or accounts given.

        Every other keyword is a ``StockOrder`` field name, matched when the order's field
        equals the value (``cancel=None`` keeps the orders with no cancel URL), or ``symbol``,
        matched when the order is for that stock's instrument. A number field, such as
        ``quantity``, is compared as a number, so ``quantity=1`` matches ``"1.00000000"``; a time
        field takes a ``datetime`` with a time zone. A field that holds a list or a nested record,
        such as ``executions`` or ``executed_notional``, matches only ``None``. With no keyword
        but ``account_number``, every order read matches. A ``symbol`` costs one instrument
        request, sent before the account listing and the history's pages.

        Args:
            account_number: The account or accounts to read (a ``str``, or a sequence of ``str``);
                ``None`` reads the default account.
            **filters: Only these keywords, as ``StockOrderFilters`` types them, each optional;
                any other raises ``ValueError``. Each field also takes ``None``, matching an
                order where the field is absent:

                - ``id``: a ``str``.
                - ``ref_id``: a ``str``.
                - ``instrument_id``: a ``str``.
                - ``url``: a ``str``.
                - ``account``: a ``str``.
                - ``instrument``: a ``str``.
                - ``cancel``: a ``str``.
                - ``position``: a ``str``.
                - ``state``: a ``str``.
                - ``derived_state``: a ``str``.
                - ``side``: a ``str``.
                - ``type``: a ``str``.
                - ``time_in_force``: a ``str``.
                - ``trigger``: a ``str``.
                - ``market_hours``: a ``str``.
                - ``position_effect``: a ``str``.
                - ``extended_hours``: a ``bool``.
                - ``quantity``: a number: a ``Decimal``, ``str`` or ``int``.
                - ``cumulative_quantity``: a number: a ``Decimal``, ``str`` or ``int``.
                - ``average_price``: a number: a ``Decimal``, ``str`` or ``int``.
                - ``price``: a number: a ``Decimal``, ``str`` or ``int``.
                - ``stop_price``: a number: a ``Decimal``, ``str`` or ``int``.
                - ``preset_percent_limit``: a number: a ``Decimal``, ``str`` or ``int``.
                - ``fees``: a number: a ``Decimal``, ``str`` or ``int``.
                - ``sec_fees``: a number: a ``Decimal``, ``str`` or ``int``.
                - ``taf_fees``: a number: a ``Decimal``, ``str`` or ``int``.
                - ``cat_fees``: a number: a ``Decimal``, ``str`` or ``int``.
                - ``executions``: ``None`` only.
                - ``executed_notional``: ``None`` only.
                - ``dollar_based_amount``: ``None`` only.
                - ``total_notional``: ``None`` only.
                - ``created_at``: a ``datetime`` with a time zone.
                - ``updated_at``: a ``datetime`` with a time zone.
                - ``last_transaction_at``: a ``datetime`` with a time zone.
                - ``account_number_rhs``: a ``str``.
                - ``has_ipo_access_custom_price_limit``: a ``bool``.
                - ``ipo_access_cancellation_reason``: a ``str``.
                - ``is_editable``: a ``bool``.
                - ``is_ipo_access_order``: a ``bool``.
                - ``is_ipo_access_price_finalized``: a ``bool``.
                - ``is_primary_account``: a ``bool``.
                - ``is_visible_to_user``: a ``bool``.
                - ``last_update_version``: an ``int``.
                - ``order_form_type``: a ``str``.
                - ``order_form_version``: an ``int``.
                - ``override_day_trade_checks``: a ``bool``.
                - ``override_dtbp_checks``: a ``bool``.
                - ``placed_agent``: a ``str``.
                - ``response_category``: a ``str``.
                - ``tax_lot_selection_type``: a ``str``.
                - ``user_cancel_request_state``: a ``str``.
                - ``user_uuid``: a ``str``.
                - ``symbol``: a ticker, matched by its instrument.

        Returns:
            The matching orders, in the order of the accounts given, each account's records in
            Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            ValueError: A number in ``account_number`` isn't ASCII letters and digits, the sequence
                is empty, or a number isn't one the listing holds, or matches two listed numbers
                only when letter case is ignored; a sequence's entry is named ``account_number[i]``.
                Also when another keyword is neither a ``StockOrder`` field nor ``symbol``, such as
                one only in ``.raw``, or the symbol is empty or holds a comma.
            TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; a set or a
                generator raises it too. Also when a number field's value is a ``float``, a ``bool``
                or another type that can't be read exactly, a list or nested-record field's value
                isn't ``None``, another field's value is neither ``None`` nor of the field's type, a
                whole-number field's value is a ``bool``, a time field's ``datetime`` has no time
                zone, or ``symbol`` isn't a ``str``.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or
                lists several and marks none or several as the default.
            UnknownSymbolError: Robinhood doesn't know the symbol.
            IncompleteResponseError: The symbol's instrument has no id; its ``subject`` is the
                symbol as sent, trimmed and upper-cased.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts; the instrument lookup's answer has no ``results`` list, more than one
                instrument, or a result that isn't an object; or an order is of an account not
                asked for, or names none.
            UnreadableFieldError: Robinhood answered with a value a field can't read; or a
                listed entry isn't a JSON object, or, without ``account_number``, has an
                ``is_default`` that can't be read, or, given ``account_number``, has an
                ``account_number`` that isn't a string; or, without ``account_number``, the
                default account has no number or one that isn't ASCII letters and digits.
        """
        return await self._run(find_orders(self._state, filters, account_number))
