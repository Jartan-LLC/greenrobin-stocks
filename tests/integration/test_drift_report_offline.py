"""The drift report's field rules, read line, tally and exit, in-process on this test's models.

Every payload carries planted values in declared fields, in fields the model doesn't declare,
inside those undeclared objects and lists, and in mapping keys, so a line that quoted any
value, key of a mapping or nested undeclared key would hold one of them.
"""

from dataclasses import dataclass
from decimal import Decimal
from types import SimpleNamespace
from typing import cast

import pytest

from greenrobin_stocks._models.base import (
    Model,
    build,
    model_field,
    model_list_field,
    number_field,
    text_field,
)
from tests.integration.drift_plugin import SELECTION, DriftRecorder, read_method
from tests.integration.drift_report import (
    FAILED,
    NO_READ_EXIT,
    PASSED,
    SKIPPED,
    Comparison,
    Summariser,
    closing_line,
    compare,
    drift_line,
    final_outcome,
    run_exit,
)
from tests.integration.live_run import STOP_RETURNCODE
from tests.integration.report import result_line

pytestmark = pytest.mark.unit

PLANTED_TITLE = "ttl-Rw5Kd"
PLANTED_SIZE = "8124.0361"
PLANTED_TONE = "tone-Hy2Mb"
PLANTED_CODE = "code-Js8Fq"
PLANTED_INNER = "inr-Pv6Gt"
PLANTED_ITEM = "itm-Ne4Lx"
PLANTED_KEY = "key-Ud7Wc"
PLANTED_OTHER_KEY = "key-Ao3Zi"
PLANTED = (
    PLANTED_TITLE,
    PLANTED_SIZE,
    PLANTED_TONE,
    PLANTED_CODE,
    PLANTED_INNER,
    PLANTED_ITEM,
    PLANTED_KEY,
    PLANTED_OTHER_KEY,
)


class Shade(Model):
    tone: str | None = text_field()
    hue: str | None = text_field()


class Panel(Model):
    title: str | None = text_field()
    size: Decimal | None = number_field()
    shade: Shade | None = model_field(Shade)
    shades: list[Shade] | None = model_list_field(Shade)


class Badge(Model, keys={"badge_tone": "badgeTone"}):
    badge_tone: str | None = text_field()


class Sign(Model, keys={"sign_title": "signTitle", "sign_badge": "signBadge"}):
    sign_title: str | None = text_field()
    sign_badge: Badge | None = model_field(Badge)


@dataclass(frozen=True)
class Board:
    """A composite: a non-model dataclass holding models, as ``QuotedOption`` does."""

    panel: Panel
    shade: Shade
    note: str


def panel(**payload: object) -> Panel:
    return build(Panel, payload)


def shade(**payload: object) -> Shade:
    return build(Shade, payload)


def full_shade() -> dict[str, object]:
    return {"tone": PLANTED_TONE, "hue": PLANTED_TONE}


def full_panel(**extra: object) -> Panel:
    return panel(
        title=PLANTED_TITLE,
        size=PLANTED_SIZE,
        shade=full_shade(),
        shades=[full_shade()],
        **extra,
    )


def planted_in(text: str) -> list[str]:
    return [value for value in PLANTED if value in text]


def test_a_model_receiving_every_declared_field_and_nothing_else_has_no_drift() -> None:
    assert compare(full_panel()) == Comparison((), ())


def test_in_a_list_a_field_some_items_carry_is_received_and_one_none_carry_is_not() -> None:
    # GIVEN title in the first item only, size in none
    items = [
        panel(title=PLANTED_TITLE, shade=full_shade(), shades=[]),
        panel(shade=full_shade(), shades=[]),
    ]

    assert compare(items) == Comparison((), ("size",))


def test_in_a_list_a_field_one_item_carries_undeclared_is_listed() -> None:
    items = [full_panel(), full_panel(extra=PLANTED_CODE)]

    assert compare(items) == Comparison(("extra",), ())


def test_null_and_empty_string_are_received() -> None:
    value = panel(title=None, size="", shade={"tone": None, "hue": ""}, shades=[])

    assert compare(value) == Comparison((), ())


def test_nested_and_list_of_models_paths_have_no_index() -> None:
    # GIVEN an undeclared key in the nested shade and in the second list element only
    value = panel(
        title=PLANTED_TITLE,
        size=PLANTED_SIZE,
        shade={"tone": PLANTED_TONE, "gloss": PLANTED_CODE},
        shades=[{"tone": PLANTED_TONE}, {"hue": PLANTED_TONE, "sheen": PLANTED_CODE}],
    )

    # THEN shades' fields are compared across its elements: tone and hue each in one
    assert compare(value) == Comparison(("shade.gloss", "shades.sheen"), ("shade.hue",))


def test_an_undeclared_object_or_list_is_listed_once_and_not_entered() -> None:
    value = full_panel(
        promo={"code": PLANTED_CODE, "inner": {"deep": PLANTED_INNER}},
        tags=[{"item": PLANTED_ITEM}, PLANTED_ITEM],
    )

    comparison = compare(value)

    assert comparison == Comparison(("promo", "tags"), ())


def test_a_nested_field_not_received_is_listed_once_without_its_models_fields() -> None:
    value = panel(title=PLANTED_TITLE, size=PLANTED_SIZE)

    assert compare(value) == Comparison((), ("shade", "shades"))


def test_a_nested_field_received_as_null_or_empty_list_is_received_and_not_entered() -> None:
    value = panel(title=PLANTED_TITLE, size=PLANTED_SIZE, shade=None, shades=[])

    assert compare(value) == Comparison((), ())


def test_a_mapping_compares_its_values_models_at_the_top_never_its_keys() -> None:
    value = {
        PLANTED_KEY: shade(tone=PLANTED_TONE, mark=PLANTED_CODE),
        PLANTED_OTHER_KEY: [shade(tone=PLANTED_TONE)],
    }

    assert compare(value) == Comparison(("mark",), ("hue",))


def test_a_composite_names_its_fields_by_field_path() -> None:
    value = Board(
        panel=full_panel(memo=PLANTED_CODE),
        shade=shade(tone=PLANTED_TONE),
        note=PLANTED_ITEM,
    )

    assert compare(value) == Comparison(("panel.memo",), ("shade.hue",))


def test_a_class_at_two_paths_is_compared_at_each_path_apart() -> None:
    # GIVEN Shade under panel.shade with every field, and at shade without hue
    value = Board(panel=full_panel(), shade=shade(tone=PLANTED_TONE), note="")

    # THEN hue counts as received at panel.shade only
    assert compare(value) == Comparison((), ("shade.hue",))


def test_paths_are_sorted_and_listed_once() -> None:
    items = [
        full_panel(zeta=PLANTED_CODE, alpha=PLANTED_CODE),
        full_panel(alpha=PLANTED_CODE, mid=PLANTED_CODE),
    ]

    comparison = compare(items)

    assert comparison is not None
    assert comparison.not_declared == ("alpha", "mid", "zeta")


def test_a_keyed_models_received_keys_are_neither_not_declared_nor_not_received() -> None:
    value = build(Sign, {"signTitle": PLANTED_TITLE, "signBadge": {"badgeTone": PLANTED_TONE}})

    assert compare(value) == Comparison((), ())


def test_a_keyed_models_snake_case_duplicate_is_not_declared() -> None:
    # GIVEN both the declared camelCase key and a snake_case one named as the attribute
    value = build(
        Sign,
        {
            "signTitle": PLANTED_TITLE,
            "sign_title": PLANTED_TITLE,
            "signBadge": {"badgeTone": PLANTED_TONE, "badge_tone": PLANTED_TONE},
        },
    )

    assert compare(value) == Comparison(("signBadge.badge_tone", "sign_title"), ())


def test_a_keyed_models_paths_are_payload_key_paths() -> None:
    # GIVEN the attribute-named keys only: none of the declared keys is received
    value = build(Sign, {"sign_title": PLANTED_TITLE, "signBadge": {"badge_tone": PLANTED_TONE}})

    assert compare(value) == Comparison(
        ("signBadge.badge_tone", "sign_title"), ("signBadge.badgeTone", "signTitle")
    )


@pytest.mark.parametrize("value", [[], (), 3, {"k": 1}, "text", None, {}, [3, "x"]])
def test_an_answer_with_no_model_compares_to_none(value: object) -> None:
    assert compare(value) is None


def test_a_models_line_gives_one_item_and_both_lists() -> None:
    value = panel(title=PLANTED_TITLE, shade={"tone": PLANTED_TONE}, gloss=PLANTED_CODE)

    line = drift_line("get_panel", value)

    assert line.text == (
        "get_panel: 1 item; not declared 1: gloss; not received 3: shade.hue, shades, size"
    )
    assert line.lists_field


def test_a_lists_line_gives_its_item_count() -> None:
    line = drift_line("get_panels", [full_panel(), full_panel(), full_panel()])

    assert line.text == "get_panels: 3 items; not declared 0; not received 0"
    assert not line.lists_field


def test_a_tuples_line_gives_its_item_count() -> None:
    line = drift_line("get_panels", (full_panel(), full_panel(extra=PLANTED_CODE)))

    assert line.text == "get_panels: 2 items; not declared 1: extra; not received 0"


def test_a_mappings_line_gives_its_entry_count_and_no_key() -> None:
    value = {PLANTED_KEY: shade(tone=PLANTED_TONE), PLANTED_OTHER_KEY: [shade(hue=PLANTED_TONE)]}

    line = drift_line("get_shades_by_key", value)

    assert line.text == "get_shades_by_key: 2 entries; not declared 0; not received 0"
    assert planted_in(line.text) == []


def test_a_composites_line_gives_one_item() -> None:
    value = Board(panel=full_panel(), shade=shade(hue=PLANTED_TONE), note=PLANTED_ITEM)

    line = drift_line("get_board", value)

    assert line.text == "get_board: 1 item; not declared 0; not received 1: shade.tone"


@pytest.mark.parametrize("value", [[], 3, {"k": 1}, "text"])
def test_an_answer_with_no_model_gives_exactly_result_lines_text(value: object) -> None:
    line = drift_line("get_other", value)

    assert line.text == result_line("get_other", value)
    assert not line.lists_field


def test_no_line_holds_a_planted_value() -> None:
    answers: list[object] = [
        full_panel(promo={"code": PLANTED_CODE, "inner": {"deep": PLANTED_INNER}}),
        [full_panel(tags=[PLANTED_ITEM]), panel(title=PLANTED_TITLE)],
        {PLANTED_KEY: full_panel(), PLANTED_OTHER_KEY: [shade(tone=PLANTED_TONE)]},
        Board(panel=full_panel(), shade=shade(tone=PLANTED_TONE), note=PLANTED_ITEM),
        [PLANTED_ITEM],
        {PLANTED_KEY: PLANTED_ITEM},
    ]

    lines = [drift_line("get_planted", answer).text for answer in answers]

    assert [line for line in lines if planted_in(line)] == []


def test_the_summariser_returns_the_line_and_records_methods_listing_a_field() -> None:
    summariser = Summariser()

    listing = summariser("get_listing", panel(title=PLANTED_TITLE))
    clean = summariser("get_clean", full_panel())
    other = summariser("get_other", [])

    assert listing == drift_line("get_listing", panel(title=PLANTED_TITLE)).text
    assert clean == "get_clean: 1 item; not declared 0; not received 0"
    assert other == "get_other: 0 items"
    assert summariser.listed == {"get_listing"}


@pytest.mark.parametrize(
    ("previous", "report_outcome", "when", "expected"),
    [
        (None, PASSED, "setup", None),
        (None, PASSED, "call", PASSED),
        (PASSED, PASSED, "teardown", PASSED),
        (None, SKIPPED, "setup", SKIPPED),
        (None, SKIPPED, "call", SKIPPED),
        (None, FAILED, "setup", FAILED),
        (PASSED, FAILED, "teardown", FAILED),
        (SKIPPED, FAILED, "teardown", FAILED),
        (SKIPPED, PASSED, "teardown", SKIPPED),
        (FAILED, PASSED, "teardown", FAILED),
        (FAILED, SKIPPED, "teardown", FAILED),
    ],
)
def test_final_outcome_failed_beats_skipped_beats_a_passing_call(
    previous: str | None, report_outcome: str, when: str, expected: str | None
) -> None:
    assert final_outcome(previous, report_outcome, when) == expected


def test_the_closing_line_counts_outcomes_and_passed_reads_listing_a_field() -> None:
    outcomes = {
        "get_a": PASSED,
        "get_b": PASSED,
        "get_c": PASSED,
        "get_d": SKIPPED,
        "get_e": FAILED,
        "get_f": FAILED,
    }
    # get_e listed a field on an earlier answer but failed: it isn't a passed read.
    listed = {"get_a", "get_c", "get_e"}

    assert closing_line(outcomes, listed) == (
        "drift-check: 3 passed, 1 skipped, 2 failed; 2 with fields listed"
    )


def test_the_closing_line_of_a_run_with_no_read() -> None:
    assert closing_line({}, set()) == (
        "drift-check: 0 passed, 0 skipped, 0 failed; 0 with fields listed"
    )


@pytest.mark.parametrize(
    ("status", "read_ran", "expected"),
    [
        (0, True, 0),
        (0, False, NO_READ_EXIT),
        (1, False, 1),
        (1, True, 1),
        (int(STOP_RETURNCODE), True, int(STOP_RETURNCODE)),
        (int(STOP_RETURNCODE), False, int(STOP_RETURNCODE)),
    ],
    ids=["read-ran", "no-read-ran", "failure-no-read", "failure", "stop-kept", "stop-no-read"],
)
def test_run_exit_keeps_a_non_zero_status_and_fails_a_run_with_no_read(
    status: int, read_ran: bool, expected: int
) -> None:
    assert run_exit(status, read_ran) == expected


def test_no_read_exit_is_non_zero() -> None:
    assert NO_READ_EXIT != 0


@pytest.mark.parametrize(
    ("nodeid", "expected"),
    [
        (f"{SELECTION}[get_panel]", "get_panel"),
        (f"{SELECTION}[NOTSET]", None),
        (f"{SELECTION}[get_unregistered]", None),
        ("tests/integration/test_live.py::test_refresh", None),
        ("tests/integration/test_live.py::test_uncovered", None),
        (f"{SELECTION}", None),
        ("tests/other.py::test_read[get_panel]", None),
    ],
)
def test_read_method_names_only_a_registered_read_item(nodeid: str, expected: str | None) -> None:
    assert read_method(nodeid, frozenset({"get_panel", "get_board"})) == expected


class NoTerminal:
    def get_plugin(self, _name: str) -> None:
        return None


def finish(recorder: DriftRecorder, status: int) -> int:
    session = SimpleNamespace(config=SimpleNamespace(pluginmanager=NoTerminal()), exitstatus=status)
    recorder.pytest_sessionfinish(cast("pytest.Session", session), status)
    return cast("int", session.exitstatus)


def log(recorder: DriftRecorder, nodeid: str, outcome: str, when: str) -> None:
    report = SimpleNamespace(nodeid=nodeid, outcome=outcome, when=when)
    recorder.pytest_runtest_logreport(cast("pytest.TestReport", report))


def test_the_recorder_folds_each_read_items_phases_and_ignores_other_items() -> None:
    recorder = DriftRecorder(frozenset({"get_panel", "get_board"}))

    for when in ("setup", "call", "teardown"):
        log(recorder, f"{SELECTION}[get_panel]", PASSED, when)
    log(recorder, f"{SELECTION}[get_board]", PASSED, "setup")
    log(recorder, f"{SELECTION}[get_board]", SKIPPED, "call")
    log(recorder, "tests/integration/test_live.py::test_refresh", FAILED, "call")
    log(recorder, f"{SELECTION}[NOTSET]", SKIPPED, "setup")

    assert recorder.outcomes == {"get_panel": PASSED, "get_board": SKIPPED}


def test_a_read_whose_setup_alone_reported_is_not_counted() -> None:
    recorder = DriftRecorder(frozenset({"get_panel"}))

    log(recorder, f"{SELECTION}[get_panel]", PASSED, "setup")

    assert recorder.outcomes == {}


def test_the_recorder_sets_a_non_zero_exit_when_no_read_ran() -> None:
    assert finish(DriftRecorder(frozenset({"get_panel"})), 0) == NO_READ_EXIT


def test_the_recorder_keeps_exit_0_once_a_read_ran_and_a_non_zero_status_always() -> None:
    recorder = DriftRecorder(frozenset({"get_panel"}))
    log(recorder, f"{SELECTION}[get_panel]", SKIPPED, "setup")

    assert finish(recorder, 0) == 0
    assert finish(recorder, 1) == 1
    assert finish(DriftRecorder(frozenset()), int(STOP_RETURNCODE)) == int(STOP_RETURNCODE)
