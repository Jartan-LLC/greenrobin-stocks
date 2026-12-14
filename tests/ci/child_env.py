"""Which parent environment variables a child pytest run of the tests of `tests/ci/` drops.

A child run that inherited the parent run's coverage settings (pytest-cov's ``COV_CORE_*``,
coverage's ``COVERAGE_*``) would write coverage data into the checkout and count toward the
floor, and one that inherited ``PYTEST_ADDOPTS`` would take options meant for the parent.
"""

_COVERAGE_PREFIXES = ("COV_CORE_", "COVERAGE_")


def parent_only(name: str) -> bool:
    """Return whether a child pytest run must not inherit the environment variable ``name``."""
    return name.startswith(_COVERAGE_PREFIXES) or name == "PYTEST_ADDOPTS"
