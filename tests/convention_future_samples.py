"""Convention-checker samples under ``from __future__ import annotations``.

The future import applies to a whole module, so these samples have one of their own. Under it a
quoted annotation arrives quoted twice.
"""

from __future__ import annotations

from typing import Any


def get_name(symbol: str) -> "Any":  # noqa: UP037
    raise NotImplementedError


def get_quotes(input_symbols: list[str]) -> "list[int]":  # noqa: UP037
    raise NotImplementedError
