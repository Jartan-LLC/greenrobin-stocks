"""A replaced summariser, set by this module's own ``pytest_configure`` when loaded with ``-p``.

The passing case's line is the summariser's; the skipped and failing cases keep the run's
own lines, whatever the summariser.
"""

import dataclasses
from typing import Final, NoReturn

import pytest

from greenrobin_stocks import RequestRefusedError
from tests.conftest import HttpMock
from tests.integration.live_run import RUN_CONFIG
from tests.integration.registry import CaseContext, ReadCase, Registry

PLANTED_ITEM: Final = "item-Td4Wc"
PLANTED_BODY: Final = "body-Am8Ry"
PLANTED_MESSAGE: Final = "msg-Gz1Lo"
PLANTED: Final = (PLANTED_ITEM, PLANTED_BODY, PLANTED_MESSAGE)

PASSING_METHOD: Final = "get_summarised"
SKIPPED_METHOD: Final = "get_summarised_skipped"
FAILING_METHOD: Final = "get_summarised_failing"


class SummariserSkipError(Exception):
    """Raised by the case its ``skip_on`` skips."""


def summarised(method: str, _value: object) -> str:
    """The replaced summariser's line."""
    return f"{method}: summarised"


def _passing(_context: CaseContext) -> list[str]:
    return [PLANTED_ITEM]


def _skipped(_context: CaseContext) -> NoReturn:
    raise SummariserSkipError(PLANTED_MESSAGE)


def _failing(_context: CaseContext) -> NoReturn:
    raise RequestRefusedError(
        method="GET",
        url="https://api.robinhood.com/sample/",
        status=404,
        body={"detail": PLANTED_BODY},
        detail=PLANTED_MESSAGE,
    )


REGISTRY: Final = Registry(
    (
        ReadCase(PASSING_METHOD, _passing),
        ReadCase(SKIPPED_METHOD, _skipped, skip_on=(SummariserSkipError,)),
        ReadCase(FAILING_METHOD, _failing),
    ),
    (),
)


def replies(http: HttpMock) -> None:
    """Register nothing: no case sends a request."""


def pytest_configure(config: pytest.Config) -> None:
    """Replace the run's summariser, after the offline plugin set the configuration."""
    config.stash[RUN_CONFIG] = dataclasses.replace(config.stash[RUN_CONFIG], summariser=summarised)
