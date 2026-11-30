# Releasing

How to cut a release from `main`. The workflows a tag runs are listed in
[Publishing](docs/scaffold.md#publishing).

Before the first public release, the owner works through [GOING_PUBLIC.md](GOING_PUBLIC.md)
once.

## Cut a release

1. Choose the version, written `X.Y.Z` below, a pre-release suffix included. Write a
   pre-release as `4.0.0-rc.1`. [Pre-releases](#pre-releases) says what one publishes.
2. On a branch from `main`, move the entries under `## [Unreleased]` in `CHANGELOG.md` to a new
   section below it, headed `## [X.Y.Z] - YYYY-MM-DD`, breaking entries first under each
   heading. That section becomes the release notes; an entry may wrap across lines, since the
   notes join them. Then replace the `[Unreleased]` link, which before the first release points
   at `commits/main`, and add a link for the new version. Keep all link definitions at the end
   of the file, below every section and after a blank line, since one written straight after an
   entry becomes part of that entry's text:

   ```markdown
   [Unreleased]: https://github.com/Jartan-LLC/greenrobin-stocks/compare/vX.Y.Z...HEAD
   [X.Y.Z]: https://github.com/Jartan-LLC/greenrobin-stocks/releases/tag/vX.Y.Z
   ```

3. On the same branch, set `__version__ = "X.Y.Z"` in `src/greenrobin_stocks/__init__.py`,
   written exactly as the tag writes it. The built package takes its version from there.
   When that version differs from the tag, `4.0.0rc1` against `v4.0.0-rc.1` included,
   `publish-pypi.yml` fails without publishing anything, and the tag gets no GitHub Release.
   For a major release, `__version__` may already name the new major, set by the pull request
   that first broke a signature ([CONTRIBUTING.md](CONTRIBUTING.md#conventions)); this step
   still writes it exactly as the tag will.
4. Open a pull request titled `chore(release): X.Y.Z` from that branch and merge it once its
   checks pass.
5. Wait for CI to pass on the commit the merge made on `main`. A `v*` tag publishes without
   waiting for CI, so tag only a commit whose CI run passed:

   ```bash
   sha=$(gh pr view <PR number> --json mergeCommit --jq .mergeCommit.oid)
   gh run list --workflow ci.yml --commit "$sha"
   gh run watch <run ID> --exit-status   # exits non-zero if the run failed
   ```

   `gh run list` prints nothing until GitHub has created the run; run it again until the run
   appears. If the run fails, fix `main` through another pull request and repeat this step
   with that one.
6. Run the live tests on that commit by hand: `make test-integration`. CI never runs them.
   They log in only from the stored session and stop before any read case when it can't be
   renewed. To store a new one, run `python -m tests.integration.setup_session`, which reads
   the login from `.env`, as the final-gate run sheet's
   [Before you start](tests/integration/final_gate_run_sheet.md#before-you-start) says. The
   live tests place no order and change nothing on the account, but `test_refresh` renews the
   stored session and rewrites its file.

   Run the read-only drift check, `make drift-check`, for every release; the run sheet's
   [Drift check](tests/integration/final_gate_run_sheet.md#drift-check) says how to read it.

   The live orders and the $1 transfers are the final-gate tool's. The tool works out which of
   its sections must run from the changes since its last passing run in this checkout, or
   since the last release without one, as the run sheet's
   [Before you start](tests/integration/final_gate_run_sheet.md#before-you-start) describes.
   Any change it would choose a section for calls for a run before the tag. The tool places
   real orders on the account and moves real money: run it only with the owner present,
   following [the final-gate run sheet](tests/integration/final_gate_run_sheet.md). It places
   orders only in the sections it chose, and its confirmation screen lists them, with the
   paths that chose each, before any order.
7. Tag that commit and push the tag, with git, from an account that has the repository's admin
   role: the `v*` tag ruleset lets only that role create release tags.

   ```bash
   git fetch origin   # so the merge commit exists locally
   sha=$(gh pr view <PR number> --json mergeCommit --jq .mergeCommit.oid)   # again, in case the CI step's shell is gone
   git tag vX.Y.Z "$sha"
   git push origin vX.Y.Z
   ```

   The tag is `v` and the version exactly as the changelog heading writes it: the release and
   publish workflows run on `v*` tags, and `release.yml` takes the notes from `## [X.Y.Z]`.
   Never create the release from GitHub's web form: it creates the Release before the tag's
   `release.yml` run, which then leaves it as it is, without the wheel and sdist, the
   CHANGELOG notes, the pre-release flag or the Latest choice.

## After the tag

The tag starts two runs. `publish-pypi.yml` builds and checks the wheel and sdist, then
uploads them to public PyPI from the `pypi` environment, by trusted publishing, with no
stored password or token. The upload carries no PEP 740 attestations, so PyPI shows no
provenance for the files: `uv publish` doesn't generate them. `release.yml` waits up to 45
minutes for that run, a pending `pypi` approval included, then creates the GitHub Release
carrying the files that run uploaded. A tag whose publish didn't succeed in that time gets no Release.

1. Check that both runs succeeded:

   ```bash
   gh run list --branch vX.Y.Z
   ```

2. Check the notes with `gh release view vX.Y.Z`. If the `release.yml` run warns that it used
   generated notes, `CHANGELOG.md` had nothing under `## [X.Y.Z]` at the tag; the warning says
   why.
3. Check that the version's page on PyPI, under <https://pypi.org/project/greenrobin-stocks/>,
   lists its wheel and sdist.
4. Check that `gh release view vX.Y.Z` lists the same two files, under the same names.
5. Consumers move to the release by raising their `greenrobin-stocks` pin to the new
   version, then running `uv lock --upgrade-package greenrobin-stocks`.

### If a run fails

Re-run only a run's failed jobs, on the same tag: `gh run rerun <run ID> --failed`. Never
re-run all of a `publish-pypi.yml` run's jobs: that rebuilds the wheel and sdist, and rebuilt
files can differ in bytes from the ones already uploaded.

- A failure from a runner, the network or PyPI gets a re-run of the failed job. The upload
  skips files PyPI already holds with the same bytes, so a re-run finishes a partial upload.
  If PyPI rejects a file because one with that name and different bytes is already there,
  release a new patch version, and never move or reuse a tag: PyPI never replaces a file.
- A `release.yml` run that found no successful publish run for the tag: check the tag's
  `publish-pypi.yml` run first. If it hasn't succeeded yet, as when the `pypi` approval came
  after the 45-minute wait, re-run the release run's failed jobs once it has; that creates the
  Release. If it had already succeeded, a re-run fails the same way: follow the next item.
- A `release.yml` run that still fails once the publish run has succeeded leaves the files on
  PyPI with no Release. Create it by hand from that run's files, the ones PyPI holds, never
  from a new build. In a checkout of the tag:

  ```bash
  git switch --detach vX.Y.Z
  gh run list --workflow publish-pypi.yml --event push --commit "$(git rev-parse 'vX.Y.Z^{commit}')"
  gh run download <publish run ID> --name dist --dir /tmp/vX.Y.Z
  python3 ci/release_notes.py X.Y.Z CHANGELOG.md >/tmp/vX.Y.Z-notes.md
  gh release create vX.Y.Z /tmp/vX.Y.Z/* --title vX.Y.Z --notes-file /tmp/vX.Y.Z-notes.md --verify-tag --latest
  ```

  If the notes file is empty, `CHANGELOG.md` has no notes for X.Y.Z, and the script says
  why: pass `--generate-notes` in place of `--notes-file`, as `release.yml` does. For a
  pre-release, pass `--prerelease` in place of `--latest`; for a full release whose
  version is below an existing Release's, pass `--latest=false`. Then check the Release as
  [After the tag](#after-the-tag) says.
- A fault in the code needs a fix through a pull request, then a new version.

## Pre-releases

For a tag with a pre-release version, such as `v4.0.0-rc.1`:

- `release.yml` creates a GitHub pre-release, which GitHub never marks Latest, carrying the
  files under the normalized version (`greenrobin_stocks-4.0.0rc1-py3-none-any.whl` and
  `greenrobin_stocks-4.0.0rc1.tar.gz`);
- `publish-pypi.yml` publishes the version normalized (`4.0.0rc1`), which installers skip
  unless asked for a pre-release, so `~=` pins don't move to it.

`release.yml` builds a release's notes from its own CHANGELOG section only, so a final
release's section repeats the entries of its pre-releases, breaking ones first.

## Rehearsing on TestPyPI

A manual run of `publish-pypi.yml` on a `dry-run/` branch rehearses the release path on
TestPyPI, with nothing reaching PyPI. Push the commit to rehearse as a branch named
`dry-run/<name>`, then start the run on that branch:

```bash
git push origin <commit SHA>:refs/heads/dry-run/<name>
gh workflow run publish-pypi.yml --ref dry-run/<name>
```

Start it only on a `dry-run/` branch: the `testpypi` environment admits no other branch, so a
run on any other branch or on a tag fails before it uploads. Never push a `v*` tag to
rehearse: a tag publishes to PyPI.

The run builds and checks the wheel and sdist as a tag's run does, then uploads them to
TestPyPI from the `testpypi` environment, by trusted publishing, under the version the commit
declares. It never uploads to PyPI, and creates no tag and no GitHub Release. The `testpypi`
environment and TestPyPI's trusted publisher are set up once, before the first rehearsal;
until they exist, the upload fails.
