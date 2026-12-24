"""Find the repository files the tests name, for `test_changes.py`.

That test checks that a change to any of these files runs the Python jobs, so a test that comes
to read a file ``ci/changes.py`` skips fails there.
"""

import ast
from pathlib import Path


def files_the_tests_name() -> list[str]:
    """Return the repository files the tests under ``tests/`` name, relative to the root.

    A test names a repository file as ``Path(__file__).parents[N]``, with or without
    ``.resolve()``, or as a module-level name bound to one, then the path's parts as string
    literals, each after a ``/``. A path built any other way, such as from a name another
    module defines or a part held in a variable, or a file a script under test reads,
    escapes this scan.
    """
    root = Path(__file__).resolve().parents[2]
    paths: set[str] = set()
    for test in (root / "tests").rglob("*.py"):
        tree = ast.parse(test.read_text(encoding="utf-8"))
        names = _module_level_paths(tree, test)
        for node in ast.walk(tree):
            if not isinstance(node, ast.expr):
                continue
            path = _repository_path(node, test, names)
            if path is not None and path.is_relative_to(root):
                paths.add(path.relative_to(root).as_posix())
    return sorted(paths)


def _module_level_paths(tree: ast.Module, test: Path) -> dict[str, Path]:
    """Return the repository paths ``test``'s module-level names are bound to, by name."""
    names: dict[str, Path] = {}
    for statement in tree.body:
        match statement:
            case (
                ast.Assign(targets=[ast.Name(id=name)], value=value)
                | ast.AnnAssign(target=ast.Name(id=name), value=ast.expr() as value)
            ):
                if (path := _repository_path(value, test, names)) is not None:
                    names[name] = path
            case _:
                pass
    return names


def _repository_path(node: ast.expr, test: Path, names: dict[str, Path]) -> Path | None:
    """Return the path ``node`` builds by joining literal parts to an `_anchor` or a ``names`` entry.

    Returns None when ``node`` is not built that way.
    """
    parts: list[str] = []
    while isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        match node.right:
            case ast.Constant(value=str(part)):
                parts.append(part)
            case _:
                return None
        node = node.left
    base = names.get(node.id) if isinstance(node, ast.Name) else _anchor(node, test)
    return None if base is None else base.joinpath(*reversed(parts))


def _anchor(node: ast.expr, test: Path) -> Path | None:
    """Return ``test``'s ``parents[N]`` if ``node`` is ``Path(__file__).parents[N]``, else None.

    ``Path(__file__).resolve().parents[N]`` counts too.
    """
    match node:
        case ast.Subscript(
            value=ast.Attribute(
                value=ast.Call(func=ast.Name(id="Path"), args=[ast.Name(id="__file__")])
                | ast.Call(
                    func=ast.Attribute(
                        value=ast.Call(func=ast.Name(id="Path"), args=[ast.Name(id="__file__")]),
                        attr="resolve",
                    ),
                    args=[],
                ),
                attr="parents",
            ),
            slice=ast.Constant(value=int(depth)),
        ):
            return test.resolve().parents[depth]
        case _:
            return None
