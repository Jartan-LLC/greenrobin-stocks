"""The convention checker passes conforming samples and fails each Checked rule's breach.

The samples are module-level, so the checker can reach their owning classes. A sample that
breaks a rule on purpose carries line-scoped suppressions for the lint it trips.
"""

import functools
import inspect
import re
import sys
import typing
from collections.abc import AsyncIterator, Callable, Generator, Iterator, Sequence
from pathlib import Path
from typing import Annotated, Any, Literal, Self, TypedDict, Unpack

import pytest

import greenrobin_stocks
from tests import convention_future_samples
from tests.convention import (
    _ACCOUNT_COLLECTIONS,
    _CHOICE_PARAMETERS,
    _RULES,
    _judge,
    _Part,
    assert_follows_convention,
)

pytestmark = pytest.mark.unit

RULE_ID_PATTERN = r"[NARMD]-\d+"
RULE_ID = re.compile(rf"\b{RULE_ID_PATTERN}\b")

# Conforming samples


def get_quote(symbol: str, *, extended_hours: bool = False) -> list[int]:
    raise NotImplementedError


def login(
    username: str | None = None, password: str | None = None, *, expires_in: int = 86400
) -> bool:
    raise NotImplementedError


def order(symbol: str, quantity: int, side: str, *, account_number: str | None = None) -> int:
    raise NotImplementedError


def get_quotes(input_symbols: list[str]) -> list[int]:
    raise NotImplementedError


class Client:
    def __init__(self, *, timeout: float = 1.0) -> None:
        self.timeout = timeout


class QuoteStream(Iterator[int]):
    def __next__(self) -> int:
        raise NotImplementedError

    def close(self) -> None:
        raise NotImplementedError

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()


class AsyncQuoteStream(AsyncIterator[int]):
    async def __anext__(self) -> int:
        raise NotImplementedError

    async def aclose(self) -> None:
        raise NotImplementedError

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self.aclose()


def subscribe_quotes(input_symbols: list[str]) -> QuoteStream:
    raise NotImplementedError


def get_movers(direction: Literal["up", "down"]) -> list[int]:
    raise NotImplementedError


# Samples that each break one rule


def getQuote(symbol: str) -> int:  # noqa: N802
    raise NotImplementedError


def get_quote_by_name(symbolName: str) -> int:  # noqa: N803
    raise NotImplementedError


def get_quotes_page(symbol: str, page: int = 1) -> int:
    raise NotImplementedError


class AsyncClient:
    def __init__(self, *, timeout: float) -> None:
        self.timeout = timeout


def order_buy_trailing_stop(symbol: str, quantity: int, *, trail_amount: int = 1) -> int:
    raise NotImplementedError


def get_name(symbol: str) -> Any:
    raise NotImplementedError


def get_latest_prices(input_symbols: list[str]) -> dict[str, int]:
    raise NotImplementedError


def get_fundamentals(symbol: str, *, info: str | None = None) -> list[int]:
    raise NotImplementedError


def subscribe_trades(input_symbols: list[str]) -> Iterator[int]:
    raise NotImplementedError


def get_top_movers(direction: str) -> list[int]:
    raise NotImplementedError


# rule ID: (passing sample, failing sample, the subject the failing sample's line names)
PAIRS: dict[str, tuple[Callable[..., object], Callable[..., object], str]] = {
    "N-1": (get_quote, getQuote, "method name"),
    "N-2": (get_quote, get_quote_by_name, "parameter 'symbolName'"),
    "A-2": (login, get_quotes_page, "parameter 'page'"),
    "A-3": (Client.__init__, AsyncClient.__init__, "parameter 'timeout'"),
    "A-4": (order, order_buy_trailing_stop, "parameter 'account_number'"),
    "A-8": (get_movers, get_top_movers, "parameter 'direction'"),
    "R-2": (get_quote, get_name, "return annotation"),
    "R-3": (get_quotes, get_latest_prices, "return annotation"),
    "R-5": (get_quote, get_fundamentals, "parameter 'info'"),
    "R-7": (subscribe_quotes, subscribe_trades, "return annotation"),
}


def _message(obj: object) -> str | None:
    """The checker's failure message for ``obj``, or ``None`` when it passes."""
    try:
        assert_follows_convention(obj)
    except AssertionError as exc:
        return str(exc)
    return None


def _failure(obj: object) -> str:
    message = _message(obj)
    assert message is not None, f"{obj!r} passed"
    return message


def _rule_line(rule_id: str, subject: str) -> str:
    rule = next(rule for rule in _RULES if rule.id == rule_id)
    return f"{rule.id} {rule.title}: {subject}: "


def _has_line(message: str, prefix: str) -> bool:
    return any(line.startswith(prefix) for line in message.splitlines())


# One pair per Checked rule


@pytest.mark.parametrize(
    "passing", [pytest.param(passing, id=rule_id) for rule_id, (passing, _, _) in PAIRS.items()]
)
def test_rule_pair_passes(passing: Callable[..., object]):
    assert assert_follows_convention(passing) is None


@pytest.mark.parametrize(
    ("rule_id", "failing", "expected_subject"),
    [
        pytest.param(rule_id, failing, subject, id=rule_id)
        for rule_id, (_, failing, subject) in PAIRS.items()
    ],
)
def test_rule_pair_fails(rule_id: str, failing: Callable[..., object], expected_subject: str):
    message = _failure(failing)

    assert set(RULE_ID.findall(message)) == {rule_id}
    assert _has_line(message, _rule_line(rule_id, expected_subject)), message


def test_pair_ids_match_rule_table():
    ids = [rule.id for rule in _RULES]

    assert len(ids) == len(set(ids))
    assert all(re.fullmatch(RULE_ID_PATTERN, rule_id) for rule_id in ids)
    assert list(PAIRS) == ids


CONVENTION_PAGE = Path(__file__).parent.parent / "docs" / "api-convention.md"
RULE_HEADING = re.compile(rf"({RULE_ID_PATTERN}) (.+)")
MARK = re.compile(r"\*\*Mark:\*\* (?:Review|Checked — constrains (.+))")


def _checked_rules_on_page() -> list[tuple[str, str, tuple[str, ...]]]:
    """(ID, title, parts) of every rule the page marks Checked, in page order."""
    checked: list[tuple[str, str, tuple[str, ...]]] = []
    for section in CONVENTION_PAGE.read_text(encoding="utf-8").split("\n### ")[1:]:
        heading, _, body = section.partition("\n")
        marks = [line for line in body.splitlines() if line.startswith("**Mark")]
        rule = RULE_HEADING.fullmatch(heading)
        if rule is None:
            # A rule whose heading is mistyped would otherwise drop out of the comparison.
            assert not marks, f"{heading}: a Mark line under a heading that isn't '<ID> <title>'"
            continue
        assert len(marks) == 1, f"{heading}: expected one Mark line, found {marks}"
        mark = MARK.fullmatch(marks[0])
        assert mark is not None, f"{heading}: unreadable Mark line {marks[0]!r}"
        if mark[1] is not None:
            checked.append((rule[1], rule[2], tuple(mark[1].split(", "))))
    return checked


def test_rule_table_matches_page():
    table = [(rule.id, rule.title, tuple(part.value for part in rule.parts)) for rule in _RULES]

    assert table == _checked_rules_on_page()


@pytest.mark.parametrize("client", [greenrobin_stocks.Client, greenrobin_stocks.AsyncClient])
def test_each_account_collection_is_a_client_method_taking_account_number(client: type):
    # A method renamed or removed would leave its name in the set, checked against nothing.
    stale = sorted(
        name
        for name in _ACCOUNT_COLLECTIONS
        if not callable(method := getattr(client, name, None))
        or "account_number" not in inspect.signature(method).parameters
    )
    assert stale == []


def _choice_names(method: Callable[..., object]) -> set[str]:
    """The names ``method`` takes, a ``**`` parameter's ``TypedDict`` keys included."""
    names: set[str] = set()
    for parameter in inspect.signature(method).parameters.values():
        names.add(parameter.name)
        if typing.get_origin(parameter.annotation) is Unpack:
            names |= set(typing.get_type_hints(typing.get_args(parameter.annotation)[0]))
    return names


@pytest.mark.parametrize("client", [greenrobin_stocks.Client, greenrobin_stocks.AsyncClient])
def test_each_choice_parameter_is_taken_by_a_client_method(client: type):
    # A choice argument renamed or removed would leave its name in the set, checked against
    # nothing.
    taken = set[str]().union(
        *(
            _choice_names(method)
            for name in dir(client)
            if not name.startswith("_") and inspect.isfunction(method := getattr(client, name))
        )
    )
    assert sorted(_CHOICE_PARAMETERS - taken) == []


# Failure branches beyond the pairs' samples


def get_quote_by_position(symbol: str, /) -> int:
    raise NotImplementedError


def get_quotes_of(*symbols: str) -> list[int]:
    raise NotImplementedError


class Session:
    def login(self, /, token: str | None = None) -> bool:
        raise NotImplementedError


class Builders:
    class Client:
        def __init__(self, /, timeout: float) -> None:
            self.timeout = timeout

    class AsyncClient:
        def __init__(self, /, **settings: object) -> None:
            self.settings = settings


class PositionalBuilders:
    class Client:
        def __init__(self, /, *settings: object) -> None:
            self.settings = settings


def order_sell_market(symbol: str, quantity: int, account_number: str | None = None) -> int:
    raise NotImplementedError


def get_dividends(*, account_number: str | None = None) -> list[int]:
    raise NotImplementedError


def get_day_trades(*, account_number: str | Sequence[str] | None = None) -> int:
    raise NotImplementedError


def load_portfolio_profile(account_number: str | None = None) -> int:
    raise NotImplementedError


def order_sell_limit(
    symbol: str, quantity: int, limit_price: float, *, account_number: str = ""
) -> int:
    raise NotImplementedError


def get_news(symbol: str):
    raise NotImplementedError


def get_events(symbol: str) -> list[Any]:
    raise NotImplementedError


def get_watcher(symbol: str) -> Callable[[Any], int]:
    raise NotImplementedError


def getQuoteInfo(symbol: str, info: str = "") -> Any:  # noqa: N802
    raise NotImplementedError


def link_account(username: str | None = None) -> bool:
    raise NotImplementedError


def get_quote_(symbol: str) -> int:
    raise NotImplementedError


def get__quote(symbol: str) -> int:
    raise NotImplementedError


def get_quote_by_id(id_: str) -> int:
    raise NotImplementedError


def get_closes(input_symbols: list[str]) -> list:  # pyright: ignore[reportMissingTypeArgument, reportUnknownParameterType]
    raise NotImplementedError


def get_opens(input_symbols: list[str]) -> Sequence[int]:
    raise NotImplementedError


def get_quote_raw(symbol: str, *, jsonify: bool = True) -> int:
    raise NotImplementedError


def get_quote_data(symbol: str, *, jsonify_data: bool = True) -> int:
    raise NotImplementedError


class Statement:
    def __init__(self, accountNumber: str) -> None:  # noqa: N803
        self.account_number = accountNumber


def order_buy_crypto_limit(
    symbol: str, quantity: int, *, time_in_force: Literal["gtc"] = "gtc"
) -> int:
    raise NotImplementedError


def get_orders_by_side(*, side: str | None = None) -> list[int]:
    raise NotImplementedError


class HistoryKeywords(TypedDict, total=False):
    span: str
    count: int


def get_history(symbol: str, **options: Unpack[HistoryKeywords]) -> list[int]:
    raise NotImplementedError


# (sample, [(rule ID, subject, detail) of each line after the qualname])
FAILURE_LINES = [
    pytest.param(
        get_quote_by_position,
        [("A-2", "parameter 'symbol'", "is positional-only")],
        id="A-2-positional-only",
    ),
    pytest.param(
        get_quotes_of, [("A-2", "parameter 'symbols'", "is a *args parameter")], id="A-2-args"
    ),
    pytest.param(
        Session.login,
        [("A-2", "parameter 'token'", "has a default but is not keyword-only")],
        id="A-2-login-exemption-is-username-and-password-only",
    ),
    pytest.param(
        link_account,
        [("A-2", "parameter 'username'", "has a default but is not keyword-only")],
        id="A-2-login-exemption-is-login-only",
    ),
    pytest.param(
        Builders.Client.__init__,
        [
            ("A-3", "parameter 'timeout'", "is not keyword-only"),
            ("A-3", "parameter 'timeout'", "has no default"),
        ],
        id="A-3-positional-without-default",
    ),
    pytest.param(
        Builders.AsyncClient.__init__,
        [("A-3", "parameter 'settings'", "is a ** parameter")],
        id="A-3-kwargs",
    ),
    pytest.param(
        PositionalBuilders.Client.__init__,
        [
            ("A-2", "parameter 'settings'", "is a *args parameter"),
            ("A-3", "parameter 'settings'", "is a *args parameter"),
        ],
        id="A-3-args",
    ),
    pytest.param(
        order_sell_market,
        [
            ("A-2", "parameter 'account_number'", "has a default but is not keyword-only"),
            ("A-4", "parameter 'account_number'", "is not keyword-only"),
        ],
        id="A-4-positional",
    ),
    pytest.param(
        order_sell_limit,
        [
            ("A-4", "parameter 'account_number'", "does not default to None"),
            ("A-4", "parameter 'account_number'", "is not annotated str | None"),
        ],
        id="A-4-default-not-none",
    ),
    pytest.param(
        get_dividends,
        [("A-4", "parameter 'account_number'", "is not annotated str | Sequence[str] | None")],
        id="A-4-collection-method-takes-a-sequence",
    ),
    pytest.param(
        get_day_trades,
        [("A-4", "parameter 'account_number'", "is not annotated str | None")],
        id="A-4-one-account-method-takes-one-number",
    ),
    pytest.param(
        load_portfolio_profile,
        [
            ("A-2", "parameter 'account_number'", "has a default but is not keyword-only"),
            ("A-4", "parameter 'account_number'", "is not keyword-only"),
        ],
        id="A-4-every-method-with-account-number",
    ),
    pytest.param(
        get_quote_,
        [("N-1", "method name", "'get_quote_' is not snake_case")],
        id="N-1-trailing-_",
    ),
    pytest.param(
        get__quote,
        [("N-1", "method name", "'get__quote' is not snake_case")],
        id="N-1-double-_",
    ),
    pytest.param(
        get_quote_by_id, [("N-2", "parameter 'id_'", "is not snake_case")], id="N-2-trailing-_"
    ),
    pytest.param(
        Statement.__init__,
        [("N-2", "parameter 'accountNumber'", "is not snake_case")],
        id="N-2-init",
    ),
    pytest.param(get_news, [("R-2", "return annotation", "is missing")], id="R-2-missing"),
    pytest.param(
        get_closes,  # pyright: ignore[reportUnknownArgumentType]
        [("R-3", "return annotation", "is not list[...]")],
        id="R-3-bare-list",
    ),
    pytest.param(get_opens, [("R-3", "return annotation", "is not list[...]")], id="R-3-sequence"),
    pytest.param(
        get_quote_raw, [("R-5", "parameter 'jsonify'", "is not allowed")], id="R-5-jsonify"
    ),
    pytest.param(
        get_quote_data,
        [("R-5", "parameter 'jsonify_data'", "is not allowed")],
        id="R-5-jsonify_data",
    ),
    pytest.param(
        get_events, [("R-2", "return annotation", "mentions typing.Any")], id="R-2-nested-any"
    ),
    pytest.param(
        get_watcher,
        [("R-2", "return annotation", "mentions typing.Any")],
        id="R-2-any-in-callable-parameters",
    ),
    pytest.param(
        getQuoteInfo,
        [
            ("N-1", "method name", "'getQuoteInfo' is not snake_case"),
            ("A-2", "parameter 'info'", "has a default but is not keyword-only"),
            ("R-2", "return annotation", "mentions typing.Any"),
            ("R-5", "parameter 'info'", "is not allowed"),
        ],
        id="several-rules-in-page-order",
    ),
    pytest.param(
        order_buy_crypto_limit,
        [("A-8", "parameter 'time_in_force'", "is not annotated str, as an order's choice is")],
        id="A-8-order-literal",
    ),
    pytest.param(
        get_orders_by_side,
        [
            (
                "A-8",
                "parameter 'side'",
                "is not annotated with one Literal of its values, as a read's choice is",
            )
        ],
        id="A-8-read-optional-str",
    ),
    pytest.param(
        get_history,
        [
            (
                "A-8",
                "parameter 'options'",
                "key 'span' is not annotated with one Literal of its values, as a read's choice is",
            )
        ],
        id="A-8-unpacked-key",
    ),
]


@pytest.mark.parametrize(("sample", "expected"), FAILURE_LINES)
def test_failure_lines(sample: Callable[..., object], expected: list[tuple[str, str, str]]):
    lines = _failure(sample).splitlines()

    assert lines[0] == sample.__qualname__
    assert lines[1:] == [
        f"{_rule_line(rule_id, subject)}{detail}" for rule_id, subject, detail in expected
    ]


def order_buy_crypto_by_price(
    symbol: str, amount_in_dollars: float, *, time_in_force: str = "gtc"
) -> int:
    raise NotImplementedError


def get_all_positions(*, account_number: str | Sequence[str] | None = None) -> list[int]:
    raise NotImplementedError


def get_portfolio_profile(*, account_number: str | None = None) -> int:
    raise NotImplementedError


def _get_prices(input_symbols: list[str]) -> dict[str, int]:
    raise NotImplementedError


def _get_history(spanName: str, info: str | None = None):  # noqa: N803
    raise NotImplementedError


class Position:
    def __init__(self, symbol: str):
        self.symbol = symbol


def get_top_100(count_2: int) -> list[int]:
    raise NotImplementedError


def get_quotes_with(symbol: str, **filters: str) -> list[int]:
    raise NotImplementedError


def get_transfers(*, direction: Literal["received"] | None = None) -> list[int]:
    raise NotImplementedError


class FilledKeywords(TypedDict, total=False):
    side: Literal["buy", "sell"] | None
    note: str


def get_fills(**filters: Unpack[FilledKeywords]) -> list[int]:
    raise NotImplementedError


def sign_request(method: str, path: str) -> str:
    raise NotImplementedError


@pytest.mark.parametrize(
    "sample",
    [
        pytest.param(get_all_positions, id="collection-method"),
        pytest.param(get_portfolio_profile, id="one-account-method"),
    ],
)
def test_a4_passes_each_methods_own_account_number_annotation(sample: Callable[..., object]):
    assert assert_follows_convention(sample) is None


@pytest.mark.parametrize(
    "sample",
    [
        pytest.param(order_buy_crypto_by_price, id="A-4-skips-crypto-orders"),
        pytest.param(_get_prices, id="R-3-skips-private-methods"),
        pytest.param(_get_history, id="N-2-A-2-R-2-R-5-skip-private-methods"),
        pytest.param(Position.__init__, id="R-2-skips-init"),
        pytest.param(get_top_100, id="N-1-N-2-allow-all-digit-words"),
        pytest.param(get_quotes_with, id="A-2-allows-var-keyword"),
        pytest.param(get_transfers, id="A-8-allows-optional-literal"),
        pytest.param(get_fills, id="A-8-allows-unpacked-literal-key"),
        pytest.param(sign_request, id="A-8-skips-non-choice-str"),
    ],
)
def test_rule_does_not_apply(sample: Callable[..., object]):
    assert assert_follows_convention(sample) is None


# Coroutines


async def get_quote_async(symbol: str, *, extended_hours: bool = False) -> list[int]:
    raise NotImplementedError


async def get_quote_by_name_async(symbolName: str) -> int:  # noqa: N803
    raise NotImplementedError


def test_async_def_passes():
    assert assert_follows_convention(get_quote_async) is None


def test_async_def_fails_naming_rule_and_parameter():
    message = _failure(get_quote_by_name_async)

    assert set(RULE_ID.findall(message)) == {"N-2"}
    assert _has_line(message, _rule_line("N-2", "parameter 'symbolName'"))


# Methods, judged without their receiver


class Account:
    # The positional-only receivers fail A-2 if the checker judges them.
    def get_positions(self, /, *, nonzero: bool = True) -> list[int]:
        raise NotImplementedError

    def get_orders(self, page: int = 1) -> list[int]:
        raise NotImplementedError

    @staticmethod
    def get_markets(regionName: str) -> list[int]:  # noqa: N803
        raise NotImplementedError

    @classmethod
    def get_defaults(cls, /, *, nonzero: bool = True) -> list[int]:
        raise NotImplementedError

    @property
    def buying_power(self, /) -> int:
        raise NotImplementedError


@pytest.mark.parametrize(
    ("name", "passes"),
    [
        pytest.param("get_positions", True, id="conforming"),
        pytest.param("get_orders", False, id="violating"),
    ],
)
def test_method_same_verdict_bound_and_through_class(name: str, passes: bool):
    bound = _message(getattr(Account(), name))
    through_class = _message(getattr(Account, name))

    assert bound == through_class
    assert (bound is None) == passes


def test_staticmethod_same_verdict_through_class_and_instance():
    through_class = _failure(Account.get_markets)
    through_instance = _failure(Account().get_markets)

    # The first parameter is kept: a staticmethod has no receiver.
    assert through_class == through_instance
    assert _has_line(through_class, _rule_line("N-2", "parameter 'regionName'"))


def test_classmethod_judged_without_receiver():
    assert assert_follows_convention(Account.get_defaults) is None
    assert assert_follows_convention(Account().get_defaults) is None


def test_property_getter_judged_without_receiver():
    assert assert_follows_convention(Account.buying_power.fget) is None


# Decorated methods


def _logged(func: Callable[..., int]) -> Callable[..., int]:
    @functools.wraps(func)
    def wrapper(*args: object, **kwargs: object) -> int:
        return func(*args, **kwargs)

    return wrapper


class Portfolio:
    @_logged
    def get_history(self, spanName: str) -> int:  # noqa: N803
        raise NotImplementedError


def test_wrapped_method_judged_on_wrapped_signature():
    for message in (_failure(Portfolio.get_history), _failure(Portfolio().get_history)):
        assert _has_line(message, _rule_line("N-2", "parameter 'spanName'"))
        assert "'args'" not in message


# Constructors


class Watchlist:
    def __init__(self, name: str, *, public: bool = False) -> None:
        self.name = name


class Document:
    def __init__(self, info: str) -> None:
        self.info = info


def test_init_judged_on_parameters_without_name_rule():
    name_rules = {rule.id for rule in _RULES if _Part.METHOD_NAME in rule.parts}

    assert assert_follows_convention(Watchlist.__init__) is None
    assert assert_follows_convention(Watchlist("tech").__init__) is None
    for message in (_failure(Document.__init__), _failure(Document("statement").__init__)):
        assert _has_line(message, _rule_line("R-5", "parameter 'info'"))
        assert not set(RULE_ID.findall(message)) & name_rules
        assert all(": method name: " not in line for line in message.splitlines())


# Objects that aren't functions or methods


class _Pricer:
    def __call__(self) -> int:
        raise NotImplementedError


@pytest.mark.parametrize(
    "obj",
    [
        pytest.param(Account, id="class"),
        pytest.param(functools.partial(get_quote, "AAPL"), id="partial"),
        pytest.param(len, id="builtin"),
        pytest.param(42, id="int"),
        pytest.param(vars(Account)["buying_power"], id="property"),
        pytest.param(_Pricer(), id="callable-instance"),
    ],
)
def test_not_a_function_or_method(obj: object):
    with pytest.raises(AssertionError, match="is not a function or method"):
        assert_follows_convention(obj)


# Annotations that don't resolve


def get_ratings(symbol: "UndefinedType") -> int:  # noqa: F821  # pyright: ignore[reportUndefinedVariable, reportUnknownParameterType]
    raise NotImplementedError


def get_splits(symbol: str) -> "UndefinedType":  # noqa: F821  # pyright: ignore[reportUndefinedVariable, reportUnknownParameterType]
    raise NotImplementedError


@pytest.mark.parametrize(
    ("sample", "line"),
    [
        pytest.param(get_ratings, "parameter 'symbol': cannot resolve annotation", id="parameter"),  # pyright: ignore[reportUnknownArgumentType]
        pytest.param(get_splits, "return annotation: cannot resolve annotation", id="return"),  # pyright: ignore[reportUnknownArgumentType]
    ],
)
def test_unresolvable_annotation_names_its_subject(sample: Callable[..., object], line: str):
    assert _has_line(_failure(sample), line)


def get_prices(input_symbols: list[str], *, info: bool = False) -> "UndefinedType":  # noqa: F821  # pyright: ignore[reportUndefinedVariable, reportUnknownParameterType]
    raise NotImplementedError


def test_unresolved_subject_gets_no_annotation_line_but_other_subjects_do():
    # Unresolved, the return annotation would otherwise fail R-3 as "is not list[...]".
    lines = _failure(get_prices).splitlines()  # pyright: ignore[reportUnknownArgumentType]

    assert lines[1].startswith("return annotation: cannot resolve annotation")
    info_line = _rule_line("R-5", "parameter 'info'")
    assert lines[2:] == [f"{info_line}is not allowed"]


def get_quotes_quoted(input_symbols: list[str]) -> list["Any"]:
    raise NotImplementedError


def get_quotes_typed(input_symbols: list[str]) -> list[Callable[["Any"], int]]:
    raise NotImplementedError


def test_quoted_name_inside_annotation_is_unresolved():
    # Left quoted, the Any inside these return annotations would pass R-2.
    for sample in (get_quotes_quoted, get_quotes_typed):
        lines = _failure(sample).splitlines()

        assert len(lines) == 2
        assert lines[1].startswith("return annotation: cannot resolve annotation")
        assert lines[1].endswith("the quoted name 'Any' inside it is not evaluated")


def get_side(symbol: str) -> Literal["buy", "sell"]:
    raise NotImplementedError


def get_label(symbol: Annotated[str, "ticker"]) -> Annotated[str, "label"]:
    raise NotImplementedError


def get_score(symbol: str) -> Annotated[int, Any]:
    raise NotImplementedError


def get_labels(input_symbols: list[str]) -> Annotated[list[str], "labels"]:
    raise NotImplementedError


@pytest.mark.parametrize(
    "sample",
    [
        pytest.param(get_side, id="literal-values"),
        pytest.param(get_label, id="annotated-metadata"),
        pytest.param(get_score, id="annotated-any-metadata"),
        pytest.param(get_labels, id="annotated-list"),
    ],
)
def test_argument_that_is_not_a_type_passes(sample: Callable[..., object]):
    assert assert_follows_convention(sample) is None


def get_page(page: "UndefinedType" = 1) -> int:  # noqa: F821  # pyright: ignore[reportUndefinedVariable, reportUnknownParameterType]
    raise NotImplementedError


def test_unresolved_parameter_keeps_its_rule_lines():
    # The parameter's unresolved annotation doesn't withhold A-2's line, which reads its kind.
    lines = _failure(get_page).splitlines()  # pyright: ignore[reportUnknownArgumentType]

    assert lines[1].startswith("parameter 'page': cannot resolve annotation")
    a2_line = _rule_line("A-2", "parameter 'page'")
    assert lines[2:] == [f"{a2_line}has a default but is not keyword-only"]


def order_sell_stop(symbol: str, quantity: int, *, account_number: "UndefinedType" = None) -> int:  # noqa: F821  # pyright: ignore[reportUndefinedVariable, reportUnknownParameterType]
    raise NotImplementedError


def order_buy_stop(symbol: str, quantity: int, account_number: "UndefinedType" = None) -> int:  # noqa: F821  # pyright: ignore[reportUndefinedVariable, reportUnknownParameterType]
    raise NotImplementedError


def test_unresolved_account_number_withholds_only_a4_annotation_line():
    # Resolved as written, 'UndefinedType' would fail A-4 as "is not annotated str | None".
    conforming = _failure(order_sell_stop).splitlines()  # pyright: ignore[reportUnknownArgumentType]
    positional = _failure(order_buy_stop).splitlines()  # pyright: ignore[reportUnknownArgumentType]

    subject = "parameter 'account_number'"
    assert len(conforming) == 2
    assert conforming[1].startswith(f"{subject}: cannot resolve annotation")
    assert positional[1].startswith(f"{subject}: cannot resolve annotation")
    assert positional[2:] == [
        f"{_rule_line('A-2', subject)}has a default but is not keyword-only",
        f"{_rule_line('A-4', subject)}is not keyword-only",
    ]


def test_quoted_annotation_under_future_import_is_resolved():
    message = _failure(convention_future_samples.get_name)

    assert message.splitlines()[1:] == [
        f"{_rule_line('R-2', 'return annotation')}mentions typing.Any"
    ]
    assert assert_follows_convention(convention_future_samples.get_quotes) is None


# Type aliases, read through to their values

TYPE_ALIAS_NEEDS = "a type alias needs Python 3.12"

if sys.version_info >= (3, 12):
    _T = typing.TypeVar("_T")
    Payload = typing.TypeAliasType("Payload", dict[str, Any])
    Box = typing.TypeAliasType("Box", dict[_T, Any], type_params=(_T,))
    Payloads = typing.TypeAliasType("Payloads", list[Payload])
    Counts = typing.TypeAliasType("Counts", dict[str, int])
    QuotedAny = typing.TypeAliasType("QuotedAny", list["Any"])
    Ints = typing.TypeAliasType("Ints", list[int])
    _statement_aliases: dict[str, object] = {}
    # A cyclic value, or one naming something undefined, needs the lazy value only the type
    # statement gives, and the statement is text here because 3.11 can't parse it.
    exec("type Tree = list[Tree]\ntype Undefined = Missing", _statement_aliases)  # noqa: S102
    Tree = _statement_aliases["Tree"]
    Undefined = _statement_aliases["Undefined"]

    def get_payload(symbol: str) -> Payload:
        raise NotImplementedError

    def get_box(symbol: str) -> Box[int]:
        raise NotImplementedError

    def get_payloads(symbol: str) -> Payloads:
        raise NotImplementedError

    def get_counts(symbol: str) -> Counts:
        raise NotImplementedError

    def get_tree(symbol: str) -> Tree:
        raise NotImplementedError

    def get_undefined(symbol: str) -> Undefined:
        raise NotImplementedError

    def get_quoted_any(symbol: str) -> QuotedAny:
        raise NotImplementedError

    def get_ints(input_symbols: list[str]) -> Ints:
        raise NotImplementedError


def test_type_alias_holding_any_fails_r2():
    if sys.version_info < (3, 12):
        pytest.skip(TYPE_ALIAS_NEEDS)
    r2_line = f"{_rule_line('R-2', 'return annotation')}mentions typing.Any"

    # The bare alias, a subscripted generic one, and one inside another alias's value.
    samples: list[Callable[..., object]] = [get_payload, get_box, get_payloads]

    for sample in samples:
        assert _failure(sample).splitlines() == [sample.__qualname__, r2_line]


def test_type_alias_without_any_passes():
    if sys.version_info < (3, 12):
        pytest.skip(TYPE_ALIAS_NEEDS)

    assert assert_follows_convention(get_counts) is None


def test_cyclic_type_alias_ends_the_walk():
    if sys.version_info < (3, 12):
        pytest.skip(TYPE_ALIAS_NEEDS)

    assert assert_follows_convention(get_tree) is None


def test_type_alias_whose_value_cannot_be_evaluated_is_unresolved():
    if sys.version_info < (3, 12):
        pytest.skip(TYPE_ALIAS_NEEDS)

    # One line, and no R-2 line judging what the walk could not read.
    assert _failure(get_undefined).splitlines()[1:] == [
        "return annotation: cannot resolve annotation Undefined: the type alias 'Undefined'"
        " inside it cannot be evaluated: NameError: name 'Missing' is not defined"
    ]


def test_type_alias_holding_a_quoted_name_is_unresolved():
    if sys.version_info < (3, 12):
        pytest.skip(TYPE_ALIAS_NEEDS)
    lines = _failure(get_quoted_any).splitlines()

    assert len(lines) == 2
    assert lines[1].startswith("return annotation: cannot resolve annotation")
    assert lines[1].endswith("the quoted name 'Any' inside it is not evaluated")


def test_r3_reads_a_type_alias_as_written():
    if sys.version_info < (3, 12):
        pytest.skip(TYPE_ALIAS_NEEDS)

    assert _failure(get_ints).splitlines()[1:] == [
        f"{_rule_line('R-3', 'return annotation')}is not list[...]"
    ]


# A name defined only in the class body


class Quotes:
    class Price:
        pass

    def get_price(self, symbol: str, *, at_least: Price | None = None) -> Price:
        raise NotImplementedError


@pytest.mark.parametrize(
    "sample",
    [
        pytest.param(Quotes.get_price, id="through-class"),
        pytest.param(Quotes().get_price, id="bound"),
    ],
)
def test_name_defined_only_in_class_body_resolves(sample: Callable[..., object]):
    judged = _judge(sample)

    assert judged.return_annotation is Quotes.Price
    assert assert_follows_convention(sample) is None


# Annotations evaluated where they are written, on Python 3.14

DEFERRED_NEEDS = "deferred annotations need Python 3.14"

if sys.version_info >= (3, 14):

    def get_rating(symbol: Missing) -> int:  # noqa: F821
        raise NotImplementedError

    def get_rating_quoted(symbol: "Missing") -> int:  # noqa: F821
        raise NotImplementedError

    def get_rating_history(symbol: str) -> list[Missing]:  # noqa: F821
        raise NotImplementedError

    def get_rating_history_quoted(symbol: str) -> "list[Missing]":  # noqa: F821
        raise NotImplementedError

    def get_rating_or_none(symbol: str) -> Missing | None:  # noqa: F821
        raise NotImplementedError

    def get_rating_or_none_quoted(symbol: str) -> "Missing | None":  # noqa: F821
        raise NotImplementedError

    def get_rating_reference(symbol: str) -> typing.ForwardRef("Missing"):
        raise NotImplementedError


def test_undefined_unquoted_name_fails_as_its_quoted_twin():
    if sys.version_info < (3, 14):
        pytest.skip(DEFERRED_NEEDS)
    twins: list[tuple[Callable[..., object], Callable[..., object], str]] = [
        (get_rating, get_rating_quoted, "parameter 'symbol'"),
        (get_rating_history, get_rating_history_quoted, "return annotation"),
        (get_rating_or_none, get_rating_or_none_quoted, "return annotation"),
    ]

    for unquoted, quoted, subject in twins:
        lines = _failure(unquoted).splitlines()

        assert len(lines) == 2
        assert lines[1].startswith(f"{subject}: cannot resolve annotation ")
        assert lines[1:] == _failure(quoted).splitlines()[1:]


def test_undefined_name_whose_text_evaluates_is_unresolved():
    if sys.version_info < (3, 14):
        pytest.skip(DEFERRED_NEEDS)

    assert _failure(get_rating_reference).splitlines()[1:] == [
        "return annotation: cannot resolve annotation \"typing.ForwardRef('Missing')\":"
        " the name 'Missing' in it is not defined"
    ]


# An owner the checker can't reach


def _local_class_method() -> object:
    class Local:
        def get_quote(self, symbol: str) -> int:
            raise NotImplementedError

    return Local.get_quote


def test_method_of_local_class_fails():
    with pytest.raises(AssertionError, match=r"cannot determine whether .* takes a receiver"):
        assert_follows_convention(_local_class_method())


def get_unreachable(self: object, symbol: str) -> int:
    raise NotImplementedError


get_unreachable.__qualname__ = "Missing.get_unreachable"


def get_unlisted(self: object, symbol: str) -> int:
    raise NotImplementedError


get_unlisted.__qualname__ = "Account.get_unlisted"


@pytest.mark.parametrize(
    ("sample", "reason"),
    [
        pytest.param(
            get_unreachable,
            f"'Missing' is not a class reachable from module {__name__!r}",
            id="owner-not-a-class",
        ),
        pytest.param(
            get_unlisted, "its class has no attribute 'get_unlisted'", id="owner-lacks-method"
        ),
    ],
)
def test_method_whose_owner_is_unreachable_fails(sample: Callable[..., object], reason: str):
    lines = _failure(sample).splitlines()

    assert lines[1:] == [
        f"cannot determine whether {sample.__qualname__} takes a receiver: {reason}"
    ]


# A signature the checker can't read


def get_unreadable(symbol: str) -> int:
    raise NotImplementedError


get_unreadable.__signature__ = "not a signature"  # pyright: ignore[reportFunctionMemberAccess]


def test_unreadable_signature_fails():
    lines = _failure(get_unreadable).splitlines()

    assert len(lines) == 2
    assert lines[1].startswith(f"{get_unreadable!r}: cannot read its signature: ")


# R-7: a result that arrives over time, on a plain and on a coroutine method


async def subscribe_quotes_async(input_symbols: list[str]) -> AsyncQuoteStream:
    raise NotImplementedError


async def subscribe_quotes_sync_stream(input_symbols: list[str]) -> QuoteStream:
    raise NotImplementedError


def subscribe_quotes_async_stream(input_symbols: list[str]) -> AsyncQuoteStream:
    raise NotImplementedError


async def subscribe_quotes_bare(input_symbols: list[str]) -> AsyncIterator[int]:
    raise NotImplementedError


def subscribe_quotes_generator(input_symbols: list[str]) -> Generator[int, None, None]:
    raise NotImplementedError


class StreamingClient:
    def subscribe_quotes(self, input_symbols: list[str]) -> QuoteStream:
        raise NotImplementedError


class AsyncStreamingClient:
    async def subscribe_quotes(self, input_symbols: list[str]) -> AsyncQuoteStream:
        raise NotImplementedError


@pytest.mark.parametrize(
    "sample",
    [
        pytest.param(subscribe_quotes_async, id="coroutine"),
        pytest.param(StreamingClient.subscribe_quotes, id="method"),
        pytest.param(StreamingClient().subscribe_quotes, id="bound-method"),
        pytest.param(AsyncStreamingClient.subscribe_quotes, id="coroutine-method"),
        pytest.param(AsyncStreamingClient().subscribe_quotes, id="bound-coroutine-method"),
    ],
)
def test_a_stream_of_the_methods_kind_passes(sample: Callable[..., object]):
    assert assert_follows_convention(sample) is None


@pytest.mark.parametrize(
    ("sample", "detail"),
    [
        pytest.param(
            subscribe_quotes_sync_stream,
            "is not an asynchronous iterator, and the method is a coroutine function",
            id="sync-stream-on-coroutine",
        ),
        pytest.param(
            subscribe_quotes_async_stream,
            "is not an iterator, and the method is not a coroutine function",
            id="async-stream-on-plain-method",
        ),
        pytest.param(
            subscribe_quotes_bare,
            "is a stream without aclose(), __aenter__(), __aexit__()",
            id="bare-async-iterator",
        ),
        pytest.param(
            subscribe_quotes_generator,
            "is a stream without __enter__(), __exit__()",
            id="generator",
        ),
    ],
)
def test_a_stream_the_caller_cannot_close_fails(sample: Callable[..., object], detail: str):
    message = _failure(sample)

    assert set(RULE_ID.findall(message)) == {"R-7"}
    assert _has_line(message, _rule_line("R-7", "return annotation") + detail), message


# Every violation is of a part its rule constrains

PARAMETER_PARTS = {
    _Part.PARAMETER_NAME,
    _Part.PARAMETER_KIND,
    _Part.PARAMETER_DEFAULT,
    _Part.PARAMETER_ANNOTATION,
}
VIOLATING_SAMPLES: list[Callable[..., object]] = [
    *(failing for _, failing, _ in PAIRS.values()),
    *(typing.cast("Callable[..., object]", param.values[0]) for param in FAILURE_LINES),
    get_prices,  # pyright: ignore[reportUnknownArgumentType]
    get_page,  # pyright: ignore[reportUnknownArgumentType]
    order_sell_stop,  # pyright: ignore[reportUnknownArgumentType]
    order_buy_stop,  # pyright: ignore[reportUnknownArgumentType]
]


@pytest.mark.parametrize("sample", VIOLATING_SAMPLES, ids=lambda sample: sample.__qualname__)
def test_every_violation_is_of_one_of_its_rules_parts(sample: Callable[..., object]):
    # Withheld violations included: the unresolved samples' annotation violations are among them.
    judged = _judge(sample)
    violations = [
        (rule, violation)
        for rule in _RULES
        if rule.applies(judged)
        for violation in rule.check(judged)
    ]

    assert violations
    for rule, violation in violations:
        assert violation.part in rule.parts, (rule.id, violation)
        assert (violation.parameter is not None) == (violation.part in PARAMETER_PARTS), violation
