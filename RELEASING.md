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
   heading. That section becomes the release notes. Consumers move to the release by raising
   their `greenrobin-stocks` pin to the new version, then running
   `uv lock --upgrade-package greenrobin-stocks`; the notes say what else they must do, if
   anything. Then replace the `[Unreleased]` link and add a link for the new version. Keep all
   link definitions at the end of the file, after a blank line: one written straight after an
   entry becomes part of that entry's text.

   ```markdown
   [Unreleased]: https://github.com/Jartan-LLC/greenrobin-stocks/compare/vX.Y.Z...HEAD
   [X.Y.Z]: https://github.com/Jartan-LLC/greenrobin-stocks/releases/tag/vX.Y.Z
   ```

3. On the same branch, set `__version__ = "X.Y.Z"` in `src/greenrobin_stocks/__init__.py`,
   written exactly as the tag writes it; the built package takes its version from there. When
   it differs from the tag, `4.0.0rc1` against `v4.0.0-rc.1` included, `publish-pypi.yml`
   fails without publishing anything, and the tag gets no GitHub Release. For a major release
   it may already name the new major ([CONTRIBUTING.md](CONTRIBUTING.md#conventions)).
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

   Then run CI's wider legs on the same commit. Their `lowest` leg runs the suite with the
   runtime dependencies at their declared floors on the lowest supported Python, which no other
   run tests. Start the run on a branch pushed at the commit, since a manual run tests its
   branch's head and `main` may move on:

   ```bash
   git fetch origin   # so the merge commit exists locally
   git push origin "$sha":refs/heads/wider/X.Y.Z
   gh workflow run ci.yml --ref wider/X.Y.Z -f wider_legs=true
   gh run list --workflow ci.yml --event workflow_dispatch --branch wider/X.Y.Z
   gh run view <run ID> --json headSha --jq .headSha   # must print the commit, "$sha"
   gh run watch <run ID>
   gh run view <run ID> --json jobs --jq '.jobs[] | [.name, .conclusion] | @tsv'
   git push origin --delete wider/X.Y.Z
   ```

   If the run's head commit isn't `$sha`, delete the branch, push it again at `$sha` and start
   a new run. The job whose name starts `Wider legs (lowest` must show `success`; if it fails,
   fix `main` through another pull request and repeat this step with that one. A macOS or
   Windows leg's failure is advisory and doesn't hold the release: [docs/support.md](docs/support.md)
   promises Linux only. Such a failure also fails the whole run, which is why `gh run watch`
   runs without `--exit-status` here and the job list decides.
6. Run the live checks on that commit, by hand; CI never runs them. They log in only from the
   stored session, and stop when it can't be renewed. To store a new one, run
   `python -m tests.integration.setup_session`, which reads the login from `.env`, as the
   final-gate run sheet's
   [Before you start](tests/integration/final_gate_run_sheet.md#before-you-start) says.

   - Every release: the live tests, `make test-integration`. They place no order and change
     nothing on the account.
   - Every release: the read-only drift check, `make drift-check`. The run sheet's
     [Drift check](tests/integration/final_gate_run_sheet.md#drift-check) says how to read it.
   - Before the tag, whenever it would choose a section: the final gate, which runs the live
     orders and the $1 transfers. It chooses from the changes since its last passing run in
     this checkout, or since the last release without one, as the run sheet's
     [Which sections a run runs](tests/integration/final_gate_run_sheet.md#which-sections-a-run-runs)
     describes. The tool places real orders on the account and moves real money: run it only
     with the owner present, following
     [the final-gate run sheet](tests/integration/final_gate_run_sheet.md). Its confirmation
     screen lists the sections it chose, and the paths that chose each, before any order.
7. If the greenrobin-stocks row of `docs/comparison.md`'s version table reads
   `X.Y.Z, before its release`, update that column for the commit steps 5 and 6 checked,
   through a pull request merged before the tag:

   - Re-check each greenrobin-stocks cell against the code at that commit, and correct any cell
     the code no longer matches.
   - Give each cell a link to the lines it describes at that commit, as a reference link like
     the other columns' links, in the form
     `https://github.com/Jartan-LLC/greenrobin-stocks/blob/<commit SHA>/src/greenrobin_stocks/<file>.py#L<first>-L<last>`.
   - Change the row's version to `X.Y.Z`, and its Read on date to the day of the re-check.
   - Delete the HTML comment at the top of the page.

   The tag still goes on the commit steps 5 and 6 checked, which the links name: step 8's
   `<PR number>` is the release pull request's, not this one's.
8. Tag that commit and push the tag, with git, from an account that has the repository's admin
   role: the `v* admin` tag ruleset lets only that role create release tags.

   ```bash
   git fetch origin   # so the merge commit exists locally
   sha=$(gh pr view <PR number> --json mergeCommit --jq .mergeCommit.oid)   # again, in case the CI step's shell is gone
   git tag vX.Y.Z "$sha"
   git push origin vX.Y.Z
   ```

   The tag is `v` and the version exactly as the changelog heading writes it: the release and
   publish workflows run on `v*` tags, and `release.yml` takes the notes from `## [X.Y.Z]`.
   Never create the release from GitHub's web form: the Release it creates stays without the
   wheel and sdist, the CHANGELOG notes, the pre-release flag or the Latest choice. Check the
   tag name and `$sha` before pushing: a pushed tag can be removed only until something
   publishes from it ([Removing a wrong tag](#removing-a-wrong-tag)), and nobody can move or
   delete one without first disabling the `v*` ruleset.

## After the tag

The tag starts three runs: `publish-pypi.yml` uploads the wheel and sdist to PyPI with their
PEP 740 attestations, which its upload job signs, and `release.yml` waits up to 45 minutes for
that upload, then creates the GitHub Release with the same files. A tag whose upload hasn't
succeeded by then gets no Release. `pages.yml` deploys the docs site from the highest
full-release `v*` tag.

1. Approve the upload. The `publish-pypi.yml` run waits at its `publish-pypi` job for the
   `pypi` environment's required reviewer. Find the run:

   ```bash
   gh run list --workflow publish-pypi.yml --branch vX.Y.Z
   ```

   On the run's page, choose Review deployments, select `pypi`, then Approve and deploy,
   within the 45-minute wait.
2. Check that the three runs succeeded:

   ```bash
   gh run list --branch vX.Y.Z
   ```

3. Check the notes with `gh release view vX.Y.Z`. If the `release.yml` run warns that it used
   generated notes, `CHANGELOG.md` had nothing under `## [X.Y.Z]` at the tag; the warning says
   why.
4. Check that the version's page on PyPI, under <https://pypi.org/project/greenrobin-stocks/>,
   lists its wheel and sdist, and that each file's details, under Download files, show its
   provenance from `publish-pypi.yml`: the file's attestation.
5. Check that `gh release view vX.Y.Z` lists the same two files, under the same names.

If the `pypi` environment or PyPI's trusted publisher has to be set up again: the `pypi`
environment has a required reviewer, Allow administrators to bypass configured protection rules
off, and a deployment policy that admits only `v*` tags. Prevent self-review stays off while
there is only one reviewer: with it on, nobody could approve the run their own tag push starts.
PyPI's trusted publisher, on the `greenrobin-stocks` project's Publishing page, names the owner
`Jartan-LLC`, the repository `greenrobin-stocks`, the workflow `publish-pypi.yml` and the
environment `pypi`.

If the `github-pages` environment has to be set up again, its deployment policy admits the
branch `main` and the tag rule `v*`.

### If a run fails

Re-run only a run's failed jobs, on the same tag: `gh run rerun <run ID> --failed`. Never
re-run all of a `publish-pypi.yml` run's jobs: that rebuilds the wheel and sdist, and rebuilt
files can differ in bytes from the ones already uploaded. Never move or reuse a tag: PyPI never
replaces a file.

- `publish-pypi.yml` failed on a runner, network or PyPI error: re-run its failed jobs. The
  upload skips files PyPI already holds with the same bytes, so a re-run finishes a partial
  upload. If PyPI rejects a file because it holds one of that name with different bytes,
  release a new patch version.
- `release.yml` failed before the tag's `publish-pypi.yml` run succeeded, as when the `pypi`
  approval came after the 45-minute wait: once the publish run has succeeded, re-run the
  release run's failed jobs.
- `release.yml` still fails once the publish run has succeeded: create the Release by hand from
  the files that run uploaded, never from a new build. In a checkout of the tag:

  ```bash
  git switch --detach vX.Y.Z
  gh run list --workflow publish-pypi.yml --event push --commit "$(git rev-parse 'vX.Y.Z^{commit}')"
  gh run download <publish run ID> --name dist --dir /tmp/vX.Y.Z
  python3 ci/release_notes.py X.Y.Z CHANGELOG.md >/tmp/vX.Y.Z-notes.md
  gh release create vX.Y.Z /tmp/vX.Y.Z/* --title vX.Y.Z --notes-file /tmp/vX.Y.Z-notes.md --verify-tag --latest
  ```

  Change the last command where it applies:

  - The notes file is empty (the script says why): pass `--generate-notes` in place of
    `--notes-file`.
  - A pre-release: pass `--prerelease` in place of `--latest`.
  - A full release whose version is below an existing Release's: pass `--latest=false`.

  Then check the Release as [After the tag](#after-the-tag) says.
- `release.yml` was cancelled while it uploaded the Release's files, which leaves only a draft
  Release: re-run it with `gh run rerun <run ID>`. The re-run deletes the draft and creates the
  Release from the publish run's files; release.yml builds nothing, so re-running all its jobs
  is safe.
- `pages.yml` failed: re-run its failed jobs, or start it by hand on `main` with
  `gh workflow run pages.yml --ref main`, which deploys the highest full-release tag. A docs fix
  reaches the site with the next release's tag; never move or reuse a tag to publish it sooner.
- A fault in the code: fix it through a pull request, then release a new version.

## Removing a wrong tag

Remove a tag only while nothing has published from it: a version PyPI took can't be published
again. First cancel each of the tag's runs that hasn't completed, then check what the runs did:

```bash
gh run list --branch vX.Y.Z
gh run cancel <run ID>       # each run not yet completed
gh run view <run ID> -v      # each run: lists the steps of its jobs
gh release view vX.Y.Z --json isDraft --jq .isDraft
```

Nothing has published while `gh release view` prints `release not found` or `true` and the
`publish-pypi.yml` run didn't start its `Upload to PyPI` step. A run cancelled while it waited
for the `pypi` approval didn't start it. A `true` is a draft release left by a `release.yml`
run cancelled while it uploaded the release's files. Delete it first with
`gh release delete vX.Y.Z --yes`, which leaves the tag: deleting the tag would leave the draft
behind.

An admin then removes the tag by disabling the `v*` ruleset, which stops everyone from moving
or deleting a `v*` tag, deleting the tag, then enabling the ruleset again. The `v* admin`
ruleset also forbids deleting a `v*` tag, but the admin role bypasses it, so only an admin's
`DELETE` succeeds. GitHub doesn't document what a ruleset `PUT` does with fields it leaves
out, so each `PUT` sends the whole ruleset as read first, with only `enforcement` changed, and
prints the new `enforcement`. Run the commands in one bash session, which keeps the ruleset as
read in `$before`:

```bash
id=$(gh api repos/{owner}/{repo}/rulesets --jq '.[] | select(.name == "v*") | .id')
fields='{name, target, enforcement, bypass_actors, conditions, rules}'
before=$(gh api "repos/{owner}/{repo}/rulesets/$id" --jq "$fields")
gh api "repos/{owner}/{repo}/rulesets/$id" --jq "$fields | .enforcement = \"disabled\"" |
  gh api -X PUT "repos/{owner}/{repo}/rulesets/$id" --input - --jq .enforcement
gh api -X DELETE repos/{owner}/{repo}/git/refs/tags/vX.Y.Z
gh api -X PUT "repos/{owner}/{repo}/rulesets/$id" --input - --jq .enforcement <<<"$before"
gh api "repos/{owner}/{repo}/rulesets/$id" --jq "$fields" | diff <(echo "$before") -
git tag -d vX.Y.Z
```

Run the last `PUT` and the `diff` even if the `DELETE` fails. The `PUT` must print `active`,
and the `diff` must print nothing; until both hold, the `v*` ruleset doesn't protect `v*` tags
as it did. Lines the `diff` prints show what differs from the ruleset as read: set those back in
Settings > Rules > Rulesets > `v*`.

If the removed tag was a full release higher than every other `v*` tag and its `pages.yml` run
completed, the docs site now shows its docs. Start `pages.yml` by hand on `main`, which deploys
the highest full-release tag left:

```bash
gh workflow run pages.yml --ref main
```

## A published version is bad

Once anything has published from a tag, fix forward instead of removing the tag:

1. Fix or revert the change on a branch from `main`, and release it as the next patch version,
   as [Cut a release](#cut-a-release) says. Its tag publishes everywhere the bad version's
   did, and replaces it as the newest version.
2. Leave the bad version's tag, and what it published, in place. A moved tag would serve
   different content under a version already published, and PyPI never accepts a file name
   twice.
3. If nobody should install the bad version, yank it on PyPI, and name the fixed version in
   the bad version's GitHub Release notes.

## Pre-releases

For a tag with a pre-release version, such as `v4.0.0-rc.1`:

- `release.yml` creates a GitHub pre-release, which GitHub never marks Latest;
- `publish-pypi.yml` publishes the version normalized (`4.0.0rc1`), which installers skip
  unless asked for a pre-release, so `~=` pins don't move to it;
- `pages.yml` deploys the highest full release's docs site again, so the site never shows a
  pre-release.

`release.yml` builds a release's notes from its own CHANGELOG section only, so a final
release's section repeats the entries of its pre-releases, breaking ones first.

## Rehearsing on TestPyPI

A manual run of `publish-pypi.yml` on a `dry-run/` branch builds and checks the wheel and sdist
as a tag's run does, then uploads them with their attestations to TestPyPI under the version
the commit declares. It never uploads to PyPI, and creates no tag and no GitHub Release. Push
the commit to rehearse as a branch named `dry-run/<name>`, then start the run on that branch:

```bash
git push origin <commit SHA>:refs/heads/dry-run/<name>
gh workflow run publish-pypi.yml --ref dry-run/<name>
```

Start it only on a `dry-run/` branch: the `testpypi` environment admits no other branch, so a
run on any other branch or on a tag fails before it uploads. Never push a `v*` tag to
rehearse: a tag publishes to PyPI. The upload fails until the `testpypi` environment and
TestPyPI's trusted publisher exist. The environment has the branch rule `dry-run/*`, no reviewer
and no secret. The publisher, on TestPyPI's Publishing page, names the owner `Jartan-LLC`, the
repository `greenrobin-stocks`, the workflow `publish-pypi.yml` and the environment `testpypi`.

Once the run succeeds, check the version's page on TestPyPI, under
<https://test.pypi.org/project/greenrobin-stocks/>, as
[After the tag](#after-the-tag) step 4 checks PyPI's: each file's details show its provenance
from `publish-pypi.yml`.
