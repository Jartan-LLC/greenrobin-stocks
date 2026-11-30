# Going public and the first release

The owner does these steps once, in this order, to take the repository public and publish
4.0.0, its first release on public PyPI. A step number alone, such as step 19, is a step of
this file; a step of [RELEASING.md](RELEASING.md) is cited with its section.

## Before the switch

### 1. Check that your PyPI and TestPyPI accounts have 2FA on

Sign in to [PyPI](https://pypi.org/manage/account/) and
[TestPyPI](https://test.pypi.org/manage/account/), two separate accounts, and check under
Account settings that two-factor authentication is on for each. Step 4 uploads to PyPI from
your account, step 19 registers a trusted publisher on TestPyPI and step 24 one on PyPI.

### 2. Set the repository's description, homepage and topics

```bash
gh repo edit Jartan-LLC/greenrobin-stocks \
  --description "<one-line description>" \
  --homepage https://jartan-llc.github.io/greenrobin-stocks/ \
  --add-topic <topic> --add-topic <topic>
```

`pyproject.toml`'s `description` is a starting point for the description. The homepage is the
docs site, which goes live at step 15. All three are the first thing a visitor sees once
step 5 makes the repository public.

### 3. Retire the greenseed index

Greenseed was the private index releases went to before trusted publishing. Nothing on `main`
reads its secrets any more, and none should exist once the repository is public. List every
place a `PRIVATE_PYPI_*` secret could be, by name only:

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
When the first listing already shows none, there is nothing to delete. Then, on the greenseed
index itself, remove the CI user the workflow uploaded as, or change its password.

Never upload a greenseed build, 3.4.1 to 3.4.16, to PyPI: the only upload before 4.0.0 is
step 4's placeholder, and 4.0.0 is built from its tag.

### 4. Hold the name on PyPI

The name must be yours on PyPI before the repository is public, because the public repository
shows the name to anyone, and
[a pending publisher doesn't reserve it](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/).
PyPI holds a name only once something is uploaded under it, and 4.0.0 can't be uploaded yet: it
waits for step 11's reviewer and step 15's link check, which need the repository public. So
upload a placeholder, version 0.0.0, which holds no code.

Check that the name is free:

```bash
curl -s -o /dev/null -w '%{http_code}\n' https://pypi.org/pypi/greenrobin-stocks/json
```

It must print `404`. If it prints anything else, someone else holds `greenrobin-stocks` on PyPI:
stop here; the package name is then the owner's decision.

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
`greenrobin_stocks-0.0.0.tar.gz`, with metadata only. On PyPI, under Account settings > API
tokens, add a token with the scope Entire account: a token scoped to one project needs the
project to exist. Upload with it from bash, pasting the token at the prompt so it stays out of
the shell history. In zsh, macOS's default shell, run `bash` first: zsh's `read -p` means
something else, so the token is never set.

```bash
read -rsp 'PyPI token: ' UV_PUBLISH_TOKEN && export UV_PUBLISH_TOKEN
uv publish dist/*
unset UV_PUBLISH_TOKEN
```

Then delete the token on PyPI. Yank 0.0.0: on
<https://pypi.org/manage/project/greenrobin-stocks/releases/>, choose Options next to 0.0.0,
then Yank, with the reason "Placeholder; the first release is 4.0.0". Installers skip a yanked
release unless it is pinned with `==`, so nobody installs the placeholder by accident. Your
projects (<https://pypi.org/manage/projects/>) now lists `greenrobin-stocks`.

## The switch

### 5. Make the repository public

In the repository's Settings > General > Danger Zone, choose Change visibility, then Make this
repository public, or run:

```bash
gh repo edit Jartan-LLC/greenrobin-stocks --visibility public --accept-visibility-change-consequences
```

It comes after steps 1 to 4 because what they set must hold from the moment the repository is
public. The switch also makes the Actions history and logs visible to everyone.

Until step 26 uploads 4.0.0, `pip install greenrobin-stocks`, which the README shows from the
switch on and the docs site from step 15, finds no version to install: installers skip step
4's yanked placeholder. Work through the steps up to step 26 without a long break.

## Right after the switch

Several of these settings are paid or refused on a private repository. Do them as soon as the
switch is made, before the release pull request.

### 6. Turn on secret scanning with push protection

In Settings > Advanced Security, turn on secret scanning and its push protection. On a
private repository both need GitHub Secret Protection, a paid license; on a public one they
are free. From then on, a push that contains a recognized secret is blocked.

### 7. Turn on Dependabot alerts and security updates

In Settings > Advanced Security, enable Dependabot alerts, then Dependabot security updates.
Both work on a private repository too. They come after the switch because each security update
opens a pull request that runs CI, and CI minutes cost money only while the repository is private
([CI](docs/scaffold.md#ci)). Once they are on, `dependabot-automerge.yml` merges minor and
patch security updates by itself, as it already merges version updates (step 14).

### 8. Turn on private vulnerability reporting

In Settings > Advanced Security, enable Private vulnerability reporting. GitHub offers it on
public repositories only. `.github/SECURITY.md` and the issue forms' contact link already point
at its form; until it is on, the form doesn't open and SECURITY.md's email fallback applies.

### 9. Require approval for workflow runs from all outside contributors

In Settings > Actions > General, under Approval for running fork pull request workflows from
contributors, select Require approval for all external contributors, then Save. The setting
applies to pull requests from public forks, and GitHub refuses it on a private repository.

### 10. Require actions pinned to a full-length commit SHA

In Settings > Actions > General, under Actions permissions, select Require actions to be pinned
to a full-length commit SHA, then Save. Every workflow already pins its actions. The setting
works on a private repository too. It comes after the switch because, once outside
contributors can open pull requests, it refuses a run that uses an action by tag instead of
leaving that to review.

### 11. Add a required reviewer to the `pypi` environment

In Settings > Environments > `pypi`, under Required reviewers, add yourself, then Save
protection rules. Leave Prevent self-review off while you are the only reviewer: with it on,
nobody could approve the run your own tag push starts, and the first upload would wait with
no one able to approve it. Keep Allow administrators to bypass configured protection rules off,
and keep the deployment policy that admits only `v*` tags. The first upload to PyPI must wait
for this review, and on the repository's GitHub Team plan
[required reviewers exist only on public repositories](https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments#required-reviewers).

### 12. Turn on CodeQL default setup

In Settings > Advanced Security, under CodeQL analysis, choose Set up, then Default, then
Enable CodeQL. Default setup needs a public repository or a paid GitHub Code Security license.

### 13. Turn off Wiki and Projects, and allow squash merges only

```bash
gh repo edit Jartan-LLC/greenrobin-stocks --enable-wiki=false --enable-projects=false \
  --enable-merge-commit=false --enable-rebase-merge=false
```

The same settings are in Settings > General, under Features and Pull Requests. The wiki and
projects are unused, and squash merges match the `main` ruleset's linear history. These work
on a private repository too, and no earlier step depends on them.

### 14. Decide whether Dependabot may approve its own pull requests

Settings > Actions > General > Workflow permissions > Allow GitHub Actions to create and
approve pull requests is on, so `dependabot-automerge.yml` approves and auto-merges each minor
or patch Dependabot pull request once its checks pass. Choose one:

- Keep it on: those updates merge without you.
- Turn it off, then Save: you review and merge Dependabot pull requests by hand.

The choice covers the weekly version updates, which already merge this way, and the security
updates step 7 turned on.

### 15. Check that the docs site deploys, then check its links

`pages.yml` skips its build and deploy while the repository is private, so the docs site is
first published after the switch. Start its first run and watch it:

```bash
gh workflow run pages.yml --ref main
gh run list --workflow pages.yml --limit 1
gh run watch <run ID> --exit-status
```

Check that <https://jartan-llc.github.io/greenrobin-stocks/> opens. Then, through a pull
request, remove the two patterns that `.lycheeignore` marks for removal at step 15, with their
comments. Left in, they keep the link check from finding dead links to the repository and the
docs site. Once the pull request is merged, run the link check and check that it finds no
broken links:

```bash
gh workflow run external-link-check.yml --ref main
gh run list --workflow external-link-check.yml --limit 1
gh run watch <run ID> --exit-status
gh issue list --state open --label broken-links
```

The last command must list no issue. If it lists one, fix the links it names through a pull
request and run the check again.

### 16. Remove the Actions-minutes paragraph from `docs/scaffold.md`

Through a pull request, remove the paragraph in `docs/scaffold.md`'s CI section that starts
"A private repository pays for Actions minutes", with the list of levers after it. It no longer
applies once the repository is public.

Merge this pull request and step 15's before step 17. The README is the project's description
on PyPI, and 4.0.0's page can't change once it is uploaded, so the README's links must pass
step 15's check before the release pull request.

## First release

### 17. Open and merge the release pull request

Follow [Cut a release](RELEASING.md#cut-a-release) steps 1 to 5 for version 4.0.0, and stop there. The pull
request's merge commit, on which step 5 saw CI pass, is the commit to tag; keep the pull
request's number for steps 20 and 25.

### 18. Create the `testpypi` environment

In Settings > Environments, choose New environment and name it `testpypi`. Under Deployment
branches and tags, choose Selected branches and tags and add the branch rule `dry-run/*`. Add no
reviewer and no secret. Check the policy:

```bash
gh api repos/Jartan-LLC/greenrobin-stocks/environments/testpypi/deployment-branch-policies \
  --jq '.branch_policies[] | [.name, .type] | @tsv'   # prints: dry-run/*  branch
```

`publish-pypi.yml`'s `publish-testpypi` job uploads from this environment, and TestPyPI's
publisher (step 19) trusts only this environment. Every rehearsal, the one
[Rehearsing on TestPyPI](RELEASING.md#rehearsing-on-testpypi) describes included, starts from a `dry-run/`
branch: a manual run on any other branch or tag fails at the environment before it uploads.
TestPyPI, like PyPI, [never accepts a file name twice](https://docs.pypi.org/publishing/troubleshooting/),
so a stray manual run on `main` would spend 4.0.0 there before the dry run.

### 19. Check the name on TestPyPI, then register TestPyPI's pending publisher

```bash
curl -s -o /dev/null -w '%{http_code}\n' https://test.pypi.org/pypi/greenrobin-stocks/json
```

It must print `404`. If it prints anything else, someone holds the name on TestPyPI and the dry
run can't upload under it: stop here; how to go on is the owner's decision.

On TestPyPI, open Your account > Publishing (<https://test.pypi.org/manage/account/publishing/>)
and add a pending publisher on the GitHub tab, with exactly these values:

| Field | Value |
|---|---|
| PyPI Project Name | `greenrobin-stocks` |
| Owner | `Jartan-LLC` |
| Repository name | `greenrobin-stocks` |
| Workflow name | `publish-pypi.yml` |
| Environment name | `testpypi` |

Register it just before the dry run:
[a pending publisher doesn't reserve the name](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/),
and someone else registering the name first voids it.

### 20. Start the dry run

Push a branch named `dry-run/4.0.0` at the release pull request's merge commit, then start
`publish-pypi.yml` by hand on it:

```bash
git fetch origin   # so the merge commit exists locally
sha=$(gh pr view <PR number> --json mergeCommit --jq .mergeCommit.oid)
git push origin "$sha":refs/heads/dry-run/4.0.0
gh workflow run publish-pypi.yml --ref dry-run/4.0.0
gh run list --workflow publish-pypi.yml --event workflow_dispatch --branch dry-run/4.0.0
gh run watch <run ID> --exit-status
```

`gh run list` prints nothing until GitHub has created the run; run it again until the run
appears. A manual run takes a branch or tag name, not a commit, and `main` can move between the
merge and the dry run, since Dependabot pull requests can merge by themselves (step 14). The
branch holds the commit still: it is the commit step 25 tags. The `refs/heads/` prefix is needed
to create a branch from a commit SHA.

The dry run doesn't exercise the GitHub Release step, which runs only on a `v*` tag, or the
`pypi` environment's reviewer; step 26 and step 27 cover them for 4.0.0.

### 21. Confirm the run's head commit

```bash
gh run view <run ID> --json headSha --jq .headSha
gh pr view <PR number> --json mergeCommit --jq .mergeCommit.oid   # the merge commit
```

The two must match. If they differ, the run is not the rehearsal: delete the branch
(`git push origin --delete dry-run/4.0.0`) and start again at step 20 from the merge commit. If
that run already uploaded 4.0.0 to TestPyPI, use the third case of step 23.

### 22. Check the dry run

Every check must pass:

- The run's head commit is the merge commit (step 21).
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

If a check fails, recover as step 23 says. Go on to step 24 only after a dry run passes every
check here.

### 23. Recover from a failed dry run

Choose the case by how far the upload got. Never delete a file or release from TestPyPI to
reuse its version, and never push a tag to rehearse: a `v*` tag always publishes to PyPI.

- Nothing reached TestPyPI (its page doesn't list 4.0.0): fix the fault through a pull request
  and wait for CI on its merge commit, as [Cut a release](RELEASING.md#cut-a-release) step 5 says. That
  merge commit becomes the commit to tag, and its pull request the one step 25 uses. Delete
  the old branch with `git push origin --delete dry-run/4.0.0`, then start again at step 20 with
  the new pull request's number.
- The upload failed or stopped part way: re-run the same run's failed jobs, which reuses its
  build, with `gh run rerun <run ID> --failed`. Don't start a new run: its rebuilt files can
  differ in bytes, and
  [an index never accepts a file name twice](https://docs.pypi.org/publishing/troubleshooting/).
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

  Find and watch the run as step 20 does, with this branch. Its head-commit check differs from
  step 21's: the head's parent is the commit to tag, and the diff lists only
  `src/greenrobin_stocks/__init__.py`:

  ```bash
  head=$(gh run view <run ID> --json headSha --jq .headSha)
  git rev-parse "$head^"   # prints the commit to tag
  git diff --stat "$sha" "$head"
  ```

  Then make step 22's checks with `4.0.0.dev1` in place of `4.0.0`. The tag still goes on the
  commit to tag, never on this branch.

Every case ends the same way: go on only after a dry run passes every check in step 22.

### 24. Register PyPI's trusted publisher

Do this step, step 25 and step 26 in one sitting, after the dry run passed.

On PyPI, open Your projects (<https://pypi.org/manage/projects/>), choose Manage next to
`greenrobin-stocks`, which step 4 created, then Publishing, and
[add a publisher](https://docs.pypi.org/trusted-publishers/adding-a-publisher/) on the GitHub
tab with step 19's values, except Environment name `pypi`; this form has no project name field.
It comes this late so that the first upload it allows is step 25's tag, behind step 11's
reviewer.

### 25. Run the live tests, the drift check and the final gate, then push the tag

Follow [Cut a release](RELEASING.md#cut-a-release) step 6, the live tests, the drift check and the
final-gate run, and step 7, the tag, for `v4.0.0`. 4.0.0 changes order placement, transfers,
login and the request path, so step 6's final-gate run applies to it. Step 7's `<PR number>`
is the pull request whose merge commit the passing dry run rehearsed, so the tag goes on that
commit whether or not `main` has moved since.

### 26. Approve the `pypi` deployment

The tag's `publish-pypi.yml` run waits at its `publish-pypi` job for step 11's review. Find the
run:

```bash
gh run list --workflow publish-pypi.yml --branch v4.0.0
```

On the run's page, choose Review deployments, select `pypi`, then Approve and deploy. Approve
within 45 minutes of the tag push: `release.yml` waits that long for the upload, and creates no
GitHub Release if it hasn't succeeded by then. If the wait has passed, re-run the release run as
[If a run fails](RELEASING.md#if-a-run-fails) says, once the publish run has succeeded.

### 27. Check the release and install 4.0.0 from PyPI

Work through [After the tag](RELEASING.md#after-the-tag) for `v4.0.0`: both runs, the notes, PyPI's page
and the Release's two files. Then check, in a fresh virtual environment, that 4.0.0 installs
from PyPI:

```bash
python3 -m venv /tmp/pypi-check
/tmp/pypi-check/bin/pip install greenrobin-stocks==4.0.0
/tmp/pypi-check/bin/python -c 'import greenrobin_stocks; print(greenrobin_stocks.__version__)'
```

It prints `4.0.0`. If the publish or release run fails, follow
[If a run fails](RELEASING.md#if-a-run-fails): a tag is never moved or reused, and a file on PyPI is never
overwritten.

### 28. Delete the dry-run branches

```bash
git ls-remote --heads origin 'dry-run/*'
git push origin --delete dry-run/4.0.0   # and each dry-run/4.0.0.devN listed
```

Until 4.0.0 is tagged, the branch marks the commit to tag; after it, the tag does.

## After the first release (optional for 4.0.0)

These steps give the project a second person who can release and recover it. No earlier step
waits on them.

### 29. Put the PyPI project under an organization

On PyPI, create an organization from Your organizations (<https://pypi.org/manage/organizations/>);
a PyPI admin approves each request. Add `greenrobin-stocks` to it, and give it two or more
owners, each with 2FA on. [PyPI's organization documentation](https://docs.pypi.org/organization-accounts/)
says how.

### 30. Give the repository a second admin

In Settings > Collaborators and teams, add the person, or change their role, to Admin. Check
first that they have 2FA on, since the organization doesn't require it. Only the admin role
may create `v*` tags under the tag ruleset ([Cut a release](RELEASING.md#cut-a-release) step 7), and only
an admin can change the settings this file sets. Once there are two, add them to the `pypi`
environment's reviewers (step 11); Prevent self-review can then be turned on.

### 31. Add the second admin to `.github/CODEOWNERS`

Once the second admin is named, open a pull request that adds their GitHub login to
`.github/CODEOWNERS`'s `*` line, next to `@JartanFTW`.

## When the first release is done

### 32. Delete this file

Once 4.0.0 is out and steps 29 to 31 are done or set aside, delete this file through a pull
request, with RELEASING.md's opening paragraph that points to it: every step in it is done
once.
