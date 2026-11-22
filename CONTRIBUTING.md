# Contributing

## Setup

Without write access to the repository, fork it and clone your fork. Make your change on
a branch of the fork, then open a pull request against `main`.

```bash
make install
```

`make install` installs the project's dependencies and the gate tools into `.venv`, and
wires the pre-commit hook; rerun it after dependencies change. Make targets find the
environment themselves; activate `.venv` only if you want `pytest` directly on your
shell's PATH.

Creating the dev container (`.devcontainer/`) runs `make install`, and the container has
Python 3.13, uv and the GitHub CLI.

Developing needs [uv](https://docs.astral.sh/uv/getting-started/installation/), which builds
`.venv` on the Python in `.python-version` and fetches it if you don't have it; the Python
versions the library supports are in the [support contract](docs/support.md#python-versions).
`make lint` runs the [pre-commit](https://pre-commit.com/) hooks; some need
Docker (actionlint, lychee) and Node (markdownlint) — the devcontainer has both.
`make fix` applies ruff's safe fixes and formatting.

## Verify before opening a PR

```bash
make check
```

Runs CI's lint, typecheck, test, build and docs checks: the pre-commit hooks, pyright,
the unit suite, the check of public signatures against the last release tag, two builds
compared byte for byte, `twine check` and the Sphinx build of `docs/` (`make docs`, which
builds the site into `docs/_build/html`).
It also runs the dependency audit, which is advisory. `make test` fails when the unit
suite's total coverage is below the floor, `COVERAGE_FLOOR` in the `Makefile`.

CI runs the unit suite on the lowest and highest supported Python, and builds the dev
container when a change touches its inputs. `make test-versions` runs the unit suite,
coverage floor included, on each [supported Python](docs/support.md#python-versions); uv
fetches a version you don't have.

`make check` doesn't run the integration tests: they log in to a real Robinhood account.
A PR doesn't need them run; a maintainer runs them (`make test-integration`) when a change
calls for it, from a stored session: the run sheet's
[Before you start](tests/integration/final_gate_run_sheet.md#before-you-start) says how to
set one up. The official Crypto Trading API cases read the account only with a key file
saved beside the stored session (see
[Keys for the official Crypto Trading API](docs/authentication.md#keys-for-the-official-crypto-trading-api));
without one, they check only that Robinhood refuses made-up keys. `make drift-check`, a
read-only check of Robinhood's answers against the library's models, logs in from the same
session; see the run sheet's
[Drift check](tests/integration/final_gate_run_sheet.md#drift-check).

Don't run the integration tests, the drift check, the session setup
(`python -m tests.integration.setup_session`), or any call that places, changes or cancels an
order or moves money, against a live account unless a maintainer asks you to: those calls act
on the account you log in to. Test such calls with the unit suite, which answers every request
from mocked Robinhood endpoints.

## Conventions

- Commits follow [Conventional Commits](https://www.conventionalcommits.org/)
  (`feat:`, `fix:`, `docs:`, `refactor:`, `chore:`). So do PR titles, which a squash
  merge can use as the commit subject.
- A commit message says why the change was made; the diff already shows what changed.
- A PR description answers the [pull request template](.github/PULL_REQUEST_TEMPLATE.md)'s
  prompts.
- User-facing changes go in `CHANGELOG.md` under `## [Unreleased]`.
- Before renaming or removing a public name, follow the support contract's
  [deprecation rule](docs/support.md#deprecations).
- After a release, the pull request that first breaks a public name or signature, a model field
  or another public class attribute included, also sets `__version__` to the next major version
  (`5.0.0` after `4.x`). Without it, CI's signature check fails a break in an exported name,
  a method of `Client` or `AsyncClient`, or the constructor of an exported class that isn't a
  model; it doesn't see the others.
- `>>>` examples in docstrings run as tests, so keep them executable and their
  expected output exact — the suite fails when one drifts from the code.
- `_RULES` in `tests/convention.py` restates each rule
  [docs/api-convention.md](docs/api-convention.md) marks Checked. Marking a rule Checked or
  Review, retitling a Checked rule or changing the parts it constrains (the list after
  `constrains` on its Mark line) means adding, removing or updating its `_RULES` entry, which
  the suite checks; changing what the rule requires or its Applies to line means updating its
  check or `applies` predicate, which nothing checks.
- A docs page with Python examples keeps its text in `tests/examples/pages/`, and its file
  under `docs/` only includes it, because the sdist ships `tests/` and not `docs/`. Every
  Python block there and in `README.md` runs in the unit suite against the mocked replies
  in `tests/examples/replies/`, keyed by the block's number in its file; Python blocks in
  pages kept under `docs/` don't run.
- Tests and fixtures hold no real account data: make up every token, password, account
  number and ID, as `tests/conftest.py` does.
- Report security issues privately via [SECURITY.md](.github/SECURITY.md), not a public issue.

## Maintaining

To cut a release, follow [RELEASING.md](RELEASING.md).
