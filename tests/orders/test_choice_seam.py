"""The seam beside the shared choice check: ``check_choice``'s type rule and matching, no refusal.

Each read words its own ``ValueError``, so the seam returns ``None`` for a ``str`` that
matches nothing; the ``TypeError`` and the matching are ``check_choice``'s own.
"""

import pytest

from greenrobin_stocks._orders.choices import check_choice, match_choice

pytestmark = pytest.mark.unit

SIDES = ("buy", "sell")


class _AlwaysEqual(str):
    """A ``str`` whose own equality says it equals anything."""

    __slots__ = ()

    def __eq__(self, other: object) -> bool:
        return True

    def __hash__(self) -> int:
        return str.__hash__(self)


@pytest.mark.parametrize(
    ("value", "type_name"),
    [(1, "int"), (None, "NoneType"), (b"buy", "bytes"), (True, "bool")],
)
def test_a_value_that_isnt_a_str_raises_check_choices_type_error(
    value: object, type_name: str
) -> None:
    with pytest.raises(TypeError) as by_seam:
        match_choice(value, "side", SIDES)
    with pytest.raises(TypeError) as by_check:
        check_choice(value, "side", SIDES)

    assert str(by_seam.value) == f"side must be a str, not {type_name}"
    assert str(by_seam.value) == str(by_check.value)


def test_a_member_is_returned_as_the_member_not_the_value() -> None:
    accepted = ("quantity", "price")
    # A value built at run time, so it isn't the member object itself.
    value = "".join(["pri", "ce"])

    result = match_choice(value, "amount_in", accepted)

    assert result is accepted[1]


@pytest.mark.parametrize("value", ["BUY", " buy", "buy ", ""])
def test_a_str_matching_no_member_gives_none_not_value_error(value: str) -> None:
    assert match_choice(value, "side", SIDES) is None


def test_a_str_subclass_cant_match_by_its_own_equality() -> None:
    assert match_choice(_AlwaysEqual("dollars"), "amount_in", ("quantity", "price")) is None


def test_a_str_subclass_with_a_members_text_gives_the_member_as_a_plain_str() -> None:
    result = match_choice(_AlwaysEqual("sell"), "side", SIDES)

    assert type(result) is str
    assert result is SIDES[1]
