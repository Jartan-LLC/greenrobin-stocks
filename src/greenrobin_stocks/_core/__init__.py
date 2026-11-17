"""The private core that ``Client`` and ``AsyncClient`` are built on.

It imports httpx2 and the standard library only, never an interim module.
"""

from greenrobin_stocks._core.headers import DEFAULT_HEADERS

__all__ = ["DEFAULT_HEADERS"]
