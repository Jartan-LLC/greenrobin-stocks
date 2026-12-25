# Contributing

## Setup

Without write access to the repository, fork it and clone your fork. Make your change on
a branch of the fork, then open a pull request against `main`.

Developing needs [uv](https://docs.astral.sh/uv/getting-started/installation/), which builds
`.venv` on the Python in `.python-version` and fetches it if you don't have it. Some
[pre-commit](https://pre-commit.com/) hooks also need Docker (actionlint, lychee) and Node
(markdownlint). The dev container (`.devcontainer/`) has all of them, and creating it runs
`make install`.

```bash
make install
```

`make install` installs the project's dependencies and the gate tools into `.venv`, and
wires the pre-commit hook; rerun it after dependencies change. Make targets find the
environment themselves; activate `.venv` only if you want `pytest` directly on your
shell's PATH. `make help` lists the targets, and `make fix` applies ruff's safe fixes and
formatting.

The Python versions the library supports are in the
[support contract](docs/support.md#python-versions).

## Verify before opening a PR

```bash
make check
```

Runs CI's lint, typecheck, test, build and docs checks: the pre-commit hooks, pyright,
the unit suite, the check of public signatures against the last release tag, two builds
compared byte for byte, `twine check` and the Sphinx build of `docs/` (`make docs`, which
builds the site into `docs/_build/html`). It also runs the dependency audit, which is
advisory. `make test` fails when the unit suite's total coverage is below `COVERAGE_FLOOR` in
the `Makefile`.

CI runs the unit suite on the lowest and highest supported Python, and enforces the coverage
floor on the highest only: on the lowest, measuring coverage doubles the suite's time. A
test that fails on either leg fails CI. `make test-versions` runs
it, coverage floor included, on each supported Python; uv fetches a version you don't have.

`make check` doesn't run the integration tests: they log in to a real Robinhood account. A PR
doesn't need them run; a maintainer runs them when a change calls for it.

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
  (`5.0.0` after `4.x`). CI's signature check catches only some of these breaks (the docstring
  of `tests/signature_check/rule.py` says which); set the version for every one. Of the
  exported classes' constructors, the signature check compares only those of `UnknownSymbol`,
  `NoPrice` and `UnknownContract`, which callers build for test doubles; those of the
  exceptions, models and streams are private
  ([N-7](docs/api-convention.md#n-7-public-names-are-the-exported-ones)). The signature
  check doesn't read model fields or other class attributes and doesn't compare types or
  behaviour, so judge a change to those yourself: a type-only change follows
  [Type-only changes](docs/support.md#type-only-changes), and a behaviour change is judged by
  its runtime effect.
- Docstrings are Google style and hold what a caller acts on:
  - The summary line says what the call does, or what the object is.
  - The body holds only what changes how a caller uses it: an order placed or money moved, a
    side effect such as a request sent or a file written, behaviour that would surprise a
    competent caller, and when to use the call rather than a sibling. A warning that an order or
    transfer may have gone through stays. Leave out the change history, comparisons with
    robin_stocks, request mechanics a caller doesn't act on, and a fact another docstring tells:
    point to it. When unsure whether a caller acts on a sentence, keep it.
  - `Args:` gives each argument's meaning and the values it accepts, not its type, which the
    signature shows, unless the annotation is wider than what the call accepts. What a type
    declares, such as a `TypedDict`'s keys or a `Literal`'s values, isn't listed again: name the
    type. A `**` argument typed with `Unpack` names its `TypedDict`.
  - `Returns:` or `Yields:` says what comes back, the empty case included. A property has none:
    its summary says what it is.
  - `Raises:` names every exception class the call raises, one line each saying when. A call's
    argument checks take one `TypeError` line and one `ValueError` line, naming the cases a
    caller would hit.
  - `Attributes:` lists every field with its meaning and any rule its type can't show, never the
    type, which the API reference prints beside it. A `TypedDict` whose keys are a model's
    fields repeats the model's entry for each, rather than pointing to it, so its page reads on
    its own, plus only the key's own rule. A model also names the keys it leaves only in `.raw`.
  - Each `AsyncClient` method's docstring equals its `Client` twin's, apart from what
    `tests/client/test_docstring_twins.py` allows to differ.
  - A module docstring says in a line or two what the module holds.
  - A `_`-named helper's docstring keeps only why it exists and its traps. An
    unexported routine named without `_` keeps short `Args:`, `Returns:` and `Raises:` sections.
- `>>>` examples in docstrings run as tests, so keep them executable and their
  expected output exact — the suite fails when one drifts from the code. An exported
  exception's or stream's example shows what a caller reads from it by catching it from a
  call on `rh`, never by building it. `rh` is a client the root `conftest.py` gives the
  example, answering with the replies scripted for its class in `tests/doctest_clients.py`:
  add or edit that class's entry there.
- `_RULES` in `tests/convention.py` has an entry for each rule
  [docs/api-convention.md](docs/api-convention.md) marks Checked:
  - When you mark a rule Checked or Review, retitle a Checked rule, or change the parts it
    constrains (the list after `constrains` on its Mark line), add, remove or update its
    `_RULES` entry. The suite checks this.
  - When you change what a Checked rule requires or its Applies to line, update its check or
    `applies` predicate. Nothing checks this.
- A docs page with Python examples keeps its text in `tests/examples/pages/`, and its file
  under `docs/` only includes it, because the sdist ships `tests/` and not `docs/`. Every
  Python block there and in `README.md` runs in the unit suite against the mocked replies
  in `tests/examples/replies/`, keyed by the name in its opening fence (the word after
  `python`); Python blocks in pages kept under `docs/` don't run.
- Tests and fixtures hold no real account data: make up every token, password, account
  number and ID, as `tests/conftest.py` does.
- Report security issues privately via [SECURITY.md](.github/SECURITY.md), not a public issue.

## Maintaining

To cut a release, follow [RELEASING.md](RELEASING.md).

The live tests (`make test-integration`) and the drift check (`make drift-check`) log in from a
stored session; the final-gate run sheet's
[Before you start](tests/integration/final_gate_run_sheet.md#before-you-start) says how to store
one and how to give the official Crypto Trading API cases their key file, and its
[Drift check](tests/integration/final_gate_run_sheet.md#drift-check) says how to read the drift
check.
