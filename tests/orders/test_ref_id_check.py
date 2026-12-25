"""The ref_id check every order and bank-transfer method runs before its first request."""

import uuid

import pytest

from greenrobin_stocks._orders import ids

pytestmark = pytest.mark.unit

VALUE_MESSAGE = (
    "ref_id must be a UUID in lower case with hyphens, as str(uuid.uuid4()) writes it, not {!r}"
)
CANONICAL = "1b4e28ba-2fa1-41d2-883f-0016d3cca427"

NOT_STR = [
    pytest.param(1, "int", id="int"),
    pytest.param(b"1b4e28ba-2fa1-41d2-883f-0016d3cca427", "bytes", id="bytes"),
    pytest.param(uuid.UUID(CANONICAL), "UUID", id="uuid-object"),
    pytest.param(True, "bool", id="bool"),
]
REFUSED = [
    pytest.param("", id="empty"),
    pytest.param(CANONICAL.upper(), id="upper-case"),
    pytest.param(CANONICAL.replace("-", ""), id="no-hyphens"),
    pytest.param(f"{{{CANONICAL}}}", id="braces"),
    pytest.param(f"urn:uuid:{CANONICAL}", id="urn-prefix"),
    pytest.param(f" {CANONICAL} ", id="padded"),
    pytest.param(f"{CANONICAL}\n", id="trailing-newline"),
    pytest.param("not-a-uuid", id="not-a-uuid"),
]


def test_a_canonical_id_is_returned_as_the_same_object():
    value = str(uuid.uuid4())

    assert ids.check_ref_id(value) is value


def test_a_canonical_id_of_another_version_is_returned_unchanged():
    assert ids.check_ref_id(CANONICAL) == CANONICAL


def test_none_draws_a_fresh_lower_case_hyphenated_uuid4_each_call():
    first, second = ids.check_ref_id(None), ids.check_ref_id(None)

    assert first != second
    for drawn in (first, second):
        assert str(uuid.UUID(drawn)) == drawn
        assert uuid.UUID(drawn).version == 4


# The exact message holds the argument's name and the value's type name only.
@pytest.mark.parametrize(("value", "type_name"), NOT_STR)
def test_a_non_str_raises_a_type_error_naming_ref_id_and_its_type_not_its_value(
    value: object, type_name: str
):
    with pytest.raises(TypeError) as raised:
        ids.check_ref_id(value)

    assert str(raised.value) == f"ref_id must be a str or None, not {type_name}"


@pytest.mark.parametrize("value", REFUSED)
def test_a_refused_str_raises_the_one_value_error_naming_ref_id_and_showing_the_value(value: str):
    with pytest.raises(ValueError, match=r"^ref_id must be") as raised:
        ids.check_ref_id(value)

    assert str(raised.value) == VALUE_MESSAGE.format(value)


class _Masked(str):
    def __repr__(self) -> str:
        return "<masked>"


def test_a_refused_str_subclass_shows_its_plain_repr_not_its_own():
    with pytest.raises(ValueError, match=r"^ref_id must be") as raised:
        ids.check_ref_id(_Masked("not-a-uuid"))

    assert str(raised.value) == VALUE_MESSAGE.format("not-a-uuid")
