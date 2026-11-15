# Contributing

## Setup

```bash
make install
```

`make install` installs the project's dependencies and the gate tools into `.venv`, and
wires the pre-commit hook; rerun it after dependencies change. Make targets find the
environment themselves; activate `.venv` only if you want `pytest` directly on your
shell's PATH.

Creating the dev container (`.devcontainer/`) runs `make install`, and the container has
Python 3.13 and uv.

Requires Python 3.13+ and [uv](https://docs.astral.sh/uv/getting-started/installation/).
`make lint` runs the [pre-commit](https://pre-commit.com/) hooks; some need
Docker (actionlint, lychee) and Node (markdownlint) — the devcontainer has both.
`make fix` applies ruff's safe fixes and formatting.

## Verify before opening a PR

```bash
make check
```

Runs CI's lint, typecheck, test, build and docs checks: the pre-commit hooks, pyright,
the unit suite, `uv build`, `twine check` and the Sphinx build of `docs/` (`make docs`).
It also runs the dependency audit, which is advisory. CI alone runs the tests on each
supported Python and builds the dev container when a change touches its inputs.

`make check` doesn't run the integration tests: they log in to a real Robinhood account,
so they run by hand (`make test-integration`), only when the maintainer asks. They read
their credentials from `.env`; copy [`.env.example`](.env.example) to start it.

## Conventions

- Commits follow [Conventional Commits](https://www.conventionalcommits.org/)
  (`feat:`, `fix:`, `docs:`, `refactor:`, `chore:`). So do PR titles, which a squash
  merge can use as the commit subject.
- A commit message says why the change was made; the diff already shows what changed.
- A PR description answers the [pull request template](.github/PULL_REQUEST_TEMPLATE.md)'s
  prompts.
- User-facing changes go in `CHANGELOG.md` under `## [Unreleased]`.
- `>>>` examples in docstrings run as tests, so keep them executable and their
  expected output exact — the suite fails when one drifts from the code.
- Report security issues privately via [SECURITY.md](.github/SECURITY.md), not a public issue.

## Maintaining

To cut a release, follow [RELEASING.md](RELEASING.md).
