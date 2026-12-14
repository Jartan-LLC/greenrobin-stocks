"""The account-number checks, the listing match, the default account and the order account.

Also the check that each record a read answers is of an account that read was sent for
(``account_of_read``), with the one builder and parser of an account URL, the error for a
record whose ``account`` isn't one, and the ``AccountsAsked`` a collection read carries; and
``entry_field``, which reads one field of an entry as received through its model. Each is pure:
it sends nothing.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import cast

import httpx2

from greenrobin_stocks._accounts._selection.errors import DefaultAccountError
from greenrobin_stocks._accounts._selection.models import Account
from greenrobin_stocks._models.base import Model, UnreadableFieldError, build
from greenrobin_stocks._request import JSONValue, UnexpectedResponseError

# The API host, copied: ``operations`` and ``_records`` hold it too, but both import this module.
_API = "https://api.robinhood.com"

# Each refusal names the argument by ``name``, never by its value.
UNLISTED_MESSAGE = "{name} isn't one of the accounts Robinhood lists for this login"
CASE_MESSAGE = "{name} matches more than one listed account when letter case is ignored"
# A record's refusal names the record, such as "a position", never its account.
NOT_ASKED_MESSAGE = "{record} is of an account not asked for, or names none"


def check_account_number(value: object, *, name: str = "account_number") -> str:
    """Check an ``account_number`` before it goes into a request's path.

    Only ASCII letters and digits are accepted, so a value can't change the path or the
    query it is put in. The errors name the argument and the rule, never the value.

    Args:
        value: The caller's ``account_number``.
        name: The argument's name in the errors, such as ``account_number[1]`` for a
            sequence's entry.

    Returns:
        ``value``, unchanged.

    Raises:
        TypeError: ``value`` isn't a ``str``.
        ValueError: ``value`` is empty, or holds anything but ASCII letters and digits.
    """
    if not isinstance(value, str):
        msg = f"{name} must be a string of ASCII letters and digits"
        raise TypeError(msg)
    if not is_account_number(value):
        msg = f"{name} must be a non-empty string of ASCII letters and digits only"
        raise ValueError(msg)
    return value


def checked_account_numbers(account_number: object) -> str | tuple[str, ...] | None:
    """Check a collection method's ``account_number`` in each form it takes, sending nothing.

    A ``str`` is one number. Any other sequence of ``str``, such as a list, a tuple or a
    ``deque``, names several, each checked as ``check_account_number`` checks one and named
    ``account_number[i]`` in its errors.

    Args:
        account_number: The caller's ``account_number``: ``None``, a ``str``, or a sequence of
            ``str``.

    Returns:
        ``None`` for ``None``; a ``str`` as given; a sequence as a tuple of its numbers in the
        order given, repeats kept.

    Raises:
        TypeError: ``account_number`` is neither ``None``, a ``str``, nor a sequence, a set or a
            generator included; or it is ``bytes`` or a ``bytearray``; or a sequence's entry
            isn't a ``str``.
        ValueError: A number isn't ASCII letters and digits, or the sequence is empty.
    """
    if account_number is None:
        return None
    if isinstance(account_number, str):
        return check_account_number(account_number)
    # bytes and bytearray are sequences, of ints: refused whole, as a value that isn't text.
    if not isinstance(account_number, Sequence) or isinstance(account_number, bytes | bytearray):
        msg = "account_number must be a string of ASCII letters and digits, or a sequence of them"
        raise TypeError(msg)
    numbers = cast("Sequence[object]", account_number)
    if not numbers:
        msg = "account_number must name at least one account when it is a sequence"
        raise ValueError(msg)
    return tuple(
        check_account_number(number, name=f"account_number[{index}]")
        for index, number in enumerate(numbers)
    )


def is_account_number(value: str) -> bool:
    """Whether ``value`` passes the account-number rule: non-empty, ASCII letters and digits."""
    return value.isascii() and value.isalnum()


def account_number_of(account: Account) -> str:
    """Return the account's number, for a request that names the account.

    The number goes into a request's path, so it is held to ``check_account_number``'s rule.
    A number that fails it is Robinhood's, so the error is an ``UnreadableFieldError`` naming
    the field.

    Raises:
        UnreadableFieldError: The account has no number, or one that isn't ASCII letters
            and digits.
    """
    return _required_number(account.account_number)


def listed_entries(
    entries: Sequence[JSONValue], account_number: object, *, name: str = "account_number"
) -> tuple[JSONValue, ...]:
    """Return the listing entries matching ``account_number``, as received, in the listing's order.

    An entry matches when its number equals ``account_number``; if none does, entries match
    when their number equals it ignoring ASCII letter case. Only a listed number of ASCII
    letters and digits is compared, so every match holds the listing's spelling of one number.

    Args:
        entries: Every entry of the listing, as received.
        account_number: The caller's ``account_number``.
        name: The argument's name in the errors, as ``check_account_number`` takes it.

    Returns:
        The matching entries, unchanged and unbuilt; never empty.

    Raises:
        TypeError: ``account_number`` isn't a ``str``.
        ValueError: ``account_number`` isn't ASCII letters and digits, matches no entry, or
            matches entries whose numbers differ only in letter case.
        UnreadableFieldError: An entry isn't a JSON object, or its ``account_number`` isn't
            a string.
    """
    # Callers have checked the form already; checking again keeps this function's own TypeError
    # and ValueError, where an unchecked value would fail on .lower() with AttributeError.
    wanted = check_account_number(account_number, name=name)
    numbered = [(entry, listed_number(entry)) for entry in entries]
    comparable = [
        (entry, number)
        for entry, number in numbered
        if number is not None and is_account_number(number)
    ]
    matched = [(entry, number) for entry, number in comparable if number == wanted] or [
        (entry, number) for entry, number in comparable if number.lower() == wanted.lower()
    ]
    if not matched:
        raise ValueError(UNLISTED_MESSAGE.format(name=name))
    if len({number for _, number in matched}) > 1:
        raise ValueError(CASE_MESSAGE.format(name=name))
    return tuple(entry for entry, _ in matched)


def listed_number(entry: JSONValue) -> str | None:
    """Read one listing entry's ``account_number`` as ``Account`` reads it, building nothing.

    Raises:
        UnreadableFieldError: ``entry`` isn't an object, or its number isn't a string; with
            the message ``Account`` gives.
    """
    if not isinstance(entry, dict):
        msg = "Account: expected a JSON object"
        raise UnreadableFieldError(msg)
    number = entry.get("account_number")
    if number is None or isinstance(number, str):
        return number
    msg = "Account.account_number: expected a string"
    raise UnreadableFieldError(msg)


def listed_numbers(entries: Sequence[JSONValue]) -> tuple[str, ...]:
    """Return the listing's numbers a record's account can be matched against, in listing order.

    Unlike ``listed_entries``, it skips an entry it can't read rather than refusing it: an entry
    that isn't an object, or whose ``account_number`` isn't a string of ASCII letters and
    digits. Without a number, another account's unreadable entry mustn't stop the call
    (``default_entry``'s rule), and a number that can't be read can't be a record's anyway.
    """
    return tuple(
        number
        for entry in entries
        if isinstance(entry, dict)
        and isinstance(number := entry.get("account_number"), str)
        and is_account_number(number)
    )


@dataclass(frozen=True)
class OrderAccount:
    """An account an order can name: its record, with its number and URL checked present.

    Attributes:
        account: The account's record.
        number: Its number, held to the account-number rule.
        url: Its URL, which an order body names it by.
    """

    account: Account
    number: str
    url: str


def order_account(account: Account) -> OrderAccount:
    """Check that an order can name the account, by its number and its URL.

    Raises:
        UnreadableFieldError: The account has no number, or one that isn't ASCII letters
            and digits, or has no URL.
    """
    number = account_number_of(account)
    if account.url is None:
        msg = "Account.url: expected a string"
        raise UnreadableFieldError(msg)
    return OrderAccount(account=account, number=number, url=account.url)


def default_entry(entries: Sequence[JSONValue]) -> JSONValue:
    """Return the default account's entry, as received: the only listed one, or the marked one.

    With one entry listed, it is the default and its ``is_default`` isn't read. With several,
    only ``is_default`` decides; an absent, ``null`` or ``""`` marker counts as not marked.
    Nothing is built, so an unreadable value in any account, the default's included, doesn't
    stop the choice.

    Args:
        entries: Every entry of the listing, as received.

    Returns:
        The default's entry, unchanged and unbuilt.

    Raises:
        DefaultAccountError: The listing is empty, or holds several entries and marks none or
            several of them.
        UnreadableFieldError: With several listed, an entry isn't a JSON object, or its
            ``is_default`` isn't ``true``, ``false``, ``null`` or ``""``.
    """
    if len(entries) == 1:
        return entries[0]
    marked = [entry for entry in entries if _is_marked(entry)]
    if len(marked) != 1:
        raise DefaultAccountError(listed=len(entries), marked=len(marked))
    return marked[0]


def entry_number(entry: JSONValue) -> str:
    """Read one listing entry's number, for a request that names the account, building nothing.

    The number is held to ``check_account_number``'s rule, as ``account_number_of`` holds a
    built account's.

    Raises:
        UnreadableFieldError: ``entry`` isn't an object, or has no number, or one that isn't
            ASCII letters and digits; with the message ``account_number_of`` gives.
    """
    return _required_number(listed_number(entry))


def account_url(number: str) -> str:
    """Return an account's URL, ``account_url_number``'s inverse, by its checked number."""
    return f"{_API}/accounts/{number}/"


def account_url_segment(url: str | None) -> str | None:
    """Return an account URL's account segment as sent, or ``None`` when ``url`` isn't one.

    The path is read as sent, not percent-decoded: ``/accounts/12%33/`` gives ``"12%33"``.
    An account URL's path is ``/accounts/<segment>/``, the trailing slash optional and empty
    segments skipped; the segment is returned whatever its characters, so a caller can compare
    it. Anything else, a URL that can't be parsed included, gives ``None``.
    """
    if url is None:
        return None
    try:
        raw_path = httpx2.URL(url).raw_path
    except httpx2.InvalidURL:
        return None
    if not raw_path.isascii():
        return None
    path = raw_path.decode("ascii").partition("?")[0]
    match [segment for segment in path.split("/") if segment]:
        case ["accounts", segment]:
            return segment
        case _:
            return None


def account_url_number(url: str | None) -> str | None:
    """Return the number in an account URL, or ``None`` when ``url`` isn't one.

    An account URL's path is ``/accounts/<number>/``, the trailing slash optional, and its
    number is ASCII letters and digits as sent: the segment is read without percent-decoding,
    so a percent-encoded one, such as ``12%33``, names no account. Anything else, a URL that
    can't be parsed included, names no account.
    """
    segment = account_url_segment(url)
    if segment is None or not is_account_number(segment):
        return None
    return segment


def entry_field(model: type[Model], entry: JSONValue, name: str) -> object:
    """Read one field of an entry as received, as building it into ``model`` reads it.

    Only that field is read, so an unreadable value elsewhere in the entry fails nothing: the
    model is built from a payload holding that one key, or from ``entry`` itself when it isn't
    an object.

    Args:
        model: The model declaring the field.
        entry: The entry as received.
        name: The declared field's name.

    Returns:
        The field's value, as the model reads it.

    Raises:
        UnreadableFieldError: ``entry`` isn't an object, or the field's value can't be read;
            with the message ``build`` gives.
    """
    payload = {name: entry.get(name)} if isinstance(entry, dict) else entry
    return getattr(build(model, payload), name)


@dataclass(frozen=True)
class AccountsAsked:
    """The accounts a collection read covers, from one read of the listing.

    Attributes:
        asked: The accounts asked for, in the listing's spelling and in the order given,
            each once: the default's alone when none was given.
        listed: Every listed number of ASCII letters and digits, in listing order, for
            ``asked_account_number`` to match a record's number against.
    """

    asked: tuple[str, ...]
    listed: tuple[str, ...]


def account_of_read(  # noqa: PLR0913 -- each caller passes its own record, URL and body
    number: str | None,
    listed: Sequence[str],
    sent: tuple[str, ...],
    *,
    record: str,
    url: str,
    body: object,
    outcome: str = "",
) -> str:
    """Return the account a record one read answered is of, raising unless that read asked for it.

    A record is checked against the accounts its own read was sent for, not every account the
    call asked for: were Robinhood to ignore a read's filter, two reads would answer the same
    records, and a check against every account asked would pass both copies. ``number`` is
    matched as ``asked_account_number`` matches it, against the call's listing.

    Args:
        number: The account number the record names, or ``None`` when it names none.
        listed: Every number of the listing the call read, as ``AccountsAsked.listed``.
        sent: The accounts the read was sent for, in the listing's spelling.
        record: The record as the error names it, such as ``"a position"``.
        url: The URL read, the error's ``url``.
        body: The record, the error's ``body``.
        outcome: Text ending the error's detail, such as what the call didn't do.

    Returns:
        The account, in the listing's spelling.

    Raises:
        UnexpectedResponseError: ``number`` is ``None``, or isn't one of the accounts the read
            was sent for; the message names the record, never an account.
    """
    asked = None if number is None else asked_account_number(number, sent, listed)
    if asked is None:
        detail = NOT_ASKED_MESSAGE.format(record=record) + outcome
        raise UnexpectedResponseError(method="GET", url=url, body=body, detail=detail)
    return asked


def not_an_account_url(record: str, *, url: str, body: object) -> UnexpectedResponseError:
    """Return the error for a record whose ``account`` isn't an account URL.

    Args:
        record: The record as the error names it, such as ``"an event"``.
        url: The URL read, the error's ``url``.
        body: The record, the error's ``body``.
    """
    detail = f"{record}'s account isn't an account URL"
    return UnexpectedResponseError(method="GET", url=url, body=body, detail=detail)


def asked_account_number(number: str, asked: Sequence[str], listed: Sequence[str]) -> str | None:
    """Return which asked account a record's ``number`` is, matched as a given number is.

    ``number`` equal to an asked spelling is that account. Otherwise, when exactly one listed
    number equals it ignoring ASCII letter case and that number is asked, it is that account.
    So when the listing holds two numbers that differ only in case, each matches only itself.

    Args:
        number: The number a record names.
        asked: The accounts asked for, in the listing's spelling.
        listed: Every number of the listing the call read; empty to compare exactly.

    Returns:
        The asked spelling the record is of; ``None`` for another account, or a number that
        matches two listed spellings.
    """
    if number in asked:
        return number
    if not is_account_number(number):
        return None
    folded = [one for one in listed if is_account_number(one) and one.lower() == number.lower()]
    if len(folded) == 1 and folded[0] in asked:
        return folded[0]
    return None


def _required_number(number: str | None) -> str:
    """Return an account's number, raising unless it is present and ASCII letters and digits."""
    if number is None:
        msg = "Account.account_number: expected a string"
        raise UnreadableFieldError(msg)
    if not is_account_number(number):
        msg = "Account.account_number: expected a string of ASCII letters and digits"
        raise UnreadableFieldError(msg)
    return number


def _is_marked(entry: JSONValue) -> bool:
    """Read whether one entry's ``is_default`` marks it as the default.

    ``true`` marks it; ``false``, ``null``, ``""`` or no key don't; another value raises as
    building the entry would.
    """
    return entry_field(Account, entry, "is_default") is True
