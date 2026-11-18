"""Never-call entries of the core's methods; the core has no read method."""

from tests.integration.registry import Kind, NeverCall, ReadCase

CASES: tuple[ReadCase, ...] = ()

NEVER_CALL = (NeverCall("close", Kind.SESSION),)
