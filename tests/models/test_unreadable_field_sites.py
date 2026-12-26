"""Every place outside the model base that raises the field error gives its model and path.

Each case drives the smallest entry that reaches one raise site and checks the error's
``model``, ``path`` and message, the message being the text the site has always given.
"""

from collections.abc import Callable

import pytest

from greenrobin_stocks import Client, StockHolding, UnreadableFieldError
from greenrobin_stocks._accounts._history.models import _object_or_none
from greenrobin_stocks._accounts._holdings.assembly import AccountRecords, HeldPosition, keyed
from greenrobin_stocks._accounts._records import Dividend, StockPosition
from greenrobin_stocks._accounts._records.dividends import _amount
from greenrobin_stocks._accounts._selection import Account, Portfolio
from greenrobin_stocks._accounts._selection.rules import (
    _required_number,
    listed_number,
    order_account,
)
from greenrobin_stocks._core import run_sync
from greenrobin_stocks._market_data import NotFound
from greenrobin_stocks._models.base import build
from greenrobin_stocks._streaming.opening import read_stream_token
from tests.accounts.holdings.support import (
    A,
    accounts,
    answer_listing,
    answer_positions,
    by_state,
    position,
)
from tests.conftest import HttpMock
from tests.harness import build_client
from tests.streaming import messages
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

NUMBER = "5QR00000"
OTHER_NUMBER = "5QR99999"
ACCOUNTS = "https://api.robinhood.com/accounts/"
SHARED_KEY = "SHARED"

Expected = tuple[str, str | None, str]


def raised(call: Callable[[], object]) -> UnreadableFieldError:
    with pytest.raises(UnreadableFieldError) as info:
        call()
    return info.value


def attributes(error: UnreadableFieldError) -> Expected:
    """The model, the path and the message before the report clause it must end with."""
    message = str(error)
    assert message.endswith(f"; {ANSWER_CLAUSE}"), message
    return error.model, error.path, message.removesuffix(f"; {ANSWER_CLAUSE}")


# Sites reached through a private function


def held(symbol: str | None, instrument_id: str) -> HeldPosition:
    """A held position keyed by ``symbol``, else by ``instrument_id``."""
    records = AccountRecords(account=build(Account, {}), portfolio=build(Portfolio, {}))
    return HeldPosition(
        position=build(StockPosition, {"symbol": symbol}),
        instrument_id=instrument_id,
        records=records,
        entry=NotFound(instrument_id),
    )


def colliding_holdings() -> object:
    # The second holding has no symbol, so it is keyed by its id, which is the first's symbol.
    holding = build(StockHolding, {})
    return keyed([(held(SHARED_KEY, "id-1"), holding), (held(None, SHARED_KEY), holding)])


def account(**fields: object) -> Account:
    return build(Account, {"account_number": NUMBER, **fields})


@pytest.mark.parametrize(
    ("call", "expected"),
    [
        pytest.param(
            lambda: _object_or_none(5, 3, "cursor_data.price_chart_data"),
            (
                "PortfolioHistoricalSeries",
                "points[3].cursor_data.price_chart_data",
                "PortfolioHistoricalSeries.points[3].cursor_data.price_chart_data: "
                "expected a JSON object",
            ),
            id="history-point-object",
        ),
        pytest.param(
            colliding_holdings,
            (
                "StockPosition",
                "instrument_id",
                "StockPosition.instrument_id: expected a key no other holding has",
            ),
            id="holdings-key",
        ),
        pytest.param(
            lambda: _amount(build(Dividend, {})),
            ("Dividend", "amount", "Dividend.amount: expected a decimal number"),
            id="dividend-amount",
        ),
        pytest.param(
            lambda: listed_number(5),
            ("Account", None, "Account: expected a JSON object"),
            id="listed-entry-object",
        ),
        pytest.param(
            lambda: listed_number({"account_number": 5}),
            ("Account", "account_number", "Account.account_number: expected a string"),
            id="listed-entry-number",
        ),
        pytest.param(
            lambda: order_account(account()),
            ("Account", "url", "Account.url: expected a string"),
            id="order-account-no-url",
        ),
        pytest.param(
            lambda: order_account(account(url=f"{ACCOUNTS}{OTHER_NUMBER}/")),
            ("Account", "url", "Account.url: expected the URL of the account's own number"),
            id="order-account-other-url",
        ),
        pytest.param(
            lambda: _required_number(None),
            ("Account", "account_number", "Account.account_number: expected a string"),
            id="required-number-absent",
        ),
        pytest.param(
            lambda: _required_number("5QR-0000"),
            (
                "Account",
                "account_number",
                "Account.account_number: expected a string of ASCII letters and digits",
            ),
            id="required-number-rule",
        ),
    ],
)
def test_a_private_site_gives_its_model_path_and_message(
    call: Callable[[], object], expected: Expected
):
    assert attributes(raised(call)) == expected


# Sites inside a routine, reached through a call on the suite mock


@pytest.mark.parametrize("method", ["build_holdings", "build_all_holdings"])
def test_a_position_without_an_instrument_id_gives_its_model_and_path(
    client: Client, http: HttpMock, method: str
):
    answer_listing(http, accounts())
    answer_positions(http, A, [position(by_state("active")[0], A, instrument_id=None)])

    error = raised(getattr(client, method))

    assert attributes(error) == (
        "StockPosition",
        "instrument_id",
        "StockPosition.instrument_id: expected a hyphenated UUID",
    )


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        pytest.param(
            ["not", "an", "object"],
            ("stream token answer", None, "stream token answer: expected a JSON object"),
            id="answer",
        ),
        pytest.param(
            {"data": ["not", "an", "object"]},
            ("stream token answer", "data", "stream token answer.data: expected a JSON object"),
            id="data",
        ),
        pytest.param(
            {"data": {"data": "not an object"}},
            (
                "stream token answer",
                "data.data",
                "stream token answer.data.data: expected a JSON object",
            ),
            id="inner-data",
        ),
        pytest.param(
            messages.token_answer(12345),
            (
                "stream token answer",
                "data.data.token",
                "stream token answer.data.data.token: expected a string",
            ),
            id="token-not-text",
        ),
    ],
)
def test_the_stream_token_read_gives_its_model_and_path(
    http: HttpMock, answer: object, expected: Expected
):
    http.get(messages.TOKEN_URL, json=answer)
    state = build_client(Client, handler=http.handle)._state

    error = raised(lambda: run_sync(state, read_stream_token(state)))

    assert attributes(error) == expected
