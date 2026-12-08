"""Transfers: deposits, withdrawals and unlinking.

The methods are on both clients, each guarded and run over one routine of
``routines``. The records come from ``greenrobin_stocks._banking._bank_records``. The
rules every banking sub-package follows are in ``greenrobin_stocks._banking``.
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
        self,
        ach_relationship: str,
        amount: Decimal | str | int,
        *,
        account_number: str | None = None,
    ) -> BankTransfer | None:
        """Deposit money from a linked bank account into the brokerage account.

        This call moves real money. Its request is sent once, and never sent twice after a
        timeout, a lost connection or any answer but a 401; after a 401 it is sent once more
        with the renewed session.

        After a timeout, a dropped connection, a 5xx, an unreadable reply or a ``None``
        result, the transfer may have been made: read the bank transfers before calling
        again, or the money may move twice. The same holds for an ``AsyncClient`` call
        cancelled once its request was sent, under ``asyncio.timeout`` for example: the
        ``CancelledError`` carries no note.

        Args:
            ach_relationship: A linked bank account's ``url`` (``BankAccount.url``), exactly
                as Robinhood gives it.
            amount: The amount in dollars, greater than zero, with at most two decimal places
                as written. It is never rounded: ``"10.500"`` is refused.
            account_number: The brokerage account to move the money into
                (``Account.account_number``). ``None`` names no account, and Robinhood chooses.
                Given, the call first reads the account listing and refuses an IRA, an account
                whose type Robinhood didn't send and an unlisted number, then sends the number
                as ``account_id``. It isn't confirmed that Robinhood reads ``account_id`` on a
                deposit; if it doesn't, the money moves into the account Robinhood chooses,
                which the IRA check didn't cover.

        Returns:
            The ``BankTransfer`` Robinhood sends back, or ``None`` when it sends no record:
            the transfer may then have been made.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``ach_relationship`` or ``account_number`` isn't a ``str``, or
                ``amount`` isn't a ``Decimal``, ``str`` or ``int``, or is a ``bool``; nothing
                is sent.
            ValueError: ``ach_relationship`` isn't a linked bank account's ``url``,
                ``amount`` isn't a finite number greater than zero with at most two decimal
                places, or ``account_number`` isn't ASCII letters and digits; nothing is sent.
                Also when ``account_number`` names an IRA, an account whose type Robinhood
                didn't send or an unlisted number; only the listing was read.
            RequestFailedError: A request failed. Once the transfer's request was sent, every
                failure of it except a 4xx refusal carries a note saying the transfer may have
                been made, a 5xx, a read or write timeout and a dropped connection among them:
                read the bank transfers before calling again. A success reply that isn't a
                JSON object, holds a value a field can't read or has no ``id`` raises
                ``UnexpectedResponseError`` with the reply as ``body``; its message says the
                transfer may have been made.
            UnreadableFieldError: A listed entry isn't an object or its ``account_number``
                isn't a string, or an account holding ``account_number`` holds a value a
                field can't read; no money has moved.
        """
        return self._run(
            transfer(
                self._state, ach_relationship, amount, "deposit", account_number=account_number
            )
        )

    @requires_login
    def withdraw_funds_to_bank_account(
        self,
        ach_relationship: str,
        amount: Decimal | str | int,
        *,
        account_number: str | None = None,
    ) -> BankTransfer | None:
        """Withdraw money from the brokerage account to a linked bank account.

        This call moves real money. Its request is sent once, and never sent twice after a
        timeout, a lost connection or any answer but a 401; after a 401 it is sent once more
        with the renewed session.

        After a timeout, a dropped connection, a 5xx, an unreadable reply or a ``None``
        result, the transfer may have been made: read the bank transfers before calling
        again, or the money may move twice. The same holds for an ``AsyncClient`` call
        cancelled once its request was sent, under ``asyncio.timeout`` for example: the
        ``CancelledError`` carries no note.

        Args:
            ach_relationship: A linked bank account's ``url`` (``BankAccount.url``), exactly
                as Robinhood gives it.
            amount: The amount in dollars, greater than zero, with at most two decimal places
                as written. It is never rounded: ``"10.500"`` is refused.
            account_number: The brokerage account to move the money from
                (``Account.account_number``). ``None`` names no account, and Robinhood chooses.
                Given, the call first reads the account listing and refuses an IRA, an account
                whose type Robinhood didn't send and an unlisted number, then sends the number
                as ``account_id``. It isn't confirmed that Robinhood reads ``account_id`` on a
                withdrawal; if it doesn't, the money moves out of the account Robinhood chooses,
                which the IRA check didn't cover.

        Returns:
            The ``BankTransfer`` Robinhood sends back, or ``None`` when it sends no record:
            the transfer may then have been made.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``ach_relationship`` or ``account_number`` isn't a ``str``, or
                ``amount`` isn't a ``Decimal``, ``str`` or ``int``, or is a ``bool``; nothing
                is sent.
            ValueError: ``ach_relationship`` isn't a linked bank account's ``url``,
                ``amount`` isn't a finite number greater than zero with at most two decimal
                places, or ``account_number`` isn't ASCII letters and digits; nothing is sent.
                Also when ``account_number`` names an IRA, an account whose type Robinhood
                didn't send or an unlisted number; only the listing was read.
            RequestFailedError: A request failed. Once the transfer's request was sent, every
                failure of it except a 4xx refusal carries a note saying the transfer may have
                been made, a 5xx, a read or write timeout and a dropped connection among them:
                read the bank transfers before calling again. A success reply that isn't a
                JSON object, holds a value a field can't read or has no ``id`` raises
                ``UnexpectedResponseError`` with the reply as ``body``; its message says the
                transfer may have been made.
            UnreadableFieldError: A listed entry isn't an object or its ``account_number``
                isn't a string, or an account holding ``account_number`` holds a value a
                field can't read; no money has moved.
        """
        return self._run(
            transfer(
                self._state, ach_relationship, amount, "withdraw", account_number=account_number
            )
        )

    @requires_login
    def unlink_bank_account(self, bank_id: str) -> BankAccount | None:
        """Unlink one bank account from the login.

        After a timeout, a dropped connection, a 5xx, an unreadable reply or a ``None``
        result, the account may have been unlinked: read the linked bank accounts before
        calling again. The same holds for an ``AsyncClient`` call cancelled once its
        request was sent, under ``asyncio.timeout`` for example: the ``CancelledError``
        carries no note.

        No reply to a successful unlink has been recorded, so what Robinhood sends back is
        unconfirmed. If it sends ``{}`` or another body with no ``id``, the call raises
        ``UnexpectedResponseError`` even though the account was unlinked.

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
            RequestFailedError: A request failed. Once the request was sent, every failure of
                it except a 4xx refusal carries a note saying the account may have been
                unlinked, a 5xx, a read or write timeout and a dropped connection among them:
                read the linked bank accounts before calling again.
        """
        return self._run(unlink(self._state, bank_id))


class AsyncMethods(AsyncCore):
    """The transfer methods on ``AsyncClient``, as coroutines."""

    @requires_login
    async def deposit_funds_to_robinhood_account(
        self,
        ach_relationship: str,
        amount: Decimal | str | int,
        *,
        account_number: str | None = None,
    ) -> BankTransfer | None:
        """Deposit money from a linked bank account into the brokerage account.

        This call moves real money. Its request is sent once, and never sent twice after a
        timeout, a lost connection or any answer but a 401; after a 401 it is sent once more
        with the renewed session.

        After a timeout, a dropped connection, a 5xx, an unreadable reply or a ``None``
        result, the transfer may have been made: read the bank transfers before calling
        again, or the money may move twice. The same holds for an ``AsyncClient`` call
        cancelled once its request was sent, under ``asyncio.timeout`` for example: the
        ``CancelledError`` carries no note.

        Args:
            ach_relationship: A linked bank account's ``url`` (``BankAccount.url``), exactly
                as Robinhood gives it.
            amount: The amount in dollars, greater than zero, with at most two decimal places
                as written. It is never rounded: ``"10.500"`` is refused.
            account_number: The brokerage account to move the money into
                (``Account.account_number``). ``None`` names no account, and Robinhood chooses.
                Given, the call first reads the account listing and refuses an IRA, an account
                whose type Robinhood didn't send and an unlisted number, then sends the number
                as ``account_id``. It isn't confirmed that Robinhood reads ``account_id`` on a
                deposit; if it doesn't, the money moves into the account Robinhood chooses,
                which the IRA check didn't cover.

        Returns:
            The ``BankTransfer`` Robinhood sends back, or ``None`` when it sends no record:
            the transfer may then have been made.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``ach_relationship`` or ``account_number`` isn't a ``str``, or
                ``amount`` isn't a ``Decimal``, ``str`` or ``int``, or is a ``bool``; nothing
                is sent.
            ValueError: ``ach_relationship`` isn't a linked bank account's ``url``,
                ``amount`` isn't a finite number greater than zero with at most two decimal
                places, or ``account_number`` isn't ASCII letters and digits; nothing is sent.
                Also when ``account_number`` names an IRA, an account whose type Robinhood
                didn't send or an unlisted number; only the listing was read.
            RequestFailedError: A request failed. Once the transfer's request was sent, every
                failure of it except a 4xx refusal carries a note saying the transfer may have
                been made, a 5xx, a read or write timeout and a dropped connection among them:
                read the bank transfers before calling again. A success reply that isn't a
                JSON object, holds a value a field can't read or has no ``id`` raises
                ``UnexpectedResponseError`` with the reply as ``body``; its message says the
                transfer may have been made.
            UnreadableFieldError: A listed entry isn't an object or its ``account_number``
                isn't a string, or an account holding ``account_number`` holds a value a
                field can't read; no money has moved.
        """
        return await self._run(
            transfer(
                self._state, ach_relationship, amount, "deposit", account_number=account_number
            )
        )

    @requires_login
    async def withdraw_funds_to_bank_account(
        self,
        ach_relationship: str,
        amount: Decimal | str | int,
        *,
        account_number: str | None = None,
    ) -> BankTransfer | None:
        """Withdraw money from the brokerage account to a linked bank account.

        This call moves real money. Its request is sent once, and never sent twice after a
        timeout, a lost connection or any answer but a 401; after a 401 it is sent once more
        with the renewed session.

        After a timeout, a dropped connection, a 5xx, an unreadable reply or a ``None``
        result, the transfer may have been made: read the bank transfers before calling
        again, or the money may move twice. The same holds for an ``AsyncClient`` call
        cancelled once its request was sent, under ``asyncio.timeout`` for example: the
        ``CancelledError`` carries no note.

        Args:
            ach_relationship: A linked bank account's ``url`` (``BankAccount.url``), exactly
                as Robinhood gives it.
            amount: The amount in dollars, greater than zero, with at most two decimal places
                as written. It is never rounded: ``"10.500"`` is refused.
            account_number: The brokerage account to move the money from
                (``Account.account_number``). ``None`` names no account, and Robinhood chooses.
                Given, the call first reads the account listing and refuses an IRA, an account
                whose type Robinhood didn't send and an unlisted number, then sends the number
                as ``account_id``. It isn't confirmed that Robinhood reads ``account_id`` on a
                withdrawal; if it doesn't, the money moves out of the account Robinhood chooses,
                which the IRA check didn't cover.

        Returns:
            The ``BankTransfer`` Robinhood sends back, or ``None`` when it sends no record:
            the transfer may then have been made.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``ach_relationship`` or ``account_number`` isn't a ``str``, or
                ``amount`` isn't a ``Decimal``, ``str`` or ``int``, or is a ``bool``; nothing
                is sent.
            ValueError: ``ach_relationship`` isn't a linked bank account's ``url``,
                ``amount`` isn't a finite number greater than zero with at most two decimal
                places, or ``account_number`` isn't ASCII letters and digits; nothing is sent.
                Also when ``account_number`` names an IRA, an account whose type Robinhood
                didn't send or an unlisted number; only the listing was read.
            RequestFailedError: A request failed. Once the transfer's request was sent, every
                failure of it except a 4xx refusal carries a note saying the transfer may have
                been made, a 5xx, a read or write timeout and a dropped connection among them:
                read the bank transfers before calling again. A success reply that isn't a
                JSON object, holds a value a field can't read or has no ``id`` raises
                ``UnexpectedResponseError`` with the reply as ``body``; its message says the
                transfer may have been made.
            UnreadableFieldError: A listed entry isn't an object or its ``account_number``
                isn't a string, or an account holding ``account_number`` holds a value a
                field can't read; no money has moved.
        """
        return await self._run(
            transfer(
                self._state, ach_relationship, amount, "withdraw", account_number=account_number
            )
        )

    @requires_login
    async def unlink_bank_account(self, bank_id: str) -> BankAccount | None:
        """Unlink one bank account from the login.

        After a timeout, a dropped connection, a 5xx, an unreadable reply or a ``None``
        result, the account may have been unlinked: read the linked bank accounts before
        calling again. The same holds for an ``AsyncClient`` call cancelled once its
        request was sent, under ``asyncio.timeout`` for example: the ``CancelledError``
        carries no note.

        No reply to a successful unlink has been recorded, so what Robinhood sends back is
        unconfirmed. If it sends ``{}`` or another body with no ``id``, the call raises
        ``UnexpectedResponseError`` even though the account was unlinked.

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
            RequestFailedError: A request failed. Once the request was sent, every failure of
                it except a 4xx refusal carries a note saying the account may have been
                unlinked, a 5xx, a read or write timeout and a dropped connection among them:
                read the linked bank accounts before calling again.
        """
        return await self._run(unlink(self._state, bank_id))
