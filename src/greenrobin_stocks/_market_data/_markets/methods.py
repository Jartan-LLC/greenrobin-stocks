"""The market methods of ``Client`` and ``AsyncClient``, each a thin pair over one routine."""

import datetime
from typing import Literal, TypeAlias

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

MoverDirection: TypeAlias = Literal["up", "down"]


class SyncMethods(SyncCore):
    """The market methods on ``Client``."""

    def get_markets(self) -> list[Market]:
        """Read the markets Robinhood lists, every page of them.

        Sends one request per page of the list.

        Returns:
            Every market, in Robinhood's order; ``[]`` when it lists none.

        Raises:
            UnreadableFieldError: A field of an answer can't be read.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts.
            RequestFailedError: A request failed.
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
            TypeError: ``market`` isn't a ``str``.
            ValueError: ``market`` is empty after trimming, or holds anything but letters and
                digits.
            UnknownMarketError: No listed market has the MIC.
            IncompleteResponseError: The market has no ``todays_hours`` link.
            UnreadableFieldError: A listed item isn't an object or its ``mic`` can't be read,
                or the matching market or the hours answer holds a value a field can't read.
            UnexpectedResponseError: A page of the markets list isn't a page of results, or
                links off Robinhood's hosts; or the market's ``todays_hours`` link doesn't
                parse or is off Robinhood's HTTPS hosts, and isn't requested.
            RequestFailedError: A request failed.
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
            TypeError: ``market`` isn't a ``str``.
            ValueError: ``market`` is empty after trimming, or holds anything but letters and
                digits.
            UnknownMarketError: No listed market has the MIC.
            IncompleteResponseError: The market has no ``todays_hours`` link, or the hours
                no ``next_open_hours`` link.
            UnreadableFieldError: A listed item isn't an object or its ``mic`` can't be read,
                or the matching market or an hours answer holds a value a field can't read.
            UnexpectedResponseError: A page of the markets list isn't a page of results, or
                links off Robinhood's hosts; or the market's ``todays_hours`` link or the
                hours' ``next_open_hours`` link doesn't parse or is off Robinhood's HTTPS
                hosts, and isn't requested.
            RequestFailedError: A request failed.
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
                depends on its time zone, or isn't a ``datetime.date`` or ``str``.
            ValueError: ``market`` is empty after trimming or holds anything but letters and
                digits, or ``date`` is a string not written ``YYYY-MM-DD`` or naming no calendar
                day.
            UnreadableFieldError: A field of an answer can't be read.
            RequestRefusedError: Robinhood answered with an error status, such as 404 for a
                market it doesn't know; ``status`` and ``body`` hold its answer. This read
                sends the MIC without reading the markets list, so it never raises
                ``UnknownMarketError``.
            RequestFailedError: A request failed.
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
                depends on its time zone, or isn't a ``datetime.date`` or ``str``.
            ValueError: ``market`` is empty after trimming or holds anything but letters and
                digits, or ``date`` is a string not written ``YYYY-MM-DD`` or naming no calendar
                day.
            IncompleteResponseError: The hours have no ``next_open_hours`` link.
            UnreadableFieldError: A field of an answer can't be read.
            UnexpectedResponseError: The hours' ``next_open_hours`` link doesn't parse or is
                off Robinhood's HTTPS hosts; it isn't requested.
            RequestRefusedError: Robinhood answered with an error status, such as 404 for a
                market it doesn't know; ``status`` and ``body`` hold its answer. This read
                sends the MIC without reading the markets list, so it never raises
                ``UnknownMarketError``.
            RequestFailedError: A request failed.
        """
        return self._run(next_open_hours_after_date(self._state, market, date))

    def get_top_movers_sp500(self, direction: MoverDirection) -> list[Mover]:
        """Read the S&P 500's biggest movers up or down, every page of them.

        Sends one request per page of ``midlands/movers/sp500/?direction=``.

        Args:
            direction: ``"up"`` or ``"down"``; trimmed and lower-cased before it is sent.

        Returns:
            Every mover, in Robinhood's order; ``[]`` when there are none.

        Raises:
            TypeError: ``direction`` isn't a ``str``.
            ValueError: ``direction`` isn't ``up`` or ``down``.
            UnreadableFieldError: A field of an answer can't be read.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts.
            RequestFailedError: A request failed.
        """
        return self._run(top_movers_sp500(self._state, direction))


class AsyncMethods(AsyncCore):
    """The market methods on ``AsyncClient``, as coroutines."""

    async def get_markets(self) -> list[Market]:
        """Read the markets Robinhood lists, every page of them.

        Sends one request per page of the list.

        Returns:
            Every market, in Robinhood's order; ``[]`` when it lists none.

        Raises:
            UnreadableFieldError: A field of an answer can't be read.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts.
            RequestFailedError: A request failed.
        """
        return await self._run(markets(self._state))

    async def get_market_today_hours(self, market: str) -> MarketHours:
        """Read a market's hours today.

        Reads the whole markets list, one request per page, then requests the ``todays_hours``
        link of the first market whose MIC matches ``market``.

        Args:
            market: The market's MIC, such as ``"XNYS"``; trimmed, and matched without
                regard to case.

        Returns:
            The market's hours today.

        Raises:
            TypeError: ``market`` isn't a ``str``.
            ValueError: ``market`` is empty after trimming, or holds anything but letters and
                digits.
            UnknownMarketError: No listed market has the MIC.
            IncompleteResponseError: The market has no ``todays_hours`` link.
            UnreadableFieldError: A listed item isn't an object or its ``mic`` can't be read,
                or the matching market or the hours answer holds a value a field can't read.
            UnexpectedResponseError: A page of the markets list isn't a page of results, or
                links off Robinhood's hosts; or the market's ``todays_hours`` link doesn't
                parse or is off Robinhood's HTTPS hosts, and isn't requested.
            RequestFailedError: A request failed.
        """
        return await self._run(today_hours(self._state, market))

    async def get_market_next_open_hours(self, market: str) -> MarketHours:
        """Read a market's hours on the next day it opens.

        Reads today's hours as ``get_market_today_hours`` does, then requests their
        ``next_open_hours`` link: the list's pages plus two requests.

        Args:
            market: The market's MIC, such as ``"XNYS"``; trimmed, and matched without
                regard to case.

        Returns:
            The market's hours on the next day it opens.

        Raises:
            TypeError: ``market`` isn't a ``str``.
            ValueError: ``market`` is empty after trimming, or holds anything but letters and
                digits.
            UnknownMarketError: No listed market has the MIC.
            IncompleteResponseError: The market has no ``todays_hours`` link, or the hours
                no ``next_open_hours`` link.
            UnreadableFieldError: A listed item isn't an object or its ``mic`` can't be read,
                or the matching market or an hours answer holds a value a field can't read.
            UnexpectedResponseError: A page of the markets list isn't a page of results, or
                links off Robinhood's hosts; or the market's ``todays_hours`` link or the
                hours' ``next_open_hours`` link doesn't parse or is off Robinhood's HTTPS
                hosts, and isn't requested.
            RequestFailedError: A request failed.
        """
        return await self._run(next_open_hours(self._state, market))

    async def get_market_hours(self, market: str, date: str | datetime.date) -> MarketHours:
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
                depends on its time zone, or isn't a ``datetime.date`` or ``str``.
            ValueError: ``market`` is empty after trimming or holds anything but letters and
                digits, or ``date`` is a string not written ``YYYY-MM-DD`` or naming no calendar
                day.
            UnreadableFieldError: A field of an answer can't be read.
            RequestRefusedError: Robinhood answered with an error status, such as 404 for a
                market it doesn't know; ``status`` and ``body`` hold its answer. This read
                sends the MIC without reading the markets list, so it never raises
                ``UnknownMarketError``.
            RequestFailedError: A request failed.
        """
        return await self._run(market_hours(self._state, market, date))

    async def get_market_next_open_hours_after_date(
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
                depends on its time zone, or isn't a ``datetime.date`` or ``str``.
            ValueError: ``market`` is empty after trimming or holds anything but letters and
                digits, or ``date`` is a string not written ``YYYY-MM-DD`` or naming no calendar
                day.
            IncompleteResponseError: The hours have no ``next_open_hours`` link.
            UnreadableFieldError: A field of an answer can't be read.
            UnexpectedResponseError: The hours' ``next_open_hours`` link doesn't parse or is
                off Robinhood's HTTPS hosts; it isn't requested.
            RequestRefusedError: Robinhood answered with an error status, such as 404 for a
                market it doesn't know; ``status`` and ``body`` hold its answer. This read
                sends the MIC without reading the markets list, so it never raises
                ``UnknownMarketError``.
            RequestFailedError: A request failed.
        """
        return await self._run(next_open_hours_after_date(self._state, market, date))

    async def get_top_movers_sp500(self, direction: MoverDirection) -> list[Mover]:
        """Read the S&P 500's biggest movers up or down, every page of them.

        Sends one request per page of ``midlands/movers/sp500/?direction=``.

        Args:
            direction: ``"up"`` or ``"down"``; trimmed and lower-cased before it is sent.

        Returns:
            Every mover, in Robinhood's order; ``[]`` when there are none.

        Raises:
            TypeError: ``direction`` isn't a ``str``.
            ValueError: ``direction`` isn't ``up`` or ``down``.
            UnreadableFieldError: A field of an answer can't be read.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts.
            RequestFailedError: A request failed.
        """
        return await self._run(top_movers_sp500(self._state, direction))
