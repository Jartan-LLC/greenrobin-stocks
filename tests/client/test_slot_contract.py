"""The slot contract and the import forms are stated once, in ``greenrobin_stocks._core.seam``.

Every slot's docstring points there; no slot or sub-package ``__init__.py`` repeats the
contract's entries, and the phrases a repeated statement or a derived count would carry occur
only where the one statement keeps them.
"""

import ast
import re
from pathlib import Path
from types import ModuleType

import pytest

import greenrobin_stocks
from greenrobin_stocks._clients import SLOTS
from greenrobin_stocks._core import seam as core_seam

pytestmark = pytest.mark.unit

PACKAGE = Path(greenrobin_stocks.__file__).parent
SEAM_FILE = PACKAGE / "_core" / "seam.py"
SLOT_NAMES = ("SyncMethods", "AsyncMethods", "__all__", "construct", "CLIENT_DOC")
# A contract entry: a line opening with a dash, then a slot name in double backticks.
CONTRACT_ENTRY = re.compile(r"^\s*- ``(" + "|".join(map(re.escape, SLOT_NAMES)) + r")``")


def contract_entries(doc: str) -> list[str]:
    """The slot names ``doc`` opens a contract entry with, in order."""
    return [found[1] for line in doc.splitlines() if (found := CONTRACT_ENTRY.match(line))]


def slot_inits() -> list[Path]:
    """Every slot's ``__init__.py`` and its sub-packages'."""
    return sorted(
        path for slot in SLOTS for path in Path(str(slot.__file__)).parent.rglob("__init__.py")
    )


def module_doc(path: Path) -> str:
    return ast.get_docstring(ast.parse(path.read_text(encoding="utf-8"))) or ""


def source_files() -> list[Path]:
    return sorted(PACKAGE.rglob("*.py"))


@pytest.mark.parametrize("slot", SLOTS, ids=lambda slot: slot.__name__)
def test_every_slot_docstring_points_to_the_seam(slot: ModuleType):
    assert f"``{core_seam.__name__}``" in (slot.__doc__ or "")


def test_the_seam_opens_one_contract_entry_per_slot_name():
    assert contract_entries(core_seam.__doc__ or "") == list(SLOT_NAMES)


@pytest.mark.parametrize(
    "path", slot_inits(), ids=lambda path: str(path.parent.relative_to(PACKAGE))
)
def test_no_slot_or_sub_package_docstring_repeats_a_contract_entry(path: Path):
    assert contract_entries(module_doc(path)) == []


def test_the_re_export_form_is_explained_once_in_the_seam():
    holding = {
        path.relative_to(PACKAGE).as_posix(): count
        for path in source_files()
        if (count := path.read_text(encoding="utf-8").count("redundant alias"))
    }

    assert holding == {SEAM_FILE.relative_to(PACKAGE).as_posix(): 1}


@pytest.mark.parametrize("phrase", ["five names every slot", "three sub-packages"])
def test_no_source_file_states_a_derived_count_of_slot_parts(phrase: str):
    assert [
        path.relative_to(PACKAGE).as_posix()
        for path in source_files()
        if phrase in path.read_text(encoding="utf-8")
    ] == []
