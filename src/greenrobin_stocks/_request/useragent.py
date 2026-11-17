"""The ``User-Agent`` every request carries: the product name and the installed version."""

from importlib.metadata import PackageNotFoundError, version
from typing import Final

PRODUCT: Final = "greenrobin-stocks"


def library_user_agent() -> str:
    """Return ``greenrobin-stocks/<version>``, from the installed distribution's metadata.

    Returns:
        The product name and version; the product name alone when the metadata is absent,
        as in a standalone build, since nothing else this module may read holds the version.
    """
    try:
        return f"{PRODUCT}/{version(PRODUCT)}"
    except PackageNotFoundError:
        return PRODUCT


# Read once, at import, so no routine reads a file.
USER_AGENT: Final = library_user_agent()
