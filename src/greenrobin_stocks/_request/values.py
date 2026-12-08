"""The types the request path's routines take and return."""

from collections.abc import Mapping
from typing import Literal, TypeAlias

# A decoded JSON value, with the standard library's number types.
JSONValue: TypeAlias = dict[str, "JSONValue"] | list["JSONValue"] | str | int | float | bool | None
Method: TypeAlias = Literal["GET", "POST", "PATCH", "DELETE"]
# Handed to httpx2 unchanged: a None value sends the key with no value.
QueryParams: TypeAlias = Mapping[str, str | int | float | bool | None]
FormData: TypeAlias = Mapping[str, str]
