"""The default of a setting that tells "left out" from every value a caller can pass."""

from typing import Final, cast


class _Omitted:
    """Equal only to itself, as ``object`` is; its ``repr`` reads as a signature default."""

    __slots__ = ()

    def __repr__(self) -> str:
        return "<default>"


# Typed as the setting's type, so a signature reads ``timeout: float = <default>``.
OMITTED: Final[float] = cast("float", _Omitted())
