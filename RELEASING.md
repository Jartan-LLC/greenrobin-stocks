# Releasing

How to cut a release from `main`. The workflows a tag runs are listed in
[Publishing](docs/scaffold.md#publishing).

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
   `publish-pypi.yml` fails without publishing when that version differs from the tag,
   `4.0.0rc1` against `v4.0.0-rc.1` included, while `release.yml` creates the GitHub Release
   regardless.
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
6. Run the live tests on that commit by hand, with a Robinhood login in `.env`:
   `make test-integration`. They only read from the account. CI never runs them.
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
   `release.yml` run, which then leaves it as it is, without the CHANGELOG notes, the
   pre-release flag or the Latest choice.

## After the tag

The tag starts `release.yml` and `publish-pypi.yml`.

1. Check that both runs succeeded:

   ```bash
   gh run list --branch vX.Y.Z
   ```

2. Check the notes with `gh release view vX.Y.Z`. If the `release.yml` run warns that it used
   generated notes, `CHANGELOG.md` had nothing under `## [X.Y.Z]` at the tag; the warning says
   why.
3. Check that the `greenseed` index lists the version's wheel and sdist.
4. Consumers move to the release by raising their `greenrobin-stocks` pin to the new
   version, then running `uv lock --upgrade-package greenrobin-stocks`.

### If a run fails

A failure from a runner, the network or the index gets a re-run of the failed job, on the
same tag: `gh run rerun <run ID> --failed`. The `publish` job's upload skips files the index
already holds with the same bytes, so a re-run finishes a partial upload. If the index rejects
a file because one with that name and different bytes is already there, release a new patch
version: never overwrite a file on the index, and never move or reuse a tag. A fault in the
code needs a fix through a pull request, then a new version.

## Pre-releases

For a tag with a pre-release version, such as `v4.0.0-rc.1`:

- `release.yml` creates a GitHub pre-release, which GitHub never marks Latest;
- `publish-pypi.yml` publishes the version normalized (`4.0.0rc1`), which installers skip
  unless asked for a pre-release, so `~=` pins don't move to it.

`release.yml` builds a release's notes from its own CHANGELOG section only, so a final
release's section repeats the entries of its pre-releases, breaking ones first.

## Rotating the CI credential

`publish-pypi.yml` logs in to the index as a dedicated CI user, whose name and password are the
`pypi` environment's `PRIVATE_PYPI_USERNAME` and `PRIVATE_PYPI_PASSWORD` secrets. To rotate the
password, set the new one on the index, update `PRIVATE_PYPI_PASSWORD` in the environment, and
remove the old one from the index. Only the `publish` job, in that environment, reads them.
