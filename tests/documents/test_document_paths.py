"""The file-name checks of the document downloads, through ``pdf_file``: a NUL character, a name
ending in a separator, and a last part that is ``.`` or ``..`` are refused; other dots pass.
"""

from pathlib import Path

import pytest

from greenrobin_stocks._documents._account_documents.files import pdf_file
from greenrobin_stocks._inputs import path_input

pytestmark = pytest.mark.unit


# Windows's separators, patched in so that the refusal of a name ending in a backslash runs
# on every platform.
def test_a_name_ending_in_a_windows_separator_raises(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(path_input, "_SEPARATORS", ("\\", "/"))

    with pytest.raises(ValueError, match=r"^name must end in a file name, not a separator$"):
        pdf_file("name", "2026\\")


# The same separators: a name whose last part, after a backslash, is "." names no file.
def test_a_name_ending_in_a_windows_dot_part_raises(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(path_input, "_SEPARATORS", ("\\", "/"))

    with pytest.raises(ValueError, match=r"^file_name must end in a file name: "):
        pdf_file("file_name", "x\\.")


# A NUL character can't be in a file name: refused naming the parameter, not the value


def test_a_pdf_name_holding_a_nul_raises_without_echoing_it():
    with pytest.raises(ValueError, match=r"^file_name must not hold a NUL character$") as raised:
        pdf_file("file_name", "x\0y")

    assert "x\0y" not in str(raised.value)


# A name whose last part is empty, "." or ".." names no file


NO_FILE_NAMES = [
    pytest.param(".", id="dot"),
    pytest.param("..", id="dot-dot"),
    pytest.param("a/..", id="folder-then-dot-dot"),
    pytest.param("x/.", id="folder-then-dot"),
    pytest.param("./x/.", id="dot-folder-then-dot"),
]


@pytest.mark.parametrize("name", NO_FILE_NAMES)
def test_a_pdf_name_ending_in_no_file_name_raises(name: str):
    with pytest.raises(ValueError, match=r"^file_name must end in a file name: "):
        pdf_file("file_name", name)


@pytest.mark.parametrize("name", ["...", "a..b", "x."], ids=["dots", "inner-dots", "dot-end"])
def test_a_name_with_dots_in_its_last_part_passes(name: str):
    assert pdf_file("file_name", name) == Path(f"{name}.pdf")
