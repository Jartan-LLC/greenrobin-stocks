"""The market methods of ``Client`` and ``AsyncClient``, each a thin pair over one routine."""

import datetime

from greenrobin_stocks._core import AsyncCore, SyncCore
from greenrobin_stocks._market_data._markets.models import Market, MarketHours, Mover
from greenrobin_stocks._market_data._markets.reads import (
    market_hours,
    markets,
    next_open_hours,
    next_open_hours_after_date,
    today_hours,
    top_movers_sp500,
)


class SyncMethods(SyncCore):
    """The market methods on ``Client``."""

    def get_markets(self) -> list[Market]:
        """Read the markets Robinhood lists, every page of them.

        Sends one request per page of the list.

        Returns:
            Every market, in Robinhood's order; ``[]`` when it lists none.

        Raises:
            UnreadableFieldError: A field of an answer can't be read.
            RequestFailedError: A request failed, such as ``RequestRefusedError`` for a failure
                status or ``UnexpectedResponseError`` for a malformed answer, for the whole
                call.
        """
        return self._run(markets(self._state))

    def get_market_today_hours(self, market: str) -> MarketHours:
        """Read a market's hours today.

        Reads the whole markets list, one request per page, then requests the ``todays_hours``
        link of the first market whose MIC matches ``market``.

        Args:
            market: The market's MIC, such as ``"XNYS"``; trimmed, and matched without
                regard to case.

        Returns:
            The market's hours today.

        Raises:
            TypeError: ``market`` isn't a ``str``; nothing is sent.
            ValueError: ``market`` is empty after trimming, or holds anything but letters
                and digits; nothing is sent.
            UnknownMarketError: No listed market has the MIC; no hours are requested.
            IncompleteResponseError: The market has no ``todays_hours`` link, or one off
                Robinhood's HTTPS hosts; it isn't requested.
            UnreadableFieldError: A listed item isn't an object or has a ``mic`` that isn't a
                string, or the matching market or an hours answer holds a field that can't
                be read. Another market's other fields aren't read.
            RequestFailedError: A request failed, such as ``RequestRefusedError`` for a failure
                status or ``UnexpectedResponseError`` for a malformed answer, for the whole
                call.
        """
        return self._run(today_hours(self._state, market))

    def get_market_next_open_hours(self, market: str) -> MarketHours:
        """Read a market's hours on the next day it opens.

        Reads today's hours as ``get_market_today_hours`` does, then requests their
        ``next_open_hours`` link: the list's pages plus two requests.

        Args:
            market: The market's MIC, such as ``"XNYS"``; trimmed, and matched without
                regard to case.

        Returns:
            The market's hours on the next day it opens.

        Raises:
            TypeError: ``market`` isn't a ``str``; nothing is sent.
            ValueError: ``market`` is empty after trimming, or holds anything but letters
                and digits; nothing is sent.
            UnknownMarketError: No listed market has the MIC; no hours are requested.
            IncompleteResponseError: The market has no ``todays_hours`` link, or the hours
                no ``next_open_hours`` link, or one is off Robinhood's HTTPS hosts; it
                isn't requested.
            UnreadableFieldError: A listed item isn't an object or has a ``mic`` that isn't a
                string, or the matching market or an hours answer holds a field that can't
                be read. Another market's other fields aren't read.
            RequestFailedError: A request failed, such as ``RequestRefusedError`` for a failure
                status or ``UnexpectedResponseError`` for a malformed answer, for the whole
                call.
        """
        return self._run(next_open_hours(self._state, market))

    def get_market_hours(self, market: str, date: str | datetime.date) -> MarketHours:
        """Read a market's hours on a date.

        Sends one request, to ``markets/<MARKET>/hours/<date>/``.

        Args:
            market: The market's MIC, such as ``"XNYS"``; trimmed and upper-cased before it is
                sent.
            date: The day, a ``datetime.date`` or a ``str`` written ``YYYY-MM-DD``; past
                and future days are accepted.

        Returns:
            The market's hours on that day.

        Raises:
            TypeError: ``market`` isn't a ``str``, or ``date`` is a ``datetime``, whose day
                depends on its time zone, or isn't a ``datetime.date`` or ``str``; nothing is
                sent.
            ValueError: ``market`` is empty after trimming or holds anything but letters
                and digits, or ``date`` is a string not written ``YYYY-MM-DD`` or naming no
                calendar day; nothing is sent.
            UnreadableFieldError: A field of an answer can't be read.
            RequestFailedError: A request failed, such as ``RequestRefusedError`` for a failure
                status or ``UnexpectedResponseError`` for a malformed answer, for the whole call. A
                market Robinhood doesn't know raises ``RequestRefusedError`` with Robinhood's
                status, such as 404, not ``UnknownMarketError``, since this read sends the MIC
                without reading the markets list.
        """
        return self._run(market_hours(self._state, market, date))

    def get_market_next_open_hours_after_date(
        self, market: str, date: str | datetime.date
    ) -> MarketHours:
        """Read a market's hours on the first day it opens after a date.

        Sends two requests: the hours on ``date``, then their ``next_open_hours`` link.

        Args:
            market: The market's MIC, such as ``"XNYS"``; trimmed and upper-cased before it is
                sent.
            date: The day, a ``datetime.date`` or a ``str`` written ``YYYY-MM-DD``.

        Returns:
            The market's hours on the next day it opens after ``date``.

        Raises:
            TypeError: ``market`` isn't a ``str``, or ``date`` is a ``datetime``, whose day
                depends on its time zone, or isn't a ``datetime.date`` or ``str``; nothing is
                sent.
            ValueError: ``market`` is empty after trimming or holds anything but letters
                and digits, or ``date`` is a string not written ``YYYY-MM-DD`` or naming no
                calendar day; nothing is sent.
            IncompleteResponseError: The hours have no ``next_open_hours`` link, or one off
                Robinhood's HTTPS hosts; it isn't requested.
            UnreadableFieldError: A field of an answer can't be read.
            RequestFailedError: A request failed, such as ``RequestRefusedError`` for a failure
                status or ``UnexpectedResponseError`` for a malformed answer, for the whole call. A
                market Robinhood doesn't know raises ``RequestRefusedError`` with Robinhood's
                status, such as 404, not ``UnknownMarketError``, since this read sends the MIC
                without reading the markets list.
        """
        return self._run(next_open_hours_after_date(self._state, market, date))

    def get_top_movers_sp500(self, direction: str) -> list[Mover]:
        """Read the S&P 500's biggest movers up or down, every page of them.

        Sends one request per page of ``midlands/movers/sp500/?direction=``.

        Args:
            direction: ``"up"`` or ``"down"``; trimmed and lower-cased before it is sent.

        Returns:
            Every mover, in Robinhood's order; ``[]`` when there are none.

        Raises:
            TypeError: ``direction`` isn't a ``str``; nothing is sent.
            ValueError: ``direction`` isn't ``up`` or ``down``; nothing is sent.
            UnreadableFieldError: A field of an answer can't be read.
            RequestFailedError: A request failed, such as ``RequestRefusedError`` for a failure
                status or ``UnexpectedResponseError`` for a malformed answer, for the whole
                call.
        """
        return self._run(top_movers_sp500(self._state, direction))


class AsyncMethods(AsyncCore):
    """The market methods on ``AsyncClient``, as coroutines."""

    async def get_markets(self) -> list[Market]:
        """Read the markets Robinhood lists, every page of them, as ``Client.get_markets`` does.

        Sends one request per page of the list.

        Returns:
            Every market, in Robinhood's order; ``[]`` when it lists none.

        Raises:
            UnreadableFieldError: A field of an answer can't be read.
            RequestFailedError: A request failed, such as ``RequestRefusedError`` for a failure
                status or ``UnexpectedResponseError`` for a malformed answer, for the whole
                call.
        """
        return await self._run(markets(self._state))

    async def get_market_today_hours(self, market: str) -> MarketHours:
        """Read a market's hours today, as ``Client.get_market_today_hours`` does.

        Reads the whole markets list, one request per page, then requests the ``todays_hours``
        link of the first market whose MIC matches ``market``.

        Args:
            market: The market's MIC, such as ``"XNYS"``; trimmed, and matched without
                regard to case.

        Returns:
            The market's hours today.

        Raises:
            TypeError: ``market`` isn't a ``str``; nothing is sent.
            ValueError: ``market`` is empty after trimming, or holds anything but letters
                and digits; nothing is sent.
            UnknownMarketError: No listed market has the MIC; no hours are requested.
            IncompleteResponseError: The market has no ``todays_hours`` link, or one off
                Robinhood's HTTPS hosts; it isn't requested.
            UnreadableFieldError: A listed item isn't an object or has a ``mic`` that isn't a
                string, or the matching market or an hours answer holds a field that can't
                be read. Another market's other fields aren't read.
            RequestFailedError: A request failed, such as ``RequestRefusedError`` for a failure
                status or ``UnexpectedResponseError`` for a malformed answer, for the whole
                call.
        """
        return await self._run(today_hours(self._state, market))

    async def get_market_next_open_hours(self, market: str) -> MarketHours:
        """Read a market's hours on the next day it opens.

        Works as ``Client.get_market_next_open_hours`` does.

        Reads today's hours as ``get_market_today_hours`` does, then requests their
        ``next_open_hours`` link: the list's pages plus two requests.

        Args:
            market: The market's MIC, such as ``"XNYS"``; trimmed, and matched without
                regard to case.

        Returns:
            The market's hours on the next day it opens.

        Raises:
            TypeError: ``market`` isn't a ``str``; nothing is sent.
            ValueError: ``market`` is empty after trimming, or holds anything but letters
                and digits; nothing is sent.
            UnknownMarketError: No listed market has the MIC; no hours are requested.
            IncompleteResponseError: The market has no ``todays_hours`` link, or the hours
                no ``next_open_hours`` link, or one is off Robinhood's HTTPS hosts; it
                isn't requested.
            UnreadableFieldError: A listed item isn't an object or has a ``mic`` that isn't a
                string, or the matching market or an hours answer holds a field that can't
                be read. Another market's other fields aren't read.
            RequestFailedError: A request failed, such as ``RequestRefusedError`` for a failure
                status or ``UnexpectedResponseError`` for a malformed answer, for the whole
                call.
        """
        return await self._run(next_open_hours(self._state, market))

    async def get_market_hours(self, market: str, date: str | datetime.date) -> MarketHours:
        """Read a market's hours on a date, as ``Client.get_market_hours`` does.

        Sends one request, to ``markets/<MARKET>/hours/<date>/``.

        Args:
            market: The market's MIC, such as ``"XNYS"``; trimmed and upper-cased before it is
                sent.
            date: The day, a ``datetime.date`` or a ``str`` written ``YYYY-MM-DD``; past
                and future days are accepted.

        Returns:
            The market's hours on that day.

        Raises:
            TypeError: ``market`` isn't a ``str``, or ``date`` is a ``datetime``, whose day
                depends on its time zone, or isn't a ``datetime.date`` or ``str``; nothing is
                sent.
            ValueError: ``market`` is empty after trimming or holds anything but letters
                and digits, or ``date`` is a string not written ``YYYY-MM-DD`` or naming no
                calendar day; nothing is sent.
            UnreadableFieldError: A field of an answer can't be read.
            RequestFailedError: A request failed, such as ``RequestRefusedError`` for a failure
                status or ``UnexpectedResponseError`` for a malformed answer, for the whole call. A
                market Robinhood doesn't know raises ``RequestRefusedError`` with Robinhood's
                status, such as 404, not ``UnknownMarketError``, since this read sends the MIC
                without reading the markets list.
        """
        return await self._run(market_hours(self._state, market, date))

    async def get_market_next_open_hours_after_date(
        self, market: str, date: str | datetime.date
    ) -> MarketHours:
        """Read a market's hours on the first day it opens after a date.

        Works as ``Client.get_market_next_open_hours_after_date`` does.

        Sends two requests: the hours on ``date``, then their ``next_open_hours`` link.

        Args:
            market: The market's MIC, such as ``"XNYS"``; trimmed and upper-cased before it is
                sent.
            date: The day, a ``datetime.date`` or a ``str`` written ``YYYY-MM-DD``.

        Returns:
            The market's hours on the next day it opens after ``date``.

        Raises:
            TypeError: ``market`` isn't a ``str``, or ``date`` is a ``datetime``, whose day
                depends on its time zone, or isn't a ``datetime.date`` or ``str``; nothing is
                sent.
            ValueError: ``market`` is empty after trimming or holds anything but letters
                and digits, or ``date`` is a string not written ``YYYY-MM-DD`` or naming no
                calendar day; nothing is sent.
            IncompleteResponseError: The hours have no ``next_open_hours`` link, or one off
                Robinhood's HTTPS hosts; it isn't requested.
            UnreadableFieldError: A field of an answer can't be read.
            RequestFailedError: A request failed, such as ``RequestRefusedError`` for a failure
                status or ``UnexpectedResponseError`` for a malformed answer, for the whole call. A
                market Robinhood doesn't know raises ``RequestRefusedError`` with Robinhood's
                status, such as 404, not ``UnknownMarketError``, since this read sends the MIC
                without reading the markets list.
        """
        return await self._run(next_open_hours_after_date(self._state, market, date))

    async def get_top_movers_sp500(self, direction: str) -> list[Mover]:
        """Read the S&P 500's biggest movers up or down, every page of them.

        Works as ``Client.get_top_movers_sp500`` does.

        Sends one request per page of ``midlands/movers/sp500/?direction=``.

        Args:
            direction: ``"up"`` or ``"down"``; trimmed and lower-cased before it is sent.

        Returns:
            Every mover, in Robinhood's order; ``[]`` when there are none.

        Raises:
            TypeError: ``direction`` isn't a ``str``; nothing is sent.
            ValueError: ``direction`` isn't ``up`` or ``down``; nothing is sent.
            UnreadableFieldError: A field of an answer can't be read.
            RequestFailedError: A request failed, such as ``RequestRefusedError`` for a failure
                status or ``UnexpectedResponseError`` for a malformed answer, for the whole
                call.
        """
        return await self._run(top_movers_sp500(self._state, direction))
