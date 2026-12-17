"""The open-order window: its one constant, its bound, and the figures the option-order docstrings
state for it.

Each case is ``(now, bound, earliest, latest)``: ``earliest`` and ``latest`` are 366 and
365 calendar days before ``now`` in US Eastern Time, measured with a time-zone database
once and written here, so the test needs none. The instants straddle both daylight-saving
changes of 2023 and a leap day; the last is the harness clock's default.

A docstring states the window as "the last <days> days", optionally followed by "and <hours>
hours"; each such figure is checked against ``WINDOW_DAYS`` and the margin the bound adds. The
stock and option open-order reads state it in one identical sentence.
"""

import datetime
import inspect
import re
import sys
from pathlib import Path

import pytest

import greenrobin_stocks
from greenrobin_stocks import AsyncClient, Client
from greenrobin_stocks._core import AsyncCore, SyncCore
from greenrobin_stocks._option_orders import CLIENT_DOC, AsyncMethods, SyncMethods
from greenrobin_stocks._orders import window
from greenrobin_stocks._orders.window import WINDOW_DAYS, open_window_start
from tests.client.imports_support import imported
from tests.orders.window_support import WINDOW_CASES

pytestmark = pytest.mark.unit

PACKAGE = Path(greenrobin_stocks.__file__).parent
# A module-level constant set to an expression that holds 365, as a window length is written.
WINDOW_CONSTANT = re.compile(r"^[A-Z_]+: Final = .*365", re.MULTILINE)


def window_constants(package: Path) -> list[str]:
    """Return ``path:NAME`` for each window-length constant in the modules under ``package``."""
    return [
        f"{path.relative_to(package).as_posix()}:{match.group().split(':')[0]}"
        for path in sorted(package.rglob("*.py"))
        for match in WINDOW_CONSTANT.finditer(path.read_text(encoding="utf-8"))
    ]


def test_one_window_constant_is_defined_in_the_package_in_the_window_module():
    assert window_constants(PACKAGE) == ["_orders/window.py:WINDOW_DAYS"]
    assert WINDOW_DAYS == 365


def test_a_second_window_constant_is_reported(tmp_path: Path):
    (tmp_path / "copy.py").write_text("LOOKBACK_SECONDS: Final = 365 * 86_400\n", encoding="utf-8")
    (tmp_path / "other.py").write_text("PAGE_SIZE: Final = 100\n", encoding="utf-8")

    assert window_constants(tmp_path) == ["copy.py:LOOKBACK_SECONDS"]


def test_the_window_module_imports_only_the_standard_library():
    assert window.__file__ is not None
    modules = set(imported(Path(window.__file__)))

    assert modules
    assert {name for name in modules if name.split(".")[0] not in sys.stdlib_module_names} == set()


@pytest.mark.parametrize(("now", "bound", "earliest", "latest"), WINDOW_CASES)
def test_the_bound_is_exact_and_inside_the_eastern_band(
    now: int, bound: str, earliest: str, latest: str
):
    assert open_window_start(float(now)) == bound
    # Same-format UTC timestamps compare as text in time order.
    assert earliest <= bound <= latest


def test_a_fractional_now_gives_the_bound_of_its_second():
    assert open_window_start(1_700_000_000.999) == open_window_start(1_700_000_000.0)


FIGURE = re.compile(r"\blast (\d+) days(?: and (\d+) hours)?")
WHOLE_NOW = 1_700_000_000


def margin_seconds() -> int:
    """Return how far the bound lies before ``WINDOW_DAYS`` days back, for a whole ``now``."""
    bound = datetime.datetime.fromisoformat(open_window_start(float(WHOLE_NOW)))
    return WHOLE_NOW - int(bound.timestamp()) - WINDOW_DAYS * 86_400


def window_figures(doc: str) -> list[tuple[int, int | None]]:
    """Return each window figure in ``doc`` as ``(days, hours)``, ``hours`` ``None`` if unstated."""
    return [
        (int(days), int(hours) if hours else None)
        for days, hours in FIGURE.findall(" ".join(doc.split()))
    ]


def window_mismatches(doc: str) -> list[str]:
    """Return a description of each window figure in ``doc`` that the code doesn't compute."""
    mismatches: list[str] = []
    for days, hours in window_figures(doc):
        if days != WINDOW_DAYS:
            mismatches.append(f"{days} days stated, WINDOW_DAYS is {WINDOW_DAYS}")
        if hours is not None and hours * 3600 != margin_seconds():
            mismatches.append(f"{hours} hours stated, the bound adds {margin_seconds()} seconds")
    return mismatches


def slot_methods(methods: type, core: type) -> list[str]:
    """Return the public method names the option-order slot adds to a client."""
    return sorted(n for n in set(dir(methods)) - set(dir(core)) if not n.startswith("_"))


SLOT_DOCS = [
    *(
        pytest.param(inspect.getdoc(getattr(client, name)) or "", id=f"{client.__name__}.{name}")
        for client, methods, core in (
            (Client, SyncMethods, SyncCore),
            (AsyncClient, AsyncMethods, AsyncCore),
        )
        for name in slot_methods(methods, core)
    ),
    pytest.param(CLIENT_DOC, id="CLIENT_DOC"),
]


@pytest.mark.parametrize("doc", SLOT_DOCS)
def test_each_window_figure_matches_the_constant_and_the_bound(doc: str):
    assert window_mismatches(doc) == []


@pytest.mark.parametrize("client", [Client, AsyncClient])
def test_the_open_orders_docstring_states_the_window(client: type[Client | AsyncClient]):
    doc = inspect.getdoc(client.get_all_open_option_orders) or ""

    assert window_figures(doc)


# A sentence holding a window figure; the open-order docstrings' window sentences hold no other
# period.
WINDOW_SENTENCE = re.compile(r"[^.]*\blast \d+ days\b[^.]*\.")


def window_sentences(doc: str) -> list[str]:
    """Return each sentence of ``doc`` that states a window figure, its spacing collapsed."""
    return [match.strip() for match in WINDOW_SENTENCE.findall(" ".join(doc.split()))]


OPEN_ORDER_READS = [
    getattr(client, name)
    for client in (Client, AsyncClient)
    for name in ("get_all_open_stock_orders", "get_all_open_option_orders")
]


def test_both_open_order_reads_state_the_window_in_one_sentence():
    sentences = [window_sentences(inspect.getdoc(method) or "") for method in OPEN_ORDER_READS]

    assert all(len(found) == 1 for found in sentences), sentences
    assert len({found[0] for found in sentences}) == 1, sentences
    assert window_figures(sentences[0][0]) == [(WINDOW_DAYS, None)]


def test_a_window_sentence_is_found_across_lines_and_between_others():
    doc = "An order is open.\n    Only the orders in the last\n    365 days are read. It's old."

    assert window_sentences(doc) == ["Only the orders in the last 365 days are read."]


def test_a_day_figure_the_constant_doesnt_set_is_reported():
    doc = f"Orders updated in the last {WINDOW_DAYS + 1} days are read."

    assert window_mismatches(doc) == [
        f"{WINDOW_DAYS + 1} days stated, WINDOW_DAYS is {WINDOW_DAYS}"
    ]


def test_an_hour_figure_the_bound_doesnt_add_is_reported():
    hours = margin_seconds() // 3600 + 1
    doc = f"Orders updated in the last {WINDOW_DAYS} days and {hours} hours are read."

    assert window_mismatches(doc) == [
        f"{hours} hours stated, the bound adds {margin_seconds()} seconds"
    ]


def test_a_figure_without_hours_is_read():
    assert window_figures(f"the last {WINDOW_DAYS} days") == [(WINDOW_DAYS, None)]


def test_a_figure_wrapped_across_lines_is_read():
    doc = f"Orders updated in the last\n    {WINDOW_DAYS} days and\n    12 hours are read."

    assert window_figures(doc) == [(WINDOW_DAYS, 12)]
