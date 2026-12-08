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
            ach_relationship: A linked bank account's ``url``
                (``BankAccount.url``), exactly as Robinhood gives it.
            amount: The amount in dollars, a ``Decimal``, ``str`` or ``int``, greater than
                zero and with at most two decimal places as written. It is sent as the
                same number in fixed-point notation, its trailing zeros kept and never
                rounded: ``"1e2"`` is sent as ``100`` and ``"10.50"`` as ``10.50``;
                ``"10.500"`` is refused.
            account_number: The brokerage account to move the money into, its
                ``Account.account_number``. Omitted or ``None``, the request names no
                account, and Robinhood chooses the account. Given, the call reads the
                account listing first, and refuses an IRA, an account whose type Robinhood
                didn't send and a number the listing doesn't hold before the transfer is
                sent; the number then goes into the request as ``account_id``, the field
                Robinhood's transfer records name the account by. It isn't confirmed
                that Robinhood reads that field on a deposit. If it ignores it, the money
                moves into the account Robinhood chooses, as with no ``account_number``,
                and the IRA check guarded the account named here, not that one.

        Returns:
            The ``BankTransfer`` Robinhood sends back, or ``None`` when it sends no record:
            the transfer may then have been made.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``ach_relationship`` or ``account_number`` isn't a ``str``, or
                ``amount`` is a ``float``, a ``bool`` or another type the amount can't be;
                nothing is sent.
            ValueError: ``ach_relationship`` isn't a linked bank account's ``url``,
                ``amount`` isn't a finite number greater than zero with at most two
                decimal places, or ``account_number`` is empty or holds anything but
                ASCII letters and digits; nothing is sent. Or ``account_number`` names an
                IRA, an account whose type Robinhood didn't send or a number the listing
                doesn't hold; only the listing was read.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how. Once the transfer's request was sent, every failure
                of it except a 4xx refusal carries a note saying the transfer may have been
                made, a 5xx, a read or write timeout and a dropped connection among them:
                read the bank transfers before calling again. A success reply that isn't a
                JSON object, holds a value a field can't read or has no ``id`` raises
                ``UnexpectedResponseError`` with the reply as ``body``; its message says
                the transfer may have been made. A failure of the account listing's read,
                a timeout included, raises with no note before any money moves.
            UnreadableFieldError: The account listing holds a value a field can't read.
                Only the account ``account_number`` names is read, so another account with
                such a value doesn't stop the transfer; an entry that isn't an object or
                whose ``account_number`` isn't a string raises. Either way, before any
                money moves.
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
            ach_relationship: A linked bank account's ``url``
                (``BankAccount.url``), exactly as Robinhood gives it.
            amount: The amount in dollars, a ``Decimal``, ``str`` or ``int``, greater than
                zero and with at most two decimal places as written. It is sent as the
                same number in fixed-point notation, its trailing zeros kept and never
                rounded: ``"1e2"`` is sent as ``100`` and ``"10.50"`` as ``10.50``;
                ``"10.500"`` is refused.
            account_number: The brokerage account to move the money from, its
                ``Account.account_number``. Omitted or ``None``, the request names no
                account, and Robinhood chooses the account. Given, the call reads the
                account listing first, and refuses an IRA, an account whose type Robinhood
                didn't send and a number the listing doesn't hold before the transfer is
                sent; the number then goes into the request as ``account_id``, the field
                Robinhood's transfer records name the account by. It isn't confirmed
                that Robinhood reads that field on a withdrawal. If it ignores it, the money
                moves out of the account Robinhood chooses, as with no ``account_number``,
                and the IRA check guarded the account named here, not that one.

        Returns:
            The ``BankTransfer`` Robinhood sends back, or ``None`` when it sends no record:
            the transfer may then have been made.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``ach_relationship`` or ``account_number`` isn't a ``str``, or
                ``amount`` is a ``float``, a ``bool`` or another type the amount can't be;
                nothing is sent.
            ValueError: ``ach_relationship`` isn't a linked bank account's ``url``,
                ``amount`` isn't a finite number greater than zero with at most two
                decimal places, or ``account_number`` is empty or holds anything but
                ASCII letters and digits; nothing is sent. Or ``account_number`` names an
                IRA, an account whose type Robinhood didn't send or a number the listing
                doesn't hold; only the listing was read.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how. Once the transfer's request was sent, every failure
                of it except a 4xx refusal carries a note saying the transfer may have been
                made, a 5xx, a read or write timeout and a dropped connection among them:
                read the bank transfers before calling again. A success reply that isn't a
                JSON object, holds a value a field can't read or has no ``id`` raises
                ``UnexpectedResponseError`` with the reply as ``body``; its message says
                the transfer may have been made. A failure of the account listing's read,
                a timeout included, raises with no note before any money moves.
            UnreadableFieldError: The account listing holds a value a field can't read.
                Only the account ``account_number`` names is read, so another account with
                such a value doesn't stop the transfer; an entry that isn't an object or
                whose ``account_number`` isn't a string raises. Either way, before any
                money moves.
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
            RequestFailedError: The request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how. Once the request was sent, every failure of it
                except a 4xx refusal carries a note saying the account may have been
                unlinked, a 5xx, a read or write timeout and a dropped connection among
                them: read the linked bank accounts before calling again. A success reply
                that isn't a JSON object, holds a value a field can't read or has no
                ``id`` raises ``UnexpectedResponseError`` with the reply as ``body``; its
                message says the account may have been unlinked.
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
            ach_relationship: A linked bank account's ``url``
                (``BankAccount.url``), exactly as Robinhood gives it.
            amount: The amount in dollars, a ``Decimal``, ``str`` or ``int``, greater than
                zero and with at most two decimal places as written. It is sent as the
                same number in fixed-point notation, its trailing zeros kept and never
                rounded: ``"1e2"`` is sent as ``100`` and ``"10.50"`` as ``10.50``;
                ``"10.500"`` is refused.
            account_number: The brokerage account to move the money into, its
                ``Account.account_number``. Omitted or ``None``, the request names no
                account, and Robinhood chooses the account. Given, the call reads the
                account listing first, and refuses an IRA, an account whose type Robinhood
                didn't send and a number the listing doesn't hold before the transfer is
                sent; the number then goes into the request as ``account_id``, the field
                Robinhood's transfer records name the account by. It isn't confirmed
                that Robinhood reads that field on a deposit. If it ignores it, the money
                moves into the account Robinhood chooses, as with no ``account_number``,
                and the IRA check guarded the account named here, not that one.

        Returns:
            The ``BankTransfer`` Robinhood sends back, or ``None`` when it sends no record:
            the transfer may then have been made.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``ach_relationship`` or ``account_number`` isn't a ``str``, or
                ``amount`` is a ``float``, a ``bool`` or another type the amount can't be;
                nothing is sent.
            ValueError: ``ach_relationship`` isn't a linked bank account's ``url``,
                ``amount`` isn't a finite number greater than zero with at most two
                decimal places, or ``account_number`` is empty or holds anything but
                ASCII letters and digits; nothing is sent. Or ``account_number`` names an
                IRA, an account whose type Robinhood didn't send or a number the listing
                doesn't hold; only the listing was read.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how. Once the transfer's request was sent, every failure
                of it except a 4xx refusal carries a note saying the transfer may have been
                made, a 5xx, a read or write timeout and a dropped connection among them:
                read the bank transfers before calling again. A success reply that isn't a
                JSON object, holds a value a field can't read or has no ``id`` raises
                ``UnexpectedResponseError`` with the reply as ``body``; its message says
                the transfer may have been made. A failure of the account listing's read,
                a timeout included, raises with no note before any money moves.
            UnreadableFieldError: The account listing holds a value a field can't read.
                Only the account ``account_number`` names is read, so another account with
                such a value doesn't stop the transfer; an entry that isn't an object or
                whose ``account_number`` isn't a string raises. Either way, before any
                money moves.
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
            ach_relationship: A linked bank account's ``url``
                (``BankAccount.url``), exactly as Robinhood gives it.
            amount: The amount in dollars, a ``Decimal``, ``str`` or ``int``, greater than
                zero and with at most two decimal places as written. It is sent as the
                same number in fixed-point notation, its trailing zeros kept and never
                rounded: ``"1e2"`` is sent as ``100`` and ``"10.50"`` as ``10.50``;
                ``"10.500"`` is refused.
            account_number: The brokerage account to move the money from, its
                ``Account.account_number``. Omitted or ``None``, the request names no
                account, and Robinhood chooses the account. Given, the call reads the
                account listing first, and refuses an IRA, an account whose type Robinhood
                didn't send and a number the listing doesn't hold before the transfer is
                sent; the number then goes into the request as ``account_id``, the field
                Robinhood's transfer records name the account by. It isn't confirmed
                that Robinhood reads that field on a withdrawal. If it ignores it, the money
                moves out of the account Robinhood chooses, as with no ``account_number``,
                and the IRA check guarded the account named here, not that one.

        Returns:
            The ``BankTransfer`` Robinhood sends back, or ``None`` when it sends no record:
            the transfer may then have been made.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``ach_relationship`` or ``account_number`` isn't a ``str``, or
                ``amount`` is a ``float``, a ``bool`` or another type the amount can't be;
                nothing is sent.
            ValueError: ``ach_relationship`` isn't a linked bank account's ``url``,
                ``amount`` isn't a finite number greater than zero with at most two
                decimal places, or ``account_number`` is empty or holds anything but
                ASCII letters and digits; nothing is sent. Or ``account_number`` names an
                IRA, an account whose type Robinhood didn't send or a number the listing
                doesn't hold; only the listing was read.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how. Once the transfer's request was sent, every failure
                of it except a 4xx refusal carries a note saying the transfer may have been
                made, a 5xx, a read or write timeout and a dropped connection among them:
                read the bank transfers before calling again. A success reply that isn't a
                JSON object, holds a value a field can't read or has no ``id`` raises
                ``UnexpectedResponseError`` with the reply as ``body``; its message says
                the transfer may have been made. A failure of the account listing's read,
                a timeout included, raises with no note before any money moves.
            UnreadableFieldError: The account listing holds a value a field can't read.
                Only the account ``account_number`` names is read, so another account with
                such a value doesn't stop the transfer; an entry that isn't an object or
                whose ``account_number`` isn't a string raises. Either way, before any
                money moves.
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
            RequestFailedError: The request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how. Once the request was sent, every failure of it
                except a 4xx refusal carries a note saying the account may have been
                unlinked, a 5xx, a read or write timeout and a dropped connection among
                them: read the linked bank accounts before calling again. A success reply
                that isn't a JSON object, holds a value a field can't read or has no
                ``id`` raises ``UnexpectedResponseError`` with the reply as ``body``; its
                message says the account may have been unlinked.
        """
        return await self._run(unlink(self._state, bank_id))
