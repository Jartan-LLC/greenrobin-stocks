"""The historicals ``Interval`` alias and argument check: one definition, read from the slot root."""

import ast
from pathlib import Path
from types import ModuleType
from typing import cast

import pytest

import greenrobin_stocks
from greenrobin_stocks import _market_data
from greenrobin_stocks._crypto import reads as crypto_reads
from greenrobin_stocks._market_data._company import arguments, historicals
from greenrobin_stocks._options._positions import history

pytestmark = pytest.mark.unit

PACKAGE_DIR = Path(greenrobin_stocks.__file__).parent


def is_interval_alias(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.AnnAssign)
        and isinstance(node.target, ast.Name)
        and node.target.id == "Interval"
        and isinstance(node.annotation, ast.Name)
        and node.annotation.id == "TypeAlias"
    )


def interval_alias_assignments(root: Path = PACKAGE_DIR) -> list[Path]:
    return [
        path.relative_to(root)
        for path in sorted(root.rglob("*.py"))
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if is_interval_alias(node)
    ]


def names_imported_from_the_root(module: ModuleType) -> set[str]:
    tree = ast.parse(Path(cast("str", module.__file__)).read_text(encoding="utf-8"))
    return {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module == "greenrobin_stocks._market_data"
        for alias in node.names
    }


def test_the_root_holds_the_one_alias_list_and_check():
    assert _market_data.Interval is arguments.Interval
    assert _market_data.INTERVALS is arguments.INTERVALS
    assert _market_data.HistoricalsRule is arguments.HistoricalsRule
    assert _market_data.check_historicals_arguments is arguments.check_historicals_arguments


# typing caches equal ``Literal`` forms, so an identity test can't tell a copy of the alias from
# an import of it: the import statements are what show where each module reads the name.
def test_the_option_history_imports_the_alias_and_intervals_from_the_root():
    assert {"Interval", "INTERVALS"} <= names_imported_from_the_root(history)


def test_crypto_imports_the_check_from_the_root_and_defines_none():
    assert {"HistoricalsRule", "check_historicals_arguments"} <= names_imported_from_the_root(
        crypto_reads
    )
    assert crypto_reads.check_historicals_arguments is arguments.check_historicals_arguments
    assert not hasattr(crypto_reads, "check_historical_arguments")


def test_company_historicals_call_the_one_check():
    assert historicals.check_historicals_arguments is arguments.check_historicals_arguments


def test_the_source_holds_one_interval_alias():
    assert interval_alias_assignments() == [Path("_market_data/_company/arguments.py")]


def test_the_walk_finds_only_an_interval_alias(tmp_path: Path):
    (tmp_path / "copy.py").write_text('Interval: TypeAlias = Literal["day"]\n', encoding="utf-8")
    (tmp_path / "other.py").write_text("Interval = 1\nSpan: TypeAlias = int\n", encoding="utf-8")
    assert interval_alias_assignments(tmp_path) == [Path("copy.py")]


class _EqualToHour:
    def __eq__(self, other: object) -> bool:
        return other == "hour"

    __hash__ = object.__hash__


def test_the_crypto_rule_refuses_a_non_str_equal_to_a_listed_value():
    with pytest.raises(ValueError, match=r"^interval must be one of minute, .*; got <"):
        arguments.check_historicals_arguments(
            _EqualToHour(), "day", "regular", crypto_reads.HISTORICALS_RULE
        )
