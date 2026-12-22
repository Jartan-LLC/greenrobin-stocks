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
        ref_id: str | None = None,
    ) -> BankTransfer:
        """Deposit money from a linked bank account into the brokerage account.

        This call moves real money. Its request is sent once, and never sent twice after a
        timeout, a lost connection or any answer but a 401; after a 401 it is sent once more
        with the renewed session, carrying the same ``ref_id``, the caller's included.

        After a timeout, a dropped connection, a 5xx, an unreadable reply or an empty one,
        the transfer may have been made: read the bank transfers before calling again, or the
        money may move twice. The error holds the ``ref_id`` sent as its ``ref_id`` and names it
        in its note or message: look the transfer up by that ``ref_id``
        (``BankTransfer.ref_id``) before sending it again. Don't rely on Robinhood refusing a
        resent or reused ``ref_id``: whether it deduplicates on one isn't known. The same holds
        for an ``AsyncClient`` call cancelled once its request was sent, under
        ``asyncio.timeout`` for example: the ``CancelledError`` carries no note and no
        ``ref_id``, so pass your own ``ref_id`` to know which one was sent.

        Args:
            ach_relationship: A linked bank account's ``url`` (``BankAccount.url``), exactly
                as Robinhood gives it.
            amount: The amount in dollars, greater than zero, with at most two decimal places
                as written. It is never rounded: ``"10.500"`` is refused.
            account_number: The brokerage account to move the money into
                (``Account.account_number``). Only the default account can be named: Robinhood
                recorded every live bank transfer checked up to 2026-12-08 against the login's
                default account, whichever account it named (see the limitations page). ``None``
                names the default account. The call first reads the account listing and refuses an
                unlisted number, an IRA, an account whose type Robinhood didn't send and any account
                but the default, then sends the default's number, in the listing's spelling, as
                ``account_id``. It isn't verified whether Robinhood uses the default account or the
                account the bank link belongs to: with a link that belongs to another account, an
                IRA included, the money may move into that account, which these checks don't cover.
            ref_id: The transfer's reference id, a UUID in lower case with hyphens as
                ``str(uuid.uuid4())`` writes it, sent as given; ``None`` sends a fresh one. The
                error after which the transfer may have been made holds the one sent as its
                ``ref_id`` and in its note or message.

        Returns:
            The ``BankTransfer`` Robinhood sends back.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``ach_relationship`` or ``account_number`` isn't a ``str``, ``amount``
                isn't a ``Decimal``, ``str`` or ``int``, or is a ``bool``, or ``ref_id`` is
                neither a ``str`` nor ``None``; nothing is sent.
            ValueError: ``ach_relationship`` isn't a linked bank account's ``url``,
                ``amount`` isn't a finite number greater than zero with at most two decimal
                places, ``account_number`` isn't ASCII letters and digits, or ``ref_id`` isn't
                a UUID in lower case with hyphens; nothing is sent.
                After the listing is read, and before anything is sent, it also raises when
                ``account_number`` names an IRA or an account whose type Robinhood didn't
                send, isn't one of the listed accounts, matches two of them only when letter
                case is ignored, or names an account other than the default; or, without
                ``account_number``, when the default account is an IRA or Robinhood didn't
                send its type; only the listing was read.
            DefaultAccountError: Robinhood lists no account, or lists several and marks none
                or several as the default: no transfer can be made until the listing has a
                single default account; only the listing was read. Given ``account_number``,
                the number is checked against the listing first: one the listing doesn't hold,
                one matching two listed numbers only when letter case is ignored, or one
                naming an IRA or an account whose type Robinhood didn't send raises
                ``ValueError`` instead, as every number does when no account is listed.
            RequestFailedError: A request failed. Once the transfer's request was sent, every
                failure of it except a 4xx refusal other than a 408 or 409 carries a note saying the
                transfer may have been made, a 5xx, a read or write timeout and a dropped connection
                among them: "The transfer may have been made: read the bank transfers before trying
                again; its ref_id is <ref_id>." An error carrying that note holds the id sent as
                its ``ref_id``; a refusal or a failed listing read carries neither. A success
                reply the call can't use raises
                ``UnexpectedResponseError`` instead, as its entry says.
            UnexpectedResponseError: A page of the account listing isn't a page of results,
                or links off Robinhood's hosts; no money has moved. After the request is
                sent, a success reply that can't be read, has no id, or names an account other
                than the one asked for (its ``account_id``, or the account segment of its
                ``account`` URL as sent, ASCII letter case ignored; a null or absent value names
                none, and any other value that isn't ASCII counts as another) raises it too, and
                the transfer may have been made: see
                ``RequestFailedError``. Its message then ends naming the ``ref_id`` sent, which
                its ``ref_id`` holds. A success reply with no body, a 204 included, can't be
                read, nor can one that isn't a JSON object or holds a value a field can't read;
                the error's ``body`` is the reply.
            UnreadableFieldError: A listed entry isn't a JSON object, or, with several
                accounts listed, has an ``is_default`` that can't be read, or, given
                ``account_number``, has an ``account_number`` that isn't a string; or, without
                ``account_number``, the default account has no number or one that isn't ASCII
                letters and digits; or the account's entry holds a value its model can't read;
                no money has moved.
        """
        return self._run(
            transfer(
                self._state,
                ach_relationship,
                amount,
                "deposit",
                account_number=account_number,
                ref_id=ref_id,
            )
        )

    @requires_login
    def withdraw_funds_to_bank_account(
        self,
        ach_relationship: str,
        amount: Decimal | str | int,
        *,
        account_number: str | None = None,
        ref_id: str | None = None,
    ) -> BankTransfer:
        """Withdraw money from the brokerage account to a linked bank account.

        This call moves real money. Its request is sent once, and never sent twice after a
        timeout, a lost connection or any answer but a 401; after a 401 it is sent once more
        with the renewed session, carrying the same ``ref_id``, the caller's included.

        After a timeout, a dropped connection, a 5xx, an unreadable reply or an empty one,
        the transfer may have been made: read the bank transfers before calling again, or the
        money may move twice. The error holds the ``ref_id`` sent as its ``ref_id`` and names it
        in its note or message: look the transfer up by that ``ref_id``
        (``BankTransfer.ref_id``) before sending it again. Don't rely on Robinhood refusing a
        resent or reused ``ref_id``: whether it deduplicates on one isn't known. The same holds
        for an ``AsyncClient`` call cancelled once its request was sent, under
        ``asyncio.timeout`` for example: the ``CancelledError`` carries no note and no
        ``ref_id``, so pass your own ``ref_id`` to know which one was sent.

        Args:
            ach_relationship: A linked bank account's ``url`` (``BankAccount.url``), exactly
                as Robinhood gives it.
            amount: The amount in dollars, greater than zero, with at most two decimal places
                as written. It is never rounded: ``"10.500"`` is refused.
            account_number: The brokerage account to move the money from
                (``Account.account_number``). Only the default account can be named: Robinhood
                recorded every live bank transfer checked up to 2026-12-08 against the login's
                default account, whichever account it named (see the limitations page). ``None``
                names the default account. The call first reads the account listing and refuses an
                unlisted number, an IRA, an account whose type Robinhood didn't send and any account
                but the default, then sends the default's number, in the listing's spelling, as
                ``account_id``. It isn't verified whether Robinhood uses the default account or the
                account the bank link belongs to: with a link that belongs to another account, an
                IRA included, the money may move out of that account, which these checks don't
                cover.
            ref_id: The transfer's reference id, a UUID in lower case with hyphens as
                ``str(uuid.uuid4())`` writes it, sent as given; ``None`` sends a fresh one. The
                error after which the transfer may have been made holds the one sent as its
                ``ref_id`` and in its note or message.

        Returns:
            The ``BankTransfer`` Robinhood sends back.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``ach_relationship`` or ``account_number`` isn't a ``str``, ``amount``
                isn't a ``Decimal``, ``str`` or ``int``, or is a ``bool``, or ``ref_id`` is
                neither a ``str`` nor ``None``; nothing is sent.
            ValueError: ``ach_relationship`` isn't a linked bank account's ``url``,
                ``amount`` isn't a finite number greater than zero with at most two decimal
                places, ``account_number`` isn't ASCII letters and digits, or ``ref_id`` isn't
                a UUID in lower case with hyphens; nothing is sent.
                After the listing is read, and before anything is sent, it also raises when
                ``account_number`` names an IRA or an account whose type Robinhood didn't
                send, isn't one of the listed accounts, matches two of them only when letter
                case is ignored, or names an account other than the default; or, without
                ``account_number``, when the default account is an IRA or Robinhood didn't
                send its type; only the listing was read.
            DefaultAccountError: Robinhood lists no account, or lists several and marks none
                or several as the default: no transfer can be made until the listing has a
                single default account; only the listing was read. Given ``account_number``,
                the number is checked against the listing first: one the listing doesn't hold,
                one matching two listed numbers only when letter case is ignored, or one
                naming an IRA or an account whose type Robinhood didn't send raises
                ``ValueError`` instead, as every number does when no account is listed.
            RequestFailedError: A request failed. Once the transfer's request was sent, every
                failure of it except a 4xx refusal other than a 408 or 409 carries a note saying the
                transfer may have been made, a 5xx, a read or write timeout and a dropped connection
                among them: "The transfer may have been made: read the bank transfers before trying
                again; its ref_id is <ref_id>." An error carrying that note holds the id sent as
                its ``ref_id``; a refusal or a failed listing read carries neither. A success
                reply the call can't use raises
                ``UnexpectedResponseError`` instead, as its entry says.
            UnexpectedResponseError: A page of the account listing isn't a page of results,
                or links off Robinhood's hosts; no money has moved. After the request is
                sent, a success reply that can't be read, has no id, or names an account other
                than the one asked for (its ``account_id``, or the account segment of its
                ``account`` URL as sent, ASCII letter case ignored; a null or absent value names
                none, and any other value that isn't ASCII counts as another) raises it too, and
                the transfer may have been made: see
                ``RequestFailedError``. Its message then ends naming the ``ref_id`` sent, which
                its ``ref_id`` holds. A success reply with no body, a 204 included, can't be
                read, nor can one that isn't a JSON object or holds a value a field can't read;
                the error's ``body`` is the reply.
            UnreadableFieldError: A listed entry isn't a JSON object, or, with several
                accounts listed, has an ``is_default`` that can't be read, or, given
                ``account_number``, has an ``account_number`` that isn't a string; or, without
                ``account_number``, the default account has no number or one that isn't ASCII
                letters and digits; or the account's entry holds a value its model can't read;
                no money has moved.
        """
        return self._run(
            transfer(
                self._state,
                ach_relationship,
                amount,
                "withdraw",
                account_number=account_number,
                ref_id=ref_id,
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
            RequestFailedError: A request failed. Once the request was sent, every failure of it
                except a 4xx refusal other than a 408 or 409 carries a note saying the account may
                have been unlinked, a 5xx, a read or write timeout and a dropped connection among
                them: read the linked bank accounts before calling again.
            UnexpectedResponseError: The success reply isn't a JSON object, holds a value a
                field can't read, or has no id; its message says the account may have been
                unlinked.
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
        ref_id: str | None = None,
    ) -> BankTransfer:
        """Deposit money from a linked bank account into the brokerage account.

        This call moves real money. Its request is sent once, and never sent twice after a
        timeout, a lost connection or any answer but a 401; after a 401 it is sent once more
        with the renewed session, carrying the same ``ref_id``, the caller's included.

        After a timeout, a dropped connection, a 5xx, an unreadable reply or an empty one,
        the transfer may have been made: read the bank transfers before calling again, or the
        money may move twice. The error holds the ``ref_id`` sent as its ``ref_id`` and names it
        in its note or message: look the transfer up by that ``ref_id``
        (``BankTransfer.ref_id``) before sending it again. Don't rely on Robinhood refusing a
        resent or reused ``ref_id``: whether it deduplicates on one isn't known. The same holds
        for an ``AsyncClient`` call cancelled once its request was sent, under
        ``asyncio.timeout`` for example: the ``CancelledError`` carries no note and no
        ``ref_id``, so pass your own ``ref_id`` to know which one was sent.

        Args:
            ach_relationship: A linked bank account's ``url`` (``BankAccount.url``), exactly
                as Robinhood gives it.
            amount: The amount in dollars, greater than zero, with at most two decimal places
                as written. It is never rounded: ``"10.500"`` is refused.
            account_number: The brokerage account to move the money into
                (``Account.account_number``). Only the default account can be named: Robinhood
                recorded every live bank transfer checked up to 2026-12-08 against the login's
                default account, whichever account it named (see the limitations page). ``None``
                names the default account. The call first reads the account listing and refuses an
                unlisted number, an IRA, an account whose type Robinhood didn't send and any account
                but the default, then sends the default's number, in the listing's spelling, as
                ``account_id``. It isn't verified whether Robinhood uses the default account or the
                account the bank link belongs to: with a link that belongs to another account, an
                IRA included, the money may move into that account, which these checks don't cover.
            ref_id: The transfer's reference id, a UUID in lower case with hyphens as
                ``str(uuid.uuid4())`` writes it, sent as given; ``None`` sends a fresh one. The
                error after which the transfer may have been made holds the one sent as its
                ``ref_id`` and in its note or message.

        Returns:
            The ``BankTransfer`` Robinhood sends back.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``ach_relationship`` or ``account_number`` isn't a ``str``, ``amount``
                isn't a ``Decimal``, ``str`` or ``int``, or is a ``bool``, or ``ref_id`` is
                neither a ``str`` nor ``None``; nothing is sent.
            ValueError: ``ach_relationship`` isn't a linked bank account's ``url``,
                ``amount`` isn't a finite number greater than zero with at most two decimal
                places, ``account_number`` isn't ASCII letters and digits, or ``ref_id`` isn't
                a UUID in lower case with hyphens; nothing is sent.
                After the listing is read, and before anything is sent, it also raises when
                ``account_number`` names an IRA or an account whose type Robinhood didn't
                send, isn't one of the listed accounts, matches two of them only when letter
                case is ignored, or names an account other than the default; or, without
                ``account_number``, when the default account is an IRA or Robinhood didn't
                send its type; only the listing was read.
            DefaultAccountError: Robinhood lists no account, or lists several and marks none
                or several as the default: no transfer can be made until the listing has a
                single default account; only the listing was read. Given ``account_number``,
                the number is checked against the listing first: one the listing doesn't hold,
                one matching two listed numbers only when letter case is ignored, or one
                naming an IRA or an account whose type Robinhood didn't send raises
                ``ValueError`` instead, as every number does when no account is listed.
            RequestFailedError: A request failed. Once the transfer's request was sent, every
                failure of it except a 4xx refusal other than a 408 or 409 carries a note saying the
                transfer may have been made, a 5xx, a read or write timeout and a dropped connection
                among them: "The transfer may have been made: read the bank transfers before trying
                again; its ref_id is <ref_id>." An error carrying that note holds the id sent as
                its ``ref_id``; a refusal or a failed listing read carries neither. A success
                reply the call can't use raises
                ``UnexpectedResponseError`` instead, as its entry says.
            UnexpectedResponseError: A page of the account listing isn't a page of results,
                or links off Robinhood's hosts; no money has moved. After the request is
                sent, a success reply that can't be read, has no id, or names an account other
                than the one asked for (its ``account_id``, or the account segment of its
                ``account`` URL as sent, ASCII letter case ignored; a null or absent value names
                none, and any other value that isn't ASCII counts as another) raises it too, and
                the transfer may have been made: see
                ``RequestFailedError``. Its message then ends naming the ``ref_id`` sent, which
                its ``ref_id`` holds. A success reply with no body, a 204 included, can't be
                read, nor can one that isn't a JSON object or holds a value a field can't read;
                the error's ``body`` is the reply.
            UnreadableFieldError: A listed entry isn't a JSON object, or, with several
                accounts listed, has an ``is_default`` that can't be read, or, given
                ``account_number``, has an ``account_number`` that isn't a string; or, without
                ``account_number``, the default account has no number or one that isn't ASCII
                letters and digits; or the account's entry holds a value its model can't read;
                no money has moved.
        """
        return await self._run(
            transfer(
                self._state,
                ach_relationship,
                amount,
                "deposit",
                account_number=account_number,
                ref_id=ref_id,
            )
        )

    @requires_login
    async def withdraw_funds_to_bank_account(
        self,
        ach_relationship: str,
        amount: Decimal | str | int,
        *,
        account_number: str | None = None,
        ref_id: str | None = None,
    ) -> BankTransfer:
        """Withdraw money from the brokerage account to a linked bank account.

        This call moves real money. Its request is sent once, and never sent twice after a
        timeout, a lost connection or any answer but a 401; after a 401 it is sent once more
        with the renewed session, carrying the same ``ref_id``, the caller's included.

        After a timeout, a dropped connection, a 5xx, an unreadable reply or an empty one,
        the transfer may have been made: read the bank transfers before calling again, or the
        money may move twice. The error holds the ``ref_id`` sent as its ``ref_id`` and names it
        in its note or message: look the transfer up by that ``ref_id``
        (``BankTransfer.ref_id``) before sending it again. Don't rely on Robinhood refusing a
        resent or reused ``ref_id``: whether it deduplicates on one isn't known. The same holds
        for an ``AsyncClient`` call cancelled once its request was sent, under
        ``asyncio.timeout`` for example: the ``CancelledError`` carries no note and no
        ``ref_id``, so pass your own ``ref_id`` to know which one was sent.

        Args:
            ach_relationship: A linked bank account's ``url`` (``BankAccount.url``), exactly
                as Robinhood gives it.
            amount: The amount in dollars, greater than zero, with at most two decimal places
                as written. It is never rounded: ``"10.500"`` is refused.
            account_number: The brokerage account to move the money from
                (``Account.account_number``). Only the default account can be named: Robinhood
                recorded every live bank transfer checked up to 2026-12-08 against the login's
                default account, whichever account it named (see the limitations page). ``None``
                names the default account. The call first reads the account listing and refuses an
                unlisted number, an IRA, an account whose type Robinhood didn't send and any account
                but the default, then sends the default's number, in the listing's spelling, as
                ``account_id``. It isn't verified whether Robinhood uses the default account or the
                account the bank link belongs to: with a link that belongs to another account, an
                IRA included, the money may move out of that account, which these checks don't
                cover.
            ref_id: The transfer's reference id, a UUID in lower case with hyphens as
                ``str(uuid.uuid4())`` writes it, sent as given; ``None`` sends a fresh one. The
                error after which the transfer may have been made holds the one sent as its
                ``ref_id`` and in its note or message.

        Returns:
            The ``BankTransfer`` Robinhood sends back.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``ach_relationship`` or ``account_number`` isn't a ``str``, ``amount``
                isn't a ``Decimal``, ``str`` or ``int``, or is a ``bool``, or ``ref_id`` is
                neither a ``str`` nor ``None``; nothing is sent.
            ValueError: ``ach_relationship`` isn't a linked bank account's ``url``,
                ``amount`` isn't a finite number greater than zero with at most two decimal
                places, ``account_number`` isn't ASCII letters and digits, or ``ref_id`` isn't
                a UUID in lower case with hyphens; nothing is sent.
                After the listing is read, and before anything is sent, it also raises when
                ``account_number`` names an IRA or an account whose type Robinhood didn't
                send, isn't one of the listed accounts, matches two of them only when letter
                case is ignored, or names an account other than the default; or, without
                ``account_number``, when the default account is an IRA or Robinhood didn't
                send its type; only the listing was read.
            DefaultAccountError: Robinhood lists no account, or lists several and marks none
                or several as the default: no transfer can be made until the listing has a
                single default account; only the listing was read. Given ``account_number``,
                the number is checked against the listing first: one the listing doesn't hold,
                one matching two listed numbers only when letter case is ignored, or one
                naming an IRA or an account whose type Robinhood didn't send raises
                ``ValueError`` instead, as every number does when no account is listed.
            RequestFailedError: A request failed. Once the transfer's request was sent, every
                failure of it except a 4xx refusal other than a 408 or 409 carries a note saying the
                transfer may have been made, a 5xx, a read or write timeout and a dropped connection
                among them: "The transfer may have been made: read the bank transfers before trying
                again; its ref_id is <ref_id>." An error carrying that note holds the id sent as
                its ``ref_id``; a refusal or a failed listing read carries neither. A success
                reply the call can't use raises
                ``UnexpectedResponseError`` instead, as its entry says.
            UnexpectedResponseError: A page of the account listing isn't a page of results,
                or links off Robinhood's hosts; no money has moved. After the request is
                sent, a success reply that can't be read, has no id, or names an account other
                than the one asked for (its ``account_id``, or the account segment of its
                ``account`` URL as sent, ASCII letter case ignored; a null or absent value names
                none, and any other value that isn't ASCII counts as another) raises it too, and
                the transfer may have been made: see
                ``RequestFailedError``. Its message then ends naming the ``ref_id`` sent, which
                its ``ref_id`` holds. A success reply with no body, a 204 included, can't be
                read, nor can one that isn't a JSON object or holds a value a field can't read;
                the error's ``body`` is the reply.
            UnreadableFieldError: A listed entry isn't a JSON object, or, with several
                accounts listed, has an ``is_default`` that can't be read, or, given
                ``account_number``, has an ``account_number`` that isn't a string; or, without
                ``account_number``, the default account has no number or one that isn't ASCII
                letters and digits; or the account's entry holds a value its model can't read;
                no money has moved.
        """
        return await self._run(
            transfer(
                self._state,
                ach_relationship,
                amount,
                "withdraw",
                account_number=account_number,
                ref_id=ref_id,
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
            RequestFailedError: A request failed. Once the request was sent, every failure of it
                except a 4xx refusal other than a 408 or 409 carries a note saying the account may
                have been unlinked, a 5xx, a read or write timeout and a dropped connection among
                them: read the linked bank accounts before calling again.
            UnexpectedResponseError: The success reply isn't a JSON object, holds a value a
                field can't read, or has no id; its message says the account may have been
                unlinked.
        """
        return await self._run(unlink(self._state, bank_id))
