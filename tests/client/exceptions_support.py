"""The exceptions' round-trip cases, shared by the tests that pickle or copy an exception."""

import copy
import pickle

import pytest


def pickled(error: BaseException) -> BaseException:
    return pickle.loads(pickle.dumps(error))  # noqa: S301 -- loads only what it dumped


ROUND_TRIPS = [
    pytest.param(pickled, id="pickle"),
    pytest.param(copy.copy, id="copy"),
    pytest.param(copy.deepcopy, id="deepcopy"),
]
