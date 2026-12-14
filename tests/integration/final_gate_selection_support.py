"""A scripted git, for the final-gate tests that check what changed since the passing tag."""

from collections.abc import Sequence

SRC = "src/greenrobin_stocks"


class ScriptedGit:
    """A git whose changes since the passing tag are one file, ``changed``; it records calls."""

    HEAD = "c0ffee" * 6 + "abcd"

    def __init__(self, changed: str = f"{SRC}/_stock_orders/s.py") -> None:
        self.changed = changed
        self.calls: list[tuple[str, ...]] = []

    def __call__(self, arguments: Sequence[str]) -> str | None:
        self.calls.append(tuple(arguments))
        match arguments[0]:
            case "rev-parse":
                return f"{self.HEAD}\n"
            case "diff":
                return f"{self.changed}\n"
            case "ls-files" | "status" | "tag":
                return ""
            case _:
                return None
