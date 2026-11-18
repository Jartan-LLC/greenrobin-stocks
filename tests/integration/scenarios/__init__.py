"""Scenarios for offline runs of the live suite, one module per writer's run.

A scenario module, named by its dotted name to ``tests.integration.offline.run_offline``,
declares:

- ``PLANTED: tuple[str, ...]``: the synthetic values its answers, exceptions and output
  carry, none of which the run's output may hold;
- ``replies(http: HttpMock) -> None``: registers the mock's answers;
- optionally ``REGISTRY``: the ``Registry`` the run uses instead of the collected one;
- optionally ``client_source(http: HttpMock) -> Client``: logs in the run's client instead of
  the logged-in harness client, such as through the real live login.

A scenario module may also be passed as a plugin and define ``pytest_configure`` to replace
fields of the run configuration, after the offline plugin has set it. Each writer's modules
carry its own prefix.
"""
