"""No two fixture files hold the same bytes: a payload several packages answer with is kept once.

``identical_groups`` walks every file under a ``fixtures`` directory at any depth below a root,
skipping ``__pycache__``, and returns each group of two or more files whose bytes are equal. It
reads the filesystem, not git, so it runs from the sdist too. Over ``tests/`` it must find
nothing; over a sample written to ``tmp_path`` exactly what was planted. A payload several
packages share is one file in ``tests/fixtures/``, which ``tests/shared_fixtures.py``'s
``SHARED`` maps to the package paths that read it.
"""

import hashlib
from collections import defaultdict
from pathlib import Path

import pytest

from tests.shared_fixtures import SHARED, SHARED_DIR, TESTS

pytestmark = pytest.mark.unit


def identical_groups(root: Path) -> list[list[str]]:
    """Each group of fixture files below ``root`` holding equal bytes, as sorted relative paths."""
    by_digest: defaultdict[str, list[str]] = defaultdict(list)
    for path in root.rglob("*"):
        parts = path.relative_to(root).parts
        if not path.is_file() or "fixtures" not in parts[:-1] or "__pycache__" in parts:
            continue
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        by_digest[digest].append(path.relative_to(root).as_posix())
    return sorted(sorted(paths) for paths in by_digest.values() if len(paths) > 1)


def test_no_two_fixture_files_under_tests_hold_the_same_bytes():
    assert identical_groups(TESTS) == []


def plant(root: Path, relative: str, content: bytes) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def test_two_fixtures_directories_holding_equal_bytes_are_one_group(tmp_path: Path):
    plant(tmp_path, "one/fixtures/page.json", b'{"results": []}\n')
    plant(tmp_path, "two/fixtures/read/001.json", b'{"results": []}\n')

    assert identical_groups(tmp_path) == [["one/fixtures/page.json", "two/fixtures/read/001.json"]]


def test_files_that_differ_by_one_byte_are_no_group(tmp_path: Path):
    plant(tmp_path, "one/fixtures/page.json", b'{"results": [1]}\n')
    plant(tmp_path, "two/fixtures/page.json", b'{"results": [2]}\n')

    assert identical_groups(tmp_path) == []


def test_a_copy_outside_any_fixtures_directory_or_in_a_cache_is_no_group(tmp_path: Path):
    plant(tmp_path, "one/fixtures/page.json", b'{"results": []}\n')
    plant(tmp_path, "one/page.json", b'{"results": []}\n')
    plant(tmp_path, "one/fixtures/__pycache__/page.json", b'{"results": []}\n')

    assert identical_groups(tmp_path) == []


def test_each_shared_file_stands_for_two_package_paths_none_of_which_holds_a_copy():
    listed = [path for paths in SHARED.values() for path in paths]

    assert sorted(path.name for path in SHARED_DIR.iterdir()) == sorted(SHARED)
    assert all(len(paths) > 1 for paths in SHARED.values())
    assert len(set(listed)) == len(listed)
    assert [path for path in listed if (TESTS / path).exists()] == []
