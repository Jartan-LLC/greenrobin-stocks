"""Turn a final response into an entry's result, or the request exception it calls for.

The rules, by final status:

- 200 to 299, empty body: ``None`` for a POST, PATCH or DELETE, ``b""`` for a document,
  and an unexpected answer for a GET.
- 200 to 299, a JSON body: the decoded value; a document's bytes, undecoded.
- 200 to 299, a body that isn't JSON: an unexpected answer, or ``None`` for a
  ``text/plain`` one when the entry opts in (``plain_text_ok``); a document's bytes.
- Any other status, a redirect left unfollowed included: refused.

"Empty" means no bytes at all; whitespace is a body that isn't JSON.
"""

import enum
import json
from typing import cast

import httpx2

from greenrobin_stocks._request.errors import RequestRefusedError, UnexpectedResponseError
from greenrobin_stocks._request.values import JSONValue


class _NotJSON(enum.Enum):
    NOT_JSON = enum.auto()


def _decoded(content: bytes) -> JSONValue | _NotJSON:
    try:
        return cast("JSONValue", json.loads(content))
    # Nesting too deep to decode raises RecursionError, which isn't a ValueError.
    except (ValueError, RecursionError):
        return _NotJSON.NOT_JSON


def response_body(response: httpx2.Response) -> object:
    """Return the body a request exception carries: decoded JSON, else the text, ``""`` if empty."""
    if not response.content:
        return ""
    value = _decoded(response.content)
    return response.text if value is _NotJSON.NOT_JSON else value


def _is_plain_text(response: httpx2.Response) -> bool:
    media_type = response.headers.get("Content-Type", "").partition(";")[0]
    return media_type.strip().lower() == "text/plain"


def _refuse_failure(response: httpx2.Response, *, method: str, url: str) -> None:
    if not response.is_success:
        raise RequestRefusedError(
            method=method, url=url, status=response.status_code, body=response_body(response)
        )


def json_result(
    response: httpx2.Response, *, method: str, url: str, empty_ok: bool, plain_text_ok: bool = False
) -> JSONValue | None:
    """Return the decoded body of a successful answer.

    Args:
        response: The final response.
        method: The request's method, for the message.
        url: The URL the routine asked for, for the message.
        empty_ok: An empty body gives ``None`` rather than an unexpected answer.
        plain_text_ok: A ``text/plain`` body that isn't JSON, an empty one included, gives
            ``None`` rather than an unexpected answer; a body of any other type that isn't
            JSON is still one.

    Returns:
        The decoded JSON value, or ``None`` for an empty body when ``empty_ok`` or a
        ``text/plain`` body that isn't JSON when ``plain_text_ok``.

    Raises:
        RequestRefusedError: The status is outside 200 to 299.
        UnexpectedResponseError: The body isn't JSON, unless it is ``text/plain`` and
            ``plain_text_ok`` is on.
    """
    _refuse_failure(response, method=method, url=url)
    if empty_ok and not response.content:
        return None
    value = _decoded(response.content)
    if value is _NotJSON.NOT_JSON:
        if plain_text_ok and _is_plain_text(response):
            return None
        raise UnexpectedResponseError(
            method=method,
            url=url,
            status=response.status_code,
            body=response_body(response),
            detail="body is not JSON",
        )
    return value


def document_result(response: httpx2.Response, *, method: str, url: str) -> bytes:
    """Return a successful answer's body, undecoded.

    Raises:
        RequestRefusedError: The status is outside 200 to 299.
    """
    _refuse_failure(response, method=method, url=url)
    return response.content
