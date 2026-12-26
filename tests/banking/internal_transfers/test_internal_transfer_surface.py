"""``transfer_funds_between_accounts``' surface on both clients.

The method takes the amount by position and both accounts keyword-only with no default,
declares its return, follows the convention, names the exceptions it raises, and states its
money warning, the cancellation sentence and what each refusal has sent.
"""

import inspect
import typing
from decimal import Decimal

import pytest

from greenrobin_stocks import AsyncClient, Client, InternalTransfer
from tests.banking.support import flat_doc
from tests.convention import assert_follows_convention
from tests.docstring_raises import MAY_HAVE_BEEN_PLACED_FRAGMENT, entries

pytestmark = pytest.mark.unit

CLASSES = [Client, AsyncClient]
NAME = "transfer_funds_between_accounts"
RAISES = {
    "LoginRequiredError",
    "TypeError",
    "ValueError",
    "RequestFailedError",
    "UnexpectedResponseError",
    "UnreadableFieldError",
}
MONEY_PHRASES = [
    "This call moves real money.",
    "After a timeout, a dropped connection, a 5xx or an unreadable reply, the transfer may "
    "have been made: read ``get_unified_transfers()`` before calling again, or the money may "
    "move twice.",
    "The same holds for an ``AsyncClient`` call cancelled once its first POST was sent, under "
    "``asyncio.timeout`` for example: the ``CancelledError`` carries no note.",
    "The Error handling page says how to find the transfer: "
    "https://jartan-llc.github.io/greenrobin-stocks/error-handling.html"
    f"#{MAY_HAVE_BEEN_PLACED_FRAGMENT}",
]
REFUSAL_GUARANTEES = {
    "LoginRequiredError": ["; nothing is sent."],
    "TypeError": ["; nothing is sent."],
    "ValueError": ["; nothing is sent.", "; only the listing was read.", "; no money has moved."],
    "UnexpectedResponseError": ["; no money has moved."],
    "UnreadableFieldError": ["; only the listing was read."],
}


@pytest.mark.parametrize("cls", CLASSES, ids=lambda c: c.__name__)
def test_the_amount_is_positional_and_both_accounts_keyword_only_with_no_default(cls: type):
    method = getattr(cls, NAME)

    parameters = inspect.signature(method).parameters
    assert list(parameters) == ["self", "amount", "from_account_number", "to_account_number"]
    assert parameters["amount"].kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
    for name in ("from_account_number", "to_account_number"):
        assert parameters[name].kind is inspect.Parameter.KEYWORD_ONLY
        assert parameters[name].default is inspect.Parameter.empty
    assert typing.get_type_hints(method) == {
        "amount": Decimal | str | int,
        "from_account_number": str,
        "to_account_number": str,
        "return": InternalTransfer,
    }
    assert inspect.iscoroutinefunction(method) is (cls is AsyncClient)
    assert_follows_convention(method)


@pytest.mark.parametrize("cls", CLASSES, ids=lambda c: c.__name__)
def test_a_missing_account_is_refused_by_python_before_anything_is_sent(cls: type):
    method = getattr(cls, NAME)

    with pytest.raises(TypeError):
        inspect.signature(method).bind(None, "1", from_account_number="930000001")


@pytest.mark.parametrize("cls", CLASSES, ids=lambda c: c.__name__)
def test_the_docstring_names_the_exceptions_it_raises(cls: type):
    assert set(entries(getattr(cls, NAME))) == RAISES


@pytest.mark.parametrize("phrase", MONEY_PHRASES)
@pytest.mark.parametrize("cls", CLASSES, ids=lambda c: c.__name__)
def test_the_docstring_states_the_money_warning(cls: type, phrase: str):
    assert phrase in flat_doc(getattr(cls, NAME))


@pytest.mark.parametrize(
    ("exception", "phrase"),
    [(e, p) for e, phrases in REFUSAL_GUARANTEES.items() for p in phrases],
)
@pytest.mark.parametrize("cls", CLASSES, ids=lambda c: c.__name__)
def test_each_refusal_states_what_reached_robinhood(cls: type, exception: str, phrase: str):
    assert phrase in entries(getattr(cls, NAME))[exception]


@pytest.mark.parametrize("cls", CLASSES, ids=lambda c: c.__name__)
def test_the_request_failure_entry_opens_with_the_literal_sentence(cls: type):
    assert entries(getattr(cls, NAME))["RequestFailedError"].startswith("A request failed.")


# The note covers failures of a request itself, a body that isn't JSON included; an empty or
# JSON answer the call can't use carries none, and the entries must say so, or a caller deciding
# from ``__notes__`` could send it twice.
NOTE_CARVE_OUT = (
    "An empty or JSON success answer the call can't use carries no note: it raises "
    "``UnexpectedResponseError``."
)
CREATE_REPLY_MESSAGE = (
    "A reply to the second POST without a usable transfer id, or whose ``source`` or ``sink`` "
    "names an account other than the one asked for (ASCII letter case ignored; a side or its "
    "``id`` null or absent names none, and any other value that isn't ASCII counts as another), "
    "raises it with the reply as ``body``, and its message, not a note, "
    "says the transfer may have been made."
)


@pytest.mark.parametrize("cls", CLASSES, ids=lambda c: c.__name__)
def test_the_request_failure_entry_says_which_failures_carry_no_note(cls: type):
    assert entries(getattr(cls, NAME))["RequestFailedError"].endswith(NOTE_CARVE_OUT)


@pytest.mark.parametrize("cls", CLASSES, ids=lambda c: c.__name__)
def test_the_unexpected_answer_entry_says_the_create_reply_warns_in_its_message(cls: type):
    assert entries(getattr(cls, NAME))["UnexpectedResponseError"].endswith(CREATE_REPLY_MESSAGE)
