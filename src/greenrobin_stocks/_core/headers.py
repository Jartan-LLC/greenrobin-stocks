"""The headers the package sets on every request it sends to Robinhood."""

from collections.abc import Mapping
from types import MappingProxyType
from typing import Final

# 3.4.16's interim session headers, in their order; the interim session sends them too.
DEFAULT_HEADERS: Final[Mapping[str, str]] = MappingProxyType(
    {
        "Accept": "*/*",
        "Accept-Encoding": "gzip,deflate,br",
        "Accept-Language": "en-US,en;q=1",
        "Content-Type": "application/json",
        "X-Robinhood-API-Version": "1.431.4",
        "Origin": "https://robinhood.com",
        "Referer": "https://robinhood.com/",
        "Connection": "keep-alive",
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    }
)
