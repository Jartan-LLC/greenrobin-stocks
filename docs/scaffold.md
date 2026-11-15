# Scaffold

greenrobin-stocks follows [scaffold](https://github.com/Jartan-LLC/scaffold), a GitHub
template repository: it was ported from scaffold area by area rather than created with
*Use this template*. This page covers the parts that came from scaffold and how to
pull in later scaffold changes.

## Liza

The dev container installs neither Liza nor Claude Code. To use them in it, declare the
enchantments Features `ghcr.io/jartan-llc/enchantments/claude-code:1`,
`ghcr.io/jartan-llc/enchantments/liza:1` and
`ghcr.io/jartan-llc/enchantments/liza-toolchain:1` in VS Code's
`dev.containers.defaultFeatures` user setting, as enchantments'
[Declaring a Feature](https://github.com/Jartan-LLC/enchantments#declaring-a-feature)
describes. Declare `liza` and `liza-toolchain` the same way, or `liza toolchain configure`
fails after a Liza release. `liza` then activates Liza in each clone when the container is
created, and `liza-toolchain` adds its agent tools
([liza](https://github.com/Jartan-LLC/enchantments/blob/main/src/liza/README.md),
[liza-toolchain](https://github.com/Jartan-LLC/enchantments/blob/main/src/liza-toolchain/README.md)).
To undo activation in a clone, run `liza-deactivate`; the next container create activates
it again.

`AGENTS.md` holds the instructions for every coding agent, and `CLAUDE.md` imports it for
Claude Code. `AGENTS.md` in turn imports `GUARDRAILS.md`, the project rules in Liza's
tiers. Agents write plans and scratch files to `.claude/workspace/`, which git ignores
apart from its `.gitkeep`. `.gitignore` also keeps Liza's local files out of git: its
runtime state (`.liza/`, `.worktrees/`, `.adversarial/`), the local contract link
`CLAUDE.local.md`, the provider key files and the indexes its git hooks regenerate after
each commit.

Each Claude session selects its mode at start; start a new session to switch.

| Mode | For | Start it |
|---|---|---|
| Pairing | everyday work; you approve each step | open Claude in an activated clone |
| Adversarial Pairing | one high-stakes change, reviewed by separate sessions | see below |
| Multi-agent | a goal large enough to decompose and run unattended | see below |

**Adversarial Pairing.** Open one Claude session per role and keep the pairing's
blackboard and worktree in `.adversarial/`, because a multi-agent init deletes `.liza/` and `.worktrees/`:

```text
/adversarial-pairing doer .adversarial/<name>.md
/adversarial-pairing reviewer-1 .adversarial/<name>.md
```

When the doer asks where to create its worktree, answer `.adversarial/worktrees/<name>`.
In that worktree, the doer runs `uv venv` and `make install` before its first `make check`,
so the checks run against the worktree's own code rather than the main checkout's install.

**Multi-agent.** Commit a goal document first, then:

```bash
liza init "<goal>" --spec specs/<goal>.md --post-worktree-cmd "uv venv -q --allow-existing && make install"
liza tui
```

`--post-worktree-cmd` gives each task worktree its own `.venv`, which every `make` target
there uses, and runs `make install` in it. That install skips the git hook: Liza sets the
worktree's `core.hooksPath`, and `pre-commit install` refuses to run with it set. Liza's
[Getting Started](https://github.com/liza-mas/liza/blob/main/GETTING_STARTED.md) covers
the rest of the run: checkpoints, the operator session, logs.

## CI

`ci.yml`'s `check` job passes when every job in its `needs` list passed or was skipped. A
job joins or leaves that gate through two entries in `check`, `needs` and the `results`
array, so a job you add goes in both. A step added to an existing job, such as
another step in `python`, needs no `check` change.

The `lint` job runs the pre-commit hooks in `.pre-commit-config.yaml` on every file, as
`make lint` does.

The `python` job runs pyright, builds and checks the package, and runs pip-audit, which is
advisory: its failure doesn't fail the job, and adds a warning annotation naming pip-audit
to the `python` check.

The `test` job runs the unit suite, docstring examples included, on Python 3.13 and 3.14.
No CI job runs the integration tests: they log in to a real Robinhood account.

The `docs` job builds the docs site with Sphinx, warnings as errors, as `make docs` does.
It runs on every change: the `changes` job below never skips it.

The `changes` job skips `python` and `test` when every changed file is Markdown,
`.pre-commit-config.yaml`, or under `docs/`, `.claude/` or `.github/`. A change to
`README.md`, `.github/workflows/ci.yml` or anything under `src/` or `tests/` always runs
them. If a Python job comes to use a file in a skipped path, such as a local action under
`.github/actions/`, add it to `_PYTHON_READS` in `ci/changes.py`.

The `devcontainer` job builds the dev container and runs `.devcontainer/verify.sh` in it,
which lists its checks. It runs only when a change touches one of the container's build
inputs, which `_DEVCONTAINER_INPUTS` in `ci/changes.py` lists. `pyproject.toml` and
`uv.lock` are not among them; `ci/requirements.txt` is, because `post-create.sh` reads
uv's pin from it. Scheduled and manual runs run every job, so a `pyproject.toml` or
`uv.lock` change that breaks only the dev container build shows at the weekly run, not on
its PR.

These workflows run outside the `check` gate:

- `dependency-audit.yml` runs pip-audit weekly on the environment the `python` job
  installs. Findings open or update one tracking issue, and a clean run closes it.
- `external-link-check.yml` checks the links in Markdown files weekly with lychee, with
  exemptions in `.lycheeignore`. Broken links open or update one tracking issue, and a
  clean run closes it.
- `scorecard.yml` runs the OpenSSF Scorecard on pushes to `main`, weekly and when branch
  protection changes, and publishes the score the README badge shows. It skips the analysis
  while the repository is private.
- `dependabot-automerge.yml` approves each Dependabot PR for a minor or patch update and
  turns on GitHub's auto-merge for it, as a squash merge. The auto-merge step fails while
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

A `v*` tag runs these workflows; `RELEASING.md`, at the repository root, says how to cut one:

| Workflow | Publishes |
|---|---|
| `release.yml` | a GitHub Release whose notes are the tag's `CHANGELOG.md` section (`## [1.2.0]` for `v1.2.0`) with its hard-wrapped lines joined, or GitHub's generated notes, with a warning in the run, when there is no `CHANGELOG.md` or that section is missing, empty or holds only HTML comments. A PEP 440 or SemVer pre-release tag (`v1.2.0rc1`, `v1.2.0-rc.1`) makes a pre-release. A full release becomes Latest only when no full release has a higher version. Runs go one at a time, in push order: a tag's run waits until the previous tag's run finishes |
| `publish-pypi.yml` | the wheel and sdist to the private `greenseed` index, once the tag matches `__version__` in `src/greenrobin_stocks/__init__.py`. Its `build` job builds, checks and smoke-installs them without any secret; its `publish` job, in the `pypi` environment, only uploads them, logging in with that environment's `PRIVATE_PYPI_USERNAME` and `PRIVATE_PYPI_PASSWORD` |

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
