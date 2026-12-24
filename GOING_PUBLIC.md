# Going public and the first release

The owner does these steps once, in this order, to take the repository public and publish
4.0.0, its first release on public PyPI. A step number alone, such as step 19, is a step of
this file; a step of [RELEASING.md](RELEASING.md) is cited with its section.

## Before the switch

### 1. Check that your PyPI and TestPyPI accounts have 2FA on

Sign in to [PyPI](https://pypi.org/manage/account/) and
[TestPyPI](https://test.pypi.org/manage/account/), two separate accounts, and check under
Account settings that two-factor authentication is on for each. Steps 4, 9 and 23 act from
these accounts.

### 2. Set the repository's description, homepage and topics

```bash
gh repo edit Jartan-LLC/greenrobin-stocks \
  --description "<one-line description>" \
  --homepage https://jartan-llc.github.io/greenrobin-stocks/ \
  --add-topic <topic> --add-topic <topic>
```

`pyproject.toml`'s `description` is a starting point for the description. The homepage is the
docs site, which goes live with the 4.0.0 tag (step 25).

### 3. Retire the greenseed index

Greenseed is the private index releases went to before trusted publishing. Nothing on `main`
reads its secrets, and none should exist once the repository is public. List every place a
`PRIVATE_PYPI_*` secret could be, by name only:

```bash
gh secret list --repo Jartan-LLC/greenrobin-stocks
gh secret list --repo Jartan-LLC/greenrobin-stocks --app dependabot
gh secret list --org Jartan-LLC
gh secret list --org Jartan-LLC --app dependabot
gh api repos/Jartan-LLC/greenrobin-stocks/environments --jq '.environments[].name'
gh secret list --repo Jartan-LLC/greenrobin-stocks --env <environment>   # for each name listed
```

Delete each `PRIVATE_PYPI_*` secret found, with the same `--org`, `--app` or `--env` flag that
listed it, and delete a `Production` environment if one is listed:

```bash
gh secret delete <secret name> --repo Jartan-LLC/greenrobin-stocks
gh api -X DELETE repos/Jartan-LLC/greenrobin-stocks/environments/Production
```

Run the list commands again: no `PRIVATE_PYPI_*` name and no `Production` environment remain.
Then, on the greenseed index itself, remove the CI user the workflow uploaded as, or change its
password.

Never upload a greenseed build, 3.4.1 to 3.4.16, to PyPI: the only upload to PyPI before 4.0.0
is step 4's placeholder, and 4.0.0 is built from its tag.

### 4. Hold the name on PyPI and TestPyPI

The name must be yours on PyPI and TestPyPI before the public repository shows it to anyone,
and [a pending publisher doesn't reserve it](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/).
4.0.0 can't be uploaded to PyPI until after the switch (steps 22 and 26), and step 9 adds
TestPyPI's publisher to the project, so upload a placeholder, version 0.0.0, which holds no
code, to both.

Check that the name is free on both:

```bash
curl -s -o /dev/null -w '%{http_code}\n' https://pypi.org/pypi/greenrobin-stocks/json
curl -s -o /dev/null -w '%{http_code}\n' https://test.pypi.org/pypi/greenrobin-stocks/json
```

Each must print `404`. If either prints anything else, someone else holds `greenrobin-stocks`
on that index: stop here; the package name is then the owner's decision.

Build the placeholder in a new directory outside the repository:

```bash
mkdir /tmp/name-hold && cd /tmp/name-hold
cat >pyproject.toml <<'EOF'
[project]
name = "greenrobin-stocks"
version = "0.0.0"
description = "Holds the name for greenrobin-stocks until its first release, 4.0.0."

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
bypass-selection = true
EOF
uv build
```

`dist/` then holds `greenrobin_stocks-0.0.0-py2.py3-none-any.whl` and
`greenrobin_stocks-0.0.0.tar.gz`. On PyPI, under Account settings > API tokens, add a token
with the scope Entire account: a token scoped to one project needs the project to exist.
Upload with it from bash, pasting the token at the prompt so it stays out of the shell
history. In zsh, macOS's default shell, run `bash` first: zsh's `read -p` means something
else, so the token is never set.

```bash
read -rsp 'PyPI token: ' UV_PUBLISH_TOKEN && export UV_PUBLISH_TOKEN
uv publish dist/*
unset UV_PUBLISH_TOKEN
```

Then delete the token on PyPI. On TestPyPI, add a token with the scope Entire account the same
way, and upload the same files with it, to TestPyPI's upload URL:

```bash
read -rsp 'TestPyPI token: ' UV_PUBLISH_TOKEN && export UV_PUBLISH_TOKEN
uv publish --publish-url https://test.pypi.org/legacy/ dist/*
unset UV_PUBLISH_TOKEN
```

Then delete the token on TestPyPI. Yank 0.0.0 on both, so installers skip it: on
<https://pypi.org/manage/project/greenrobin-stocks/releases/> and
<https://test.pypi.org/manage/project/greenrobin-stocks/releases/>, choose Options next to
0.0.0, then Yank, with the reason "Placeholder; the first release is 4.0.0". Your projects now
lists `greenrobin-stocks` on PyPI (<https://pypi.org/manage/projects/>) and on TestPyPI
(<https://test.pypi.org/manage/projects/>).

### 5. Turn off Wiki and Projects, turn on Sponsorships, and allow squash merges only

```bash
gh repo edit Jartan-LLC/greenrobin-stocks --enable-wiki=false --enable-projects=false \
  --enable-merge-commit=false --enable-rebase-merge=false
```

The wiki and projects are unused, and squash merges match the `main` ruleset's linear history.

Then, in Settings > General > Features, select Sponsorships. The repository shows the Sponsor
button `.github/FUNDING.yml` sets up only while it is on.

### 6. Decide whether Dependabot may approve its own pull requests

Settings > Actions > General > Workflow permissions > Allow GitHub Actions to create and
approve pull requests is on, so `dependabot-automerge.yml` approves and auto-merges each minor
or patch Dependabot pull request, version and security updates alike, once its checks pass.
Choose one:

- Keep it on: those updates merge without you.
- Turn it off, then Save: you review and merge Dependabot pull requests by hand.

### 7. Let the `github-pages` environment deploy `v*` tags

In Settings > Environments > `github-pages`, under Deployment branches and tags, keep the branch
rule `main` and add the tag rule `v*`. Check the policy:

```bash
gh api repos/Jartan-LLC/greenrobin-stocks/environments/github-pages/deployment-branch-policies \
  --jq '.branch_policies[] | [.name, .type] | @tsv'   # prints: main  branch, and v*  tag
```

The 4.0.0 tag (step 25) deploys the docs site, and the environment refuses a tag its policy
doesn't admit. Keep `main` so that a manual run started on `main` can deploy.

### 8. Create the `testpypi` environment

In Settings > Environments, choose New environment and name it `testpypi`. Under Deployment
branches and tags, choose Selected branches and tags and add the branch rule `dry-run/*`. Add no
reviewer and no secret. Check the policy:

```bash
gh api repos/Jartan-LLC/greenrobin-stocks/environments/testpypi/deployment-branch-policies \
  --jq '.branch_policies[] | [.name, .type] | @tsv'   # prints: dry-run/*  branch
```

The rule keeps a stray manual run, on `main` say, from uploading: TestPyPI, like PyPI,
[never accepts a file name twice](https://docs.pypi.org/publishing/troubleshooting/), so it
would spend 4.0.0 there before the dry run.

### 9. Add TestPyPI's trusted publisher

On TestPyPI, open Your projects (<https://test.pypi.org/manage/projects/>), choose Manage next to
`greenrobin-stocks`, which step 4 created, then Publishing, and add a publisher on the GitHub
tab, with exactly these values:

| Field | Value |
|---|---|
| Owner | `Jartan-LLC` |
| Repository name | `greenrobin-stocks` |
| Workflow name | `publish-pypi.yml` |
| Environment name | `testpypi` |

### 10. Turn on Dependabot alerts and security updates

In Settings > Advanced Security, enable Dependabot alerts, then Dependabot security updates.
`dependabot-automerge.yml` then merges minor and patch security updates by itself, as it
merges version updates (step 6). If GitHub refuses either on the private repository, do this
step right after the switch instead.

### 11. Require actions pinned to a full-length commit SHA

In Settings > Actions > General, under Actions permissions, select Require actions to be pinned
to a full-length commit SHA, then Save. Every workflow already pins its actions. If GitHub
refuses it on the private repository, do this step right after the switch instead.

### 12. Open and merge the release pull request

Follow [Cut a release](RELEASING.md#cut-a-release) steps 1 to 5 for version 4.0.0, and stop
there. At its step 2, the `[Unreleased]` link to replace points at `commits/main`. On the same
branch, also remove the paragraph in `docs/scaffold.md`'s CI section that starts "A private
repository pays for Actions minutes", with the list of levers after it: the docs site deploys
from the tag, so the removal must land before it. The pull request's merge commit, on which
that section's step 5 saw CI and the wider legs' `lowest` leg pass, is the commit to tag; keep
the pull request's number, which steps 14, 15, 17 and 25 use as `<PR number>`.

### 13. Scan what the switch publishes

The switch can't be undone, and secret scanning (step 19) only reports a leak once it is public.
So scan, on your machine, everything the switch publishes, as of the commit to be published:
every ref, pull request heads included, and the unreachable objects still in your working
clone, for secret patterns and your own account values. Then skim the issues and pull requests.

The scanner runs only on your machine; nothing in the repository installs it. With
[gitleaks](https://github.com/gitleaks/gitleaks), put your account values in a config file
outside the repository, such as `~/greenrobin-scan.toml`, never in a tracked file. List in its
`regex` each value that would identify the account, such as its account numbers, username and
email address, with a backslash before each of `\ . + * ? ( ) [ ] { } | ^ $` in a value, or the
value doesn't match itself: write `me+rh@example.com` as `me\+rh@example\.com`.

```toml
[extend]
useDefault = true   # gitleaks' own secret patterns

[[rules]]
id = "owner-account-values"
description = "The owner's own account values"
regex = '''<value>|<value>'''
```

Scan every ref in a fresh mirror clone, which fetches `refs/pull/*/head` too:

```bash
rm -rf /tmp/scan   # a scan run again starts from nothing
gh repo clone Jartan-LLC/greenrobin-stocks /tmp/scan/mirror.git -- --mirror
gitleaks git --config ~/greenrobin-scan.toml --log-opts="--all" --redact -v /tmp/scan/mirror.git
```

Then scan the unreachable objects in your working clone, such as commits a force push replaced:
GitHub can keep serving those it holds by their SHA.

```bash
mkdir /tmp/scan/unreachable
git -C <working clone> fsck --unreachable --no-reflogs 2>/dev/null \
  | awk '$2 == "commit" || $2 == "blob" { print $3 }' \
  | while read -r object; do
      git -C <working clone> cat-file -p "$object" >"/tmp/scan/unreachable/$object"
    done
gitleaks dir --config ~/greenrobin-scan.toml --redact -v /tmp/scan/unreachable
```

Each `gitleaks` command must exit 0; it exits 1 when it finds a leak, and `--redact` keeps the
value out of its output. Then read every issue's and pull request's body and comments for
account data, such as account numbers, order ids and balances:

```bash
gh issue list --repo Jartan-LLC/greenrobin-stocks --state all --limit 1000
gh pr list --repo Jartan-LLC/greenrobin-stocks --state all --limit 1000
```

Fix anything found before step 14. Revoke a credential first, then remove the text: edit the
issue, pull request or comment, or rewrite the history that holds it, as
[Removing sensitive data from a repository](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository)
says. Then scan again. If anything merges after the scan, scan again before step 18.

### 14. Start the dry run

Push a branch named `dry-run/4.0.0` at the release pull request's merge commit, then start
`publish-pypi.yml` by hand on it. The branch holds the commit step 25 tags, while `main` may
move on. If TestPyPI's trusted publishing refuses a run from the private repository, do this
step and steps 15 to 17 right after the switch instead.

```bash
git fetch origin   # so the merge commit exists locally
sha=$(gh pr view <PR number> --json mergeCommit --jq .mergeCommit.oid)
git push origin "$sha":refs/heads/dry-run/4.0.0
gh workflow run publish-pypi.yml --ref dry-run/4.0.0
gh run list --workflow publish-pypi.yml --event workflow_dispatch --branch dry-run/4.0.0
gh run watch <run ID> --exit-status
```

`gh run list` prints nothing until GitHub has created the run; run it again until the run
appears.

### 15. Confirm the run's head commit

```bash
gh run view <run ID> --json headSha --jq .headSha
gh pr view <PR number> --json mergeCommit --jq .mergeCommit.oid   # the merge commit
```

The two must match. If they differ, the run is not the rehearsal: delete the branch
(`git push origin --delete dry-run/4.0.0`) and start again at step 14 from the merge commit. If
that run already uploaded 4.0.0 to TestPyPI, use the third case of step 17.

### 16. Check the dry run

Every check must pass:

- The run's head commit is the merge commit (step 15).
- The run succeeded, and its upload ran from `testpypi`: the run's page shows a deployment to
  `testpypi`, and

  ```bash
  gh run view <run ID> --json jobs --jq '.jobs[] | [.name, .conclusion] | @tsv'
  ```

  shows `build` and `publish-testpypi` as `success` and `publish-pypi` as `skipped`.
- <https://test.pypi.org/project/greenrobin-stocks/4.0.0/> lists exactly one wheel and one sdist
  under Download files, and shows the README as the project description.
- The package installs and reports its version on Python 3.11, the lowest supported version. In
  a fresh virtual environment, download only the wheel from TestPyPI, then install that file,
  which takes every dependency from PyPI (`uv venv` downloads Python 3.11 if it is missing):

  ```bash
  uv venv --python 3.11 --seed /tmp/testpypi-check
  /tmp/testpypi-check/bin/pip download --no-deps --only-binary :all: \
    --index-url https://test.pypi.org/simple/ --dest /tmp/testpypi-check/wheel greenrobin-stocks==4.0.0
  /tmp/testpypi-check/bin/pip install /tmp/testpypi-check/wheel/greenrobin_stocks-4.0.0-py3-none-any.whl
  /tmp/testpypi-check/bin/python -c 'import greenrobin_stocks; print(greenrobin_stocks.__version__)'
  ```

  It prints `4.0.0`. Never use `--extra-index-url` for this check: anyone can upload a package
  under an unclaimed name to TestPyPI, so a dependency resolved there could be someone else's
  code.
- The run created no tag, no GitHub Release and no 4.0.0 on PyPI:

  ```bash
  git ls-remote --tags origin 'v4*'   # prints nothing
  gh release list --repo Jartan-LLC/greenrobin-stocks   # no v4.0.0
  curl -s -o /dev/null -w '%{http_code}\n' https://pypi.org/pypi/greenrobin-stocks/4.0.0/json   # 404
  ```

If a check fails, recover as step 17 says. Go on to step 18 only after a dry run passes every
check here.

### 17. Recover from a failed dry run

Choose the case by how far the upload got. Never delete a file or release from TestPyPI to
reuse its version, and never push a tag to rehearse: a `v*` tag always publishes to PyPI.

- Nothing reached TestPyPI (its page doesn't list 4.0.0): fix the fault through a pull request,
  then wait for CI and run the wider legs on its merge commit, as
  [Cut a release](RELEASING.md#cut-a-release) step 5 says. That merge commit becomes the commit
  to tag, and its pull request the one step 25 uses. Delete the old branch with
  `git push origin --delete dry-run/4.0.0`, then start again at step 14 with the new pull
  request's number.
- The upload failed or stopped part way: re-run the same run's failed jobs, which reuses its
  build, with `gh run rerun <run ID> --failed`. Don't start a new run: its rebuilt files can
  differ in bytes, and TestPyPI never accepts a file name twice.
- TestPyPI already holds 4.0.0 and the rehearsal must be repeated after a fix: rehearse under
  a development version, `4.0.0.dev1`, then `4.0.0.dev2` and so on. Branch from the commit to
  tag, change only `__version__` in `src/greenrobin_stocks/__init__.py` to `"4.0.0.dev1"`, and
  push the branch with no pull request. It is never merged, pushes no tag and reaches nothing on
  PyPI:

  ```bash
  git fetch origin   # so the commit to tag exists locally
  sha=$(gh pr view <PR number> --json mergeCommit --jq .mergeCommit.oid)   # the commit to tag
  git switch -c dry-run/4.0.0.dev1 "$sha"
  # set __version__ = "4.0.0.dev1" in src/greenrobin_stocks/__init__.py
  git commit -am "chore: rehearse 4.0.0 as 4.0.0.dev1"
  git push origin dry-run/4.0.0.dev1
  gh workflow run publish-pypi.yml --ref dry-run/4.0.0.dev1
  ```

  Find and watch the run as step 14 does, with this branch. Its head-commit check differs from
  step 15's: the head's parent is the commit to tag, and the diff lists only
  `src/greenrobin_stocks/__init__.py`:

  ```bash
  head=$(gh run view <run ID> --json headSha --jq .headSha)
  git rev-parse "$head^"   # prints the commit to tag
  git diff --stat "$sha" "$head"
  ```

  Then make step 16's checks with `4.0.0.dev1` in place of `4.0.0`. The tag still goes on the
  commit to tag, never on this branch.

Every case ends the same way: go on only after a dry run passes every check in step 16.

## The switch

### 18. Make the repository public

In the repository's Settings > General > Danger Zone, choose Change visibility, then Make this
repository public, or run:

```bash
gh repo edit Jartan-LLC/greenrobin-stocks --visibility public --accept-visibility-change-consequences
```

The switch also makes the Actions history and logs visible to everyone.

Until step 27 uploads 4.0.0, `pip install greenrobin-stocks`, which the README shows, finds no
version to install. Work through the steps up to step 27 without a long break.

## Right after the switch

Several of these settings are paid or refused on a private repository. Do them as soon as the
switch is made, before the tag (step 25).

### 19. Turn on secret scanning with push protection

In Settings > Advanced Security, turn on secret scanning and its push protection.

### 20. Turn on private vulnerability reporting

In Settings > Advanced Security, enable Private vulnerability reporting. `.github/SECURITY.md`
and the issue forms' contact link point at its form; until it is on, the form doesn't open and
SECURITY.md's email fallback applies.

### 21. Require approval for workflow runs from all outside contributors

In Settings > Actions > General, under Approval for running fork pull request workflows from
contributors, select Require approval for all external contributors, then Save.

### 22. Add a required reviewer to the `pypi` environment

In Settings > Environments > `pypi`, under Required reviewers, add yourself, then Save
protection rules. Leave Prevent self-review off while you are the only reviewer: with it on,
nobody could approve the run your own tag push starts. Keep Allow administrators to bypass
configured protection rules off, and keep the deployment policy that admits only `v*` tags.
Every upload to PyPI, the first included, then waits for this review.

### 23. Register PyPI's trusted publisher

Do this step and steps 25 to 27 in one sitting, after the dry run passed.

On PyPI, open Your projects (<https://pypi.org/manage/projects/>), choose Manage next to
`greenrobin-stocks`, which step 4 created, then Publishing, and
[add a publisher](https://docs.pypi.org/trusted-publishers/adding-a-publisher/) on the GitHub
tab with step 9's values, except Environment name `pypi`. Don't register it earlier: the first
upload it allows must be step 25's tag, behind step 22's reviewer.

### 24. Turn on CodeQL default setup

In Settings > Advanced Security, under CodeQL analysis, choose Set up, then Default, then
Enable CodeQL.

## First release

### 25. Run the live tests, the drift check and the final gate, link the comparison page, then push the tag

Follow [Cut a release](RELEASING.md#cut-a-release) step 6, the live tests, the drift check and
the final-gate run, its step 7, the comparison page's links, and its step 8, the tag, for
`v4.0.0`. 4.0.0 changes order placement, transfers, login and the request path, so the
final-gate run applies to it. The tag step's `<PR number>` is the pull request whose merge
commit the passing dry run rehearsed, so the tag goes on that commit whether or not `main` has
moved since.

### 26. Check that the docs site deployed, then check its links

The tag (step 25) started `pages.yml`, which deploys the docs site for the first time, from
`v4.0.0`. Find its run and watch it:

```bash
gh run list --workflow pages.yml --branch v4.0.0
gh run watch <run ID> --exit-status
```

If the run failed, re-run its failed jobs with `gh run rerun <run ID> --failed`, or start a new
run with `gh workflow run pages.yml --ref main`, which deploys the same tag, the highest full
release. Never move or reuse the tag.

Check that <https://jartan-llc.github.io/greenrobin-stocks/> opens. Then, through a pull
request, remove the two patterns that `.lycheeignore` marks for removal at step 26, with their
comments: left in, they hide dead links to the repository and the docs site. Once the pull
request is merged, run the link check:

```bash
gh workflow run external-link-check.yml --ref main
gh run list --workflow external-link-check.yml --limit 1
gh run watch <run ID> --exit-status
gh issue list --state open --label broken-links
```

The last command must list no issue. If it lists one, fix the links it names through a pull
request and run the check again. A fix to the docs site reaches it with the next release's tag;
never move or reuse a tag to publish it sooner. A dead link in `README.md` stays in 4.0.0's PyPI
description once step 27 approves the upload, so choose one:

- Approve 4.0.0 with the dead link; the fix ships with the next release.
- Reject the `pypi` deployment, and release the fix as 4.0.1: do steps 12 and 14 to 17 with
  `4.0.1` in place of `4.0.0` (at step 12, also move the `## [4.0.0]` section's text and entries
  into `## [4.0.1]` and remove the `[4.0.0]` heading and link, since 4.0.1 is then the first
  release on PyPI and its release notes must list them; its `docs/scaffold.md` removal is done;
  step 16's tag check then lists only `v4.0.0`), skip step 13 and steps 18 to 24, which are
  done, then do steps 25 to 29 for `v4.0.1`. `v4.0.0` then has no upload to PyPI and no GitHub
  Release.

Finish this step before step 27. The README is the project's description on PyPI, and 4.0.0's
page can't change once it is uploaded, so the README's links must pass this check before the
approval. The approval may then come after `release.yml`'s 45-minute wait, which step 27
handles.

### 27. Approve the `pypi` deployment

Approve the tag's `publish-pypi.yml` run as [After the tag](RELEASING.md#after-the-tag) step 1
says. `release.yml` waits up to 45 minutes from the tag push for the upload. If the wait has
passed, re-run the release run as [If a run fails](RELEASING.md#if-a-run-fails) says, once the
publish run has succeeded.

### 28. Check the release and install 4.0.0 from PyPI

Work through [After the tag](RELEASING.md#after-the-tag) steps 2 to 5 for `v4.0.0`. Then
check, in a fresh virtual environment, that 4.0.0 installs from PyPI:

```bash
python3 -m venv /tmp/pypi-check
/tmp/pypi-check/bin/pip install greenrobin-stocks==4.0.0
/tmp/pypi-check/bin/python -c 'import greenrobin_stocks; print(greenrobin_stocks.__version__)'
```

It prints `4.0.0`. If the publish or release run fails, follow
[If a run fails](RELEASING.md#if-a-run-fails).

### 29. Delete the dry-run branches

```bash
git ls-remote --heads origin 'dry-run/*'
git push origin --delete dry-run/4.0.0   # and each dry-run/4.0.0.devN listed
```

Until 4.0.0 is tagged, the branch marks the commit to tag; after it, the tag does.

## After the first release (optional for 4.0.0)

These steps give the project a second person who can release and recover it. No earlier step
waits on them.

### 30. Put the PyPI project under an organization

On PyPI, create an organization from Your organizations (<https://pypi.org/manage/organizations/>);
a PyPI admin approves each request. Add `greenrobin-stocks` to it, and give it two or more
owners, each with 2FA on. [PyPI's organization documentation](https://docs.pypi.org/organization-accounts/)
says how.

### 31. Give the repository a second admin

In Settings > Collaborators and teams, add the person, or change their role, to Admin. Check
first that they have 2FA on, since the organization doesn't require it. Only an admin may create
`v*` tags ([Cut a release](RELEASING.md#cut-a-release) step 8) or change the settings this file
sets. Once there are two, add them to the `pypi` environment's reviewers (step 22); Prevent
self-review can then be turned on.

### 32. Add the second admin to `.github/CODEOWNERS`

Open a pull request that adds their GitHub login to `.github/CODEOWNERS`'s `*` line, next to
`@JartanFTW`.

## When the first release is done

### 33. Delete this file

Once 4.0.0 is out and steps 30 to 32 are done or set aside, delete this file through a pull
request, with the paragraph at the top of RELEASING.md that points to it. None of this file's
steps recurs.

`tests/ci/test_release_docs.py` reads this file on every run, so the same pull request also
removes its `GOING_PUBLIC` constant and every check that reads the file through it: the
`GOING_PUBLIC.md` entry of the wait check, the `GOING_PUBLIC.md` case of the step-citation
check, the tests that plant a citation in a copy of this file, the tests of this file's step
order, and the test of the step number in `.lycheeignore`'s comment. Without them the test
fails on the missing file.
