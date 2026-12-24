# Scaffold

greenrobin-stocks follows [scaffold](https://github.com/Jartan-LLC/scaffold), a GitHub
template repository: it was ported from scaffold area by area rather than created with
*Use this template*. This page covers the parts that came from scaffold and how to
pull in later scaffold changes.

## CI

`ci.yml`'s `check` job passes when every job in its `needs` list passed or was skipped. A
job joins or leaves that gate through two entries in `check`, `needs` and the `results`
array, so a job you add goes in both. A step added to an existing job, such as
another step in `python`, needs no `check` change.

| Job | Runs | When |
|---|---|---|
| `lint` | the pre-commit hooks in `.pre-commit-config.yaml` on every file, as `make lint` does | every change |
| `python` | pyright, the package build and checks, and pip-audit, which is advisory: its failure adds a warning annotation naming pip-audit to the `python` check without failing the job | unless `changes` skips it |
| `test` | `make test`, the unit suite with docstring examples, on the lowest and highest supported Python; only the highest measures coverage and enforces the floor | unless `changes` skips it |
| `docs` | the Sphinx build of the docs site, warnings as errors, as `make docs` does | every change |
| `devcontainer` | the dev container build, then `.devcontainer/verify.sh` in it, which lists its checks | a change to its build inputs, and scheduled and manual runs |
| `wider` | the unit suite on macOS and Windows, and with the lowest allowed runtime dependencies | a manual run with `wider_legs` on |

Only the highest `test` leg installs the docs group, whose Python is set by its own
`requires-python` under `[tool.uv.dependency-groups]` in `pyproject.toml`, so the tests that
build pages with Sphinx skip on the lowest leg. The versions between run only locally, through
`make test-versions`. No CI job runs the integration tests: they log in to a real Robinhood
account.

The `changes` job skips `python` and `test` when every changed file is
`.pre-commit-config.yaml` or under `.claude/`. Any other change runs them, Markdown,
`docs/` and `.github/` included, because the unit tests read those files. If a Python job
comes to read a skipped file, narrow `_PYTHON_SKIPS` in `ci/changes.py` so it no longer
matches that file. `tests/ci/test_changes.py` fails when a test names a skipped file in one
of the forms `files_the_tests_name` in `tests/ci/named_files.py` lists. A path built any other
way escapes that check.

The `devcontainer` job's build inputs are listed in `_DEVCONTAINER_INPUTS` in `ci/changes.py`.
`pyproject.toml` and `uv.lock` are not among them; `ci/requirements.txt` is, because
`post-create.sh` reads uv's pin from it. A `pyproject.toml` or `uv.lock` change that breaks
only the dev container build therefore shows at the weekly run, not on its PR.

The `wider` job runs macOS and Windows on the highest supported Python and the lowest
dependencies on the lowest, without the coverage floor or the docs group, so the tests that
build pages with Sphinx skip there too. It runs only when asked for because it costs more
minutes than the other jobs, macOS above all. It stays out of `check`'s `needs`, so asking for
the wider legs never changes a run's `check` result. `RELEASING.md`'s Cut a release, in the
step that waits for CI, asks for the wider legs on each commit to tag, and requires the `lowest`
leg to pass.

These workflows run outside the `check` gate:

- `dependency-audit.yml` runs pip-audit weekly on the environment the `python` job
  installs. Findings open or update one tracking issue, and a clean run closes it.
- `external-link-check.yml` checks the links in Markdown files weekly with lychee, with
  exemptions in `.lycheeignore`. Broken links open or update one tracking issue, and a
  clean run closes it.
- `scorecard.yml` runs the OpenSSF Scorecard on pushes to `main`, weekly and when branch
  protection changes, and publishes the score the README badge shows. It skips the analysis
  while the repository is private.
- `pages.yml` builds the docs site from the highest full-release `v*` tag and deploys it to
  GitHub Pages, on a `v*` tag push or a manual run, never from `main`. The build installs the
  locked docs toolchain and not the package, so no build backend runs. A docs-only fix
  reaches the site with the next release tag. It skips both while the repository is private.
- `dependabot-automerge.yml` approves each Dependabot PR for a minor or patch update and
  turns on GitHub's auto-merge for it, as a squash merge. The step fails while Settings >
  Actions > General > Allow GitHub Actions to create and approve pull requests is off, or
  the repository's settings disallow auto-merge; the PR then waits for a manual merge.

A private repository pays for Actions minutes, and GitHub bills each job as at least one
minute. Two levers cut those minutes:

- Each Dependabot PR runs CI. In each `updates` entry of `.github/dependabot.yml` whose
  PRs should batch a month of updates instead of a week, set `interval: "monthly"` and
  remove `day: "monday"`, which applies to weekly schedules.
- CI runs on a pushed branch other than `main` only through a PR into `main`, and each
  push to a PR cancels the run before it, which still bills the minutes it used. A
  review needs no PR, so finish review rounds on the pushed branch before opening the PR.

## Publishing

A `v*` tag runs both workflows below and `pages.yml`, and a manual run starts
`publish-pypi.yml`. `pages.yml` deploys the docs site from the highest full-release `v*` tag,
so a pre-release or lower tag deploys the highest full release's site again.
`RELEASING.md`, at the repository root, says how to cut a release and rehearse one.

`publish-pypi.yml` publishes the wheel and sdist by trusted publishing, with no stored
credential:

- A `v*` tag publishes to PyPI, from the `pypi` environment. A manual run publishes to
  TestPyPI, from the `testpypi` environment, never to PyPI.
- Its `build` job builds, checks and smoke-installs the files, and on a tag fails unless the
  tag matches `__version__` in `src/greenrobin_stocks/__init__.py`. It holds no publishing
  permission. The build installs only the hash-pinned packages in
  `ci/build-requirements.txt`, whose header says how to keep them in step with
  `pyproject.toml`'s `[build-system] requires`. Dependabot bumps the build packages in
  `pyproject.toml` only, in one PR of their own, which fails CI until someone pushes the
  regenerated `ci/build-requirements.txt` to it.
- The upload jobs, `publish-pypi` and `publish-testpypi`, only sign the files' PEP 740
  attestations, each with its own identity, and upload the files with them.

`release.yml` creates the tag's GitHub Release:

- A read-only job waits up to 45 minutes for the tag's `publish-pypi.yml` run and checks the
  wheel and sdist that run uploaded with `ci/dist_shape.py`, the check the `build` job runs.
  The job that creates the Release runs no repository code and attaches those two files. A tag
  whose publish didn't succeed within that wait gets no Release.
- The notes are the tag's `CHANGELOG.md` section (`## [1.2.0]` for `v1.2.0`) with its
  hard-wrapped lines joined. When there is no `CHANGELOG.md`, or that section is missing,
  empty or holds only HTML comments, they are GitHub's generated notes, with a warning in the
  run.
- A PEP 440 or SemVer pre-release tag (`v1.2.0rc1`, `v1.2.0-rc.1`) makes a pre-release. A full
  release becomes Latest only when no full release has a higher version.
- Runs go one at a time, in push order: a tag's run waits until the previous tag's run
  finishes.
- A re-run does nothing once the tag's Release is published. A run cancelled while it uploaded
  the files leaves a draft Release, which a re-run deletes and creates again.

The sdist ships these `docs/` files, which its own test suite reads:

- `docs/api-convention.md`

`pyproject.toml`'s `[tool.hatch.build.targets.sdist]` `include` names the same files, and
`tests/ci/test_sdist_docs.py` fails when a file that suite reads is missing from either. A
change that makes the suite read another `docs/` file adds it to both.

## Syncing template updates

`.scaffold-sync` holds the newest scaffold commit this repository has ported or skipped.
List the scaffold commits after it:

```bash
git remote add upstream https://github.com/Jartan-LLC/scaffold.git  # once per clone
git fetch upstream
git log --oneline --reverse "$(cat .scaffold-sync)"..upstream/main  # not yet dealt with, oldest first
```

Oldest first, port each commit you want, and skip the others by leaving them out:

```bash
git cherry-pick -n <sha>   # stages the commit's change without committing it
```

- `cherry-pick` merges three ways, across the unrelated histories of scaffold and this
  repository. Resolve each conflict before the next pick, then adapt the change to this project.
  Where scaffold's side of a conflict holds a `TODO(/onboard)` marker or a placeholder, keep
  this project's side.
- A file this project deleted comes up as a `modify/delete` conflict. `git rm <path>` keeps it
  deleted, and the rest of the commit applies.
- Pick one commit at a time. A range (`A..B`) stops at its first conflict and won't continue
  over the staged result.
- `-n` makes no commit, so scaffold's subjects, and the `(#NNN)` numbers in them, which name
  scaffold's issues, stay out of this project's history.
- Scaffold's `main` is linear, so every commit picks without `-m`.

Then record the newest commit you ported or skipped, and commit `.scaffold-sync` with the
port, so the file always matches what the repository contains:

```bash
git rev-parse <sha> > .scaffold-sync
```

Open a PR, so CI runs before the changes land.
