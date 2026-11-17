"""Transfers (CAP-008 Scope 1, later Scope 4): deposits, withdrawals and unlinking.

The three methods are on both clients, each guarded and run over one routine of
``routines``. The records come from ``greenrobin_stocks._banking._bank_records``; this
sub-package never imports the slot, which imports it. The two mixins hold the same methods
with the same docstrings, and nothing else.
"""

from decimal import Decimal

from greenrobin_stocks._banking._bank_records import BankAccount, BankTransfer
from greenrobin_stocks._banking._transfers.routines import transfer, unlink
from greenrobin_stocks._core import AsyncCore, SyncCore, requires_login

# The models are ``_bank_records``' exports.
__all__: list[str] = []

CLIENT_DOC = ""


class SyncMethods(SyncCore):
    """The transfer methods on ``Client``."""

    @requires_login
    def deposit_funds_to_robinhood_account(
        self, ach_relationship: str, amount: Decimal | str | int
    ) -> BankTransfer | None:
        """Deposit money from a linked bank account into the brokerage account.

        This call moves real money. Its request is sent once and never sent twice,
        whatever happens to it.

        After a timeout, a dropped connection, a 5xx, an unreadable reply or a ``None``
        result, the transfer may have been made: read the bank transfers before calling
        again, or the money may move twice.

        Args:
            ach_relationship: A linked bank account's ``url``
                (``BankAccount.url``), exactly as Robinhood gives it.
            amount: The amount in dollars, a ``Decimal``, ``str`` or ``int``, greater than
                zero and with at most two decimal places as written. It is sent as
                written and never rounded; ``"10.500"`` is refused.

        Returns:
            The ``BankTransfer`` Robinhood sends back, or ``None`` when it sends no record:
            the transfer may then have been made.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``ach_relationship`` isn't a ``str``, or ``amount`` is a ``float``,
                a ``bool`` or another type the amount can't be; nothing is sent.
            ValueError: ``ach_relationship`` isn't a linked bank account's ``url``, or
                ``amount`` isn't a finite number greater than zero with at most two
                decimal places; nothing is sent.
            RequestTimeoutError: Robinhood didn't answer in time; its message says the
                transfer may have been made.
            RequestFailedError: The request failed otherwise: its kind, such as
                ``RequestRefusedError`` for an error status, ``ConnectionFailedError`` or
                ``UnexpectedResponseError`` for a body that can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(transfer(self._state, ach_relationship, amount, "deposit"))

    @requires_login
    def withdraw_funds_to_bank_account(
        self, ach_relationship: str, amount: Decimal | str | int
    ) -> BankTransfer | None:
        """Withdraw money from the brokerage account to a linked bank account.

        This call moves real money. Its request is sent once and never sent twice,
        whatever happens to it.

        After a timeout, a dropped connection, a 5xx, an unreadable reply or a ``None``
        result, the transfer may have been made: read the bank transfers before calling
        again, or the money may move twice.

        Args:
            ach_relationship: A linked bank account's ``url``
                (``BankAccount.url``), exactly as Robinhood gives it.
            amount: The amount in dollars, a ``Decimal``, ``str`` or ``int``, greater than
                zero and with at most two decimal places as written. It is sent as
                written and never rounded; ``"10.500"`` is refused.

        Returns:
            The ``BankTransfer`` Robinhood sends back, or ``None`` when it sends no record:
            the transfer may then have been made.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``ach_relationship`` isn't a ``str``, or ``amount`` is a ``float``,
                a ``bool`` or another type the amount can't be; nothing is sent.
            ValueError: ``ach_relationship`` isn't a linked bank account's ``url``, or
                ``amount`` isn't a finite number greater than zero with at most two
                decimal places; nothing is sent.
            RequestTimeoutError: Robinhood didn't answer in time; its message says the
                transfer may have been made.
            RequestFailedError: The request failed otherwise: its kind, such as
                ``RequestRefusedError`` for an error status, ``ConnectionFailedError`` or
                ``UnexpectedResponseError`` for a body that can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(transfer(self._state, ach_relationship, amount, "withdraw"))

    @requires_login
    def unlink_bank_account(self, bank_id: str) -> BankAccount | None:
        """Unlink one bank account from the login, with one POST.

        Args:
            bank_id: The linked bank account's ``id`` (``BankAccount.id``): ASCII
                letters, digits and hyphens.

        Returns:
            The ``BankAccount``, the record Robinhood sends back, or ``None`` when
            Robinhood sends none.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``bank_id`` isn't a ``str``; nothing is sent.
            ValueError: ``bank_id`` holds anything but ASCII letters, digits and hyphens;
                nothing is sent.
            RequestFailedError: The request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(unlink(self._state, bank_id))


class AsyncMethods(AsyncCore):
    """The transfer methods on ``AsyncClient``, as coroutines."""

    @requires_login
    async def deposit_funds_to_robinhood_account(
        self, ach_relationship: str, amount: Decimal | str | int
    ) -> BankTransfer | None:
        """Deposit money from a linked bank account into the brokerage account.

        This call moves real money. Its request is sent once and never sent twice,
        whatever happens to it.

        After a timeout, a dropped connection, a 5xx, an unreadable reply or a ``None``
        result, the transfer may have been made: read the bank transfers before calling
        again, or the money may move twice.

        Args:
            ach_relationship: A linked bank account's ``url``
                (``BankAccount.url``), exactly as Robinhood gives it.
            amount: The amount in dollars, a ``Decimal``, ``str`` or ``int``, greater than
                zero and with at most two decimal places as written. It is sent as
                written and never rounded; ``"10.500"`` is refused.

        Returns:
            The ``BankTransfer`` Robinhood sends back, or ``None`` when it sends no record:
            the transfer may then have been made.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``ach_relationship`` isn't a ``str``, or ``amount`` is a ``float``,
                a ``bool`` or another type the amount can't be; nothing is sent.
            ValueError: ``ach_relationship`` isn't a linked bank account's ``url``, or
                ``amount`` isn't a finite number greater than zero with at most two
                decimal places; nothing is sent.
            RequestTimeoutError: Robinhood didn't answer in time; its message says the
                transfer may have been made.
            RequestFailedError: The request failed otherwise: its kind, such as
                ``RequestRefusedError`` for an error status, ``ConnectionFailedError`` or
                ``UnexpectedResponseError`` for a body that can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(transfer(self._state, ach_relationship, amount, "deposit"))

    @requires_login
    async def withdraw_funds_to_bank_account(
        self, ach_relationship: str, amount: Decimal | str | int
    ) -> BankTransfer | None:
        """Withdraw money from the brokerage account to a linked bank account.

        This call moves real money. Its request is sent once and never sent twice,
        whatever happens to it.

        After a timeout, a dropped connection, a 5xx, an unreadable reply or a ``None``
        result, the transfer may have been made: read the bank transfers before calling
        again, or the money may move twice.

        Args:
            ach_relationship: A linked bank account's ``url``
                (``BankAccount.url``), exactly as Robinhood gives it.
            amount: The amount in dollars, a ``Decimal``, ``str`` or ``int``, greater than
                zero and with at most two decimal places as written. It is sent as
                written and never rounded; ``"10.500"`` is refused.

        Returns:
            The ``BankTransfer`` Robinhood sends back, or ``None`` when it sends no record:
            the transfer may then have been made.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``ach_relationship`` isn't a ``str``, or ``amount`` is a ``float``,
                a ``bool`` or another type the amount can't be; nothing is sent.
            ValueError: ``ach_relationship`` isn't a linked bank account's ``url``, or
                ``amount`` isn't a finite number greater than zero with at most two
                decimal places; nothing is sent.
            RequestTimeoutError: Robinhood didn't answer in time; its message says the
                transfer may have been made.
            RequestFailedError: The request failed otherwise: its kind, such as
                ``RequestRefusedError`` for an error status, ``ConnectionFailedError`` or
                ``UnexpectedResponseError`` for a body that can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(transfer(self._state, ach_relationship, amount, "withdraw"))

    @requires_login
    async def unlink_bank_account(self, bank_id: str) -> BankAccount | None:
        """Unlink one bank account from the login, with one POST.

        Args:
            bank_id: The linked bank account's ``id`` (``BankAccount.id``): ASCII
                letters, digits and hyphens.

        Returns:
            The ``BankAccount``, the record Robinhood sends back, or ``None`` when
            Robinhood sends none.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``bank_id`` isn't a ``str``; nothing is sent.
            ValueError: ``bank_id`` holds anything but ASCII letters, digits and hyphens;
                nothing is sent.
            RequestFailedError: The request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(unlink(self._state, bank_id))
