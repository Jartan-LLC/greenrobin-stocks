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
the unit suite, `uv build`, `twine check` and the Sphinx build of `docs/` (`make docs`).
It also runs the dependency audit, which is advisory. `make test` fails when the unit
suite's total coverage is below the floor, `COVERAGE_FLOOR` in the `Makefile`.

CI runs the unit suite on the lowest and highest supported Python, and builds the dev
container when a change touches its inputs. `make test-versions` runs the unit suite,
coverage floor included, on each [supported Python](docs/support.md#python-versions); uv
fetches a version you don't have.

`make check` doesn't run the integration tests: they log in to a real Robinhood account.
A PR doesn't need them run; a maintainer runs them (`make test-integration`) when a change
calls for it. They log in only from the stored session, and stop when it can't be renewed.
To store one, copy [`.env.example`](.env.example) to `.env`, fill in the account's username
and password, and run `python -m tests.integration.setup_session` from the checkout root,
then approve the login in the Robinhood app, or enter the verification code it asks for.
`.gitignore` keeps `.env` out of commits. A run of `make test-integration` also renews the
stored session and rewrites its file.
`make drift-check` logs in from the same stored session and runs only the read cases, as a
read-only check of Robinhood's answers against the library's models; the run sheet's
[Drift check](tests/integration/final_gate_run_sheet.md#drift-check) section gives its
output and exit codes.

Don't run them, or the drift check, or any call that places, changes or cancels an order or
moves money, against a live account unless a maintainer asks you to: those calls act on the
account you log in to. Test such calls with the unit suite, which answers every request from
mocked Robinhood endpoints.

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
- `>>>` examples in docstrings run as tests, so keep them executable and their
  expected output exact — the suite fails when one drifts from the code.
- `_RULES` in `tests/convention.py` restates each rule
  [docs/api-convention.md](docs/api-convention.md) marks Checked. Marking a rule Checked or
  Review, retitling a Checked rule or changing the parts it constrains (the list after
  `constrains` on its Mark line) means adding, removing or updating its `_RULES` entry, which
  the suite checks; changing what the rule requires or its Applies to line means updating its
  check or `applies` predicate, which nothing checks.
- Tests and fixtures hold no real account data: make up every token, password, account
  number and ID, as `tests/conftest.py` does.
- Report security issues privately via [SECURITY.md](.github/SECURITY.md), not a public issue.

## Maintaining

To cut a release, follow [RELEASING.md](RELEASING.md).
