"""Transfers of cash between the login's own individual accounts, on both clients.

``greenrobin_stocks._banking`` states the rules every banking sub-package follows.
"""

from decimal import Decimal

from greenrobin_stocks._banking._internal_transfers.models import InternalTransfer
from greenrobin_stocks._banking._internal_transfers.routine import transfer_between_accounts
from greenrobin_stocks._core import AsyncCore, SyncCore, requires_login

__all__ = ["InternalTransfer"]

CLIENT_DOC = ""


class SyncMethods(SyncCore):
    """The internal-transfer method on ``Client``."""

    @requires_login
    def transfer_funds_between_accounts(
        self,
        amount: Decimal | str | int,
        *,
        from_account_number: str,
        to_account_number: str,
    ) -> InternalTransfer:
        """Move cash from one of the login's individual brokerage accounts to another.

        This call moves real money. It reads the account listing, the accounts Robinhood offers
        for transfers and Robinhood's validation of the transfer, then sends two POSTs with the
        same body. Each POST is sent once, and never sent twice after a timeout, a lost
        connection or any answer but a 401; after a 401 it is sent once more with the renewed
        session.

        Neither account has a default. Only accounts whose ``brokerage_account_type`` is
        ``"individual"`` are accepted; any other type, retirement accounts among them, is
        refused.

        As of December 2026, Robinhood's help article on transfers between accounts
        (https://robinhood.com/us/en/support/articles/internal-assets-transfer/) gives three
        rules: settled cash only, a cutoff at 8 PM Eastern time for the same day, and 10
        transfers a day. The library checks none of them itself.

        After a timeout, a dropped connection, a 5xx or an unreadable reply, the transfer may
        have been made: read ``get_unified_transfers()`` before calling again, or the money may
        move twice. The same holds for an ``AsyncClient`` call cancelled once its first POST
        was sent, under ``asyncio.timeout`` for example: the ``CancelledError`` carries no
        note. The Error handling page says how to find the transfer:
        https://jartan-llc.github.io/greenrobin-stocks/error-handling.html#when-an-order-may-have-been-placed

        Args:
            amount: The amount in dollars, greater than zero, with at most two decimal places
                as written. It is never rounded: ``"10.500"`` is refused.
            from_account_number: The account the cash leaves (``Account.account_number``).
            to_account_number: The account the cash reaches (``Account.account_number``).

        Returns:
            Robinhood's answer, whose ``transfer_id`` is never empty. A return means Robinhood
            answered with this transfer id, not that the transfer completed or needs no
            approval: find its record, the ``UnifiedTransfer`` in ``get_unified_transfers()``
            whose ``id`` equals ``transfer_id``, and check its ``state``. If no record with that
            id appears, don't call again until the app's history shows what happened.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``float`` or ``bool``
                ``amount``; nothing is sent.
            ValueError: An argument's value is invalid, such as an ``amount`` with more than two
                decimal places, or both numbers are the same; nothing is sent. After the listing
                is read, also raised when an account number isn't one of the listed accounts or
                names an account whose ``brokerage_account_type`` isn't ``"individual"``, or
                both numbers name the same listed account; only the listing was read. Also when
                Robinhood doesn't offer an account for transfers between accounts; no money has
                moved.
            RequestFailedError: A request failed. After some failures of a POST, such as a
                timeout, a 5xx or a success answer whose body is neither empty nor JSON, the
                transfer may have been made: the error's note then says so. Look for the
                transfer in ``get_unified_transfers()`` before calling again. An empty or JSON
                success answer the call can't use carries no note: it raises
                ``UnexpectedResponseError``.
            UnexpectedResponseError: A page of the account listing isn't a page of results,
                or links off Robinhood's hosts; or a page of the accounts offered for transfers
                isn't a page of results, or links off Robinhood's hosts, or an offered account
                holding an asked number can't be read; no money has moved.
                Robinhood's validation not accepting the transfer, and an answer to the first
                POST that asks for an action or can't be used, raise it before the transfer's
                create request is sent: the error's ``url`` names the request. A reply to the
                second POST without a usable transfer id, or whose ``source`` or ``sink`` names
                an account other than the one asked for (ASCII letter case ignored; a side or
                its ``id`` null or absent names none, and any other value that isn't ASCII
                counts as another), raises it with the reply as ``body``, and
                its message, not a note, says the transfer may have been made.
            UnreadableFieldError: A listed entry isn't a JSON object, or has an
                ``account_number`` that isn't a string, or an account's entry holds a value its
                model can't read; only the listing was read.
        """
        return self._run(
            transfer_between_accounts(self._state, amount, from_account_number, to_account_number)
        )


class AsyncMethods(AsyncCore):
    """The internal-transfer method on ``AsyncClient``, as a coroutine."""

    @requires_login
    async def transfer_funds_between_accounts(
        self,
        amount: Decimal | str | int,
        *,
        from_account_number: str,
        to_account_number: str,
    ) -> InternalTransfer:
        """Move cash from one of the login's individual brokerage accounts to another.

        This call moves real money. It reads the account listing, the accounts Robinhood offers
        for transfers and Robinhood's validation of the transfer, then sends two POSTs with the
        same body. Each POST is sent once, and never sent twice after a timeout, a lost
        connection or any answer but a 401; after a 401 it is sent once more with the renewed
        session.

        Neither account has a default. Only accounts whose ``brokerage_account_type`` is
        ``"individual"`` are accepted; any other type, retirement accounts among them, is
        refused.

        As of December 2026, Robinhood's help article on transfers between accounts
        (https://robinhood.com/us/en/support/articles/internal-assets-transfer/) gives three
        rules: settled cash only, a cutoff at 8 PM Eastern time for the same day, and 10
        transfers a day. The library checks none of them itself.

        After a timeout, a dropped connection, a 5xx or an unreadable reply, the transfer may
        have been made: read ``get_unified_transfers()`` before calling again, or the money may
        move twice. The same holds for an ``AsyncClient`` call cancelled once its first POST
        was sent, under ``asyncio.timeout`` for example: the ``CancelledError`` carries no
        note. The Error handling page says how to find the transfer:
        https://jartan-llc.github.io/greenrobin-stocks/error-handling.html#when-an-order-may-have-been-placed

        Args:
            amount: The amount in dollars, greater than zero, with at most two decimal places
                as written. It is never rounded: ``"10.500"`` is refused.
            from_account_number: The account the cash leaves (``Account.account_number``).
            to_account_number: The account the cash reaches (``Account.account_number``).

        Returns:
            Robinhood's answer, whose ``transfer_id`` is never empty. A return means Robinhood
            answered with this transfer id, not that the transfer completed or needs no
            approval: find its record, the ``UnifiedTransfer`` in ``get_unified_transfers()``
            whose ``id`` equals ``transfer_id``, and check its ``state``. If no record with that
            id appears, don't call again until the app's history shows what happened.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument has the wrong type, such as a ``float`` or ``bool``
                ``amount``; nothing is sent.
            ValueError: An argument's value is invalid, such as an ``amount`` with more than two
                decimal places, or both numbers are the same; nothing is sent. After the listing
                is read, also raised when an account number isn't one of the listed accounts or
                names an account whose ``brokerage_account_type`` isn't ``"individual"``, or
                both numbers name the same listed account; only the listing was read. Also when
                Robinhood doesn't offer an account for transfers between accounts; no money has
                moved.
            RequestFailedError: A request failed. After some failures of a POST, such as a
                timeout, a 5xx or a success answer whose body is neither empty nor JSON, the
                transfer may have been made: the error's note then says so. Look for the
                transfer in ``get_unified_transfers()`` before calling again. An empty or JSON
                success answer the call can't use carries no note: it raises
                ``UnexpectedResponseError``.
            UnexpectedResponseError: A page of the account listing isn't a page of results,
                or links off Robinhood's hosts; or a page of the accounts offered for transfers
                isn't a page of results, or links off Robinhood's hosts, or an offered account
                holding an asked number can't be read; no money has moved.
                Robinhood's validation not accepting the transfer, and an answer to the first
                POST that asks for an action or can't be used, raise it before the transfer's
                create request is sent: the error's ``url`` names the request. A reply to the
                second POST without a usable transfer id, or whose ``source`` or ``sink`` names
                an account other than the one asked for (ASCII letter case ignored; a side or
                its ``id`` null or absent names none, and any other value that isn't ASCII
                counts as another), raises it with the reply as ``body``, and
                its message, not a note, says the transfer may have been made.
            UnreadableFieldError: A listed entry isn't a JSON object, or has an
                ``account_number`` that isn't a string, or an account's entry holds a value its
                model can't read; only the listing was read.
        """
        return await self._run(
            transfer_between_accounts(self._state, amount, from_account_number, to_account_number)
        )
