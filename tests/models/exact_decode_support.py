"""A walker over a decoded payload, for the tests that check numbers decode exactly."""

from collections.abc import Iterator


def leaves(value: object) -> Iterator[object]:
    """Every leaf of a decoded JSON value."""
    pending = [value]
    while pending:
        item = pending.pop()
        if isinstance(item, dict):
            pending.extend(item.values())  # pyright: ignore[reportUnknownArgumentType, reportUnknownMemberType]
        elif isinstance(item, list):
            pending.extend(item)  # pyright: ignore[reportUnknownArgumentType]
        else:
            yield item
