# Contributing

Ideas, questions and bug reports are welcome as
[issues](https://github.com/FilipeFantini/enlightenviz/issues), and so are pull requests.
The most useful thing today is to build the site of your own dbt project and say where it
doesn't fit. What is planned is in the [design](docs/design.md).

Before writing something large, open an issue. The scope is small on purpose, and it would
be a pity to do work that ends up outside it.

A vulnerability goes through [SECURITY.md](SECURITY.md), not an issue.

## Workflow

1. One branch and one pull request per change, from `main`. Commit titles follow
   [Conventional Commits](https://www.conventionalcommits.org), such as
   `docs(design): add the metric page`.
2. The description says what changes, why, how it was checked (the command and its real
   result) and what was not checked.
3. A fix for a defect that reached `main` links the pull request that introduced it, and
   says which check now catches it, or why none can. That is how the reviewer is measured.
4. It merges, squashed, when the required checks pass. One of them is a
   [reviewer](.claude/agents/reviewer.md), an agent that did not write the change and posts
   its verdict on the pull request.

**From a fork,** `agent review` fails on purpose, because it holds a credential. I read the
change myself and bring your commits, with your name on them, to a branch here.

Agents also follow [`AGENTS.md`](AGENTS.md).

## Checks

| Check | What it stops | Required |
|---|---|---|
| `secret scan` | A credential anywhere in the history (gitleaks) | yes |
| `doc links` | A link to a file or a heading that does not exist (lychee) | yes |
| `code` | Format, lint (complexity over 15 in a function included), types, tests in Python 3.11 and 3.14, a third runtime package, and a known vulnerability in one of the two | yes |
| `example` | The finance example, drawn by the real dbt and dbt Charts, failing in Chromium, Firefox or WebKit. A hostile board leaving its frame is one of the failures | yes |
| `agent review` | A defect the other checks cannot see. Markdown alone is not reviewed, except the design and the agents' instructions | yes |
| CodeQL | Unsafe patterns in the workflows | no: it does not run on Dependabot's pull requests |

The two that run code are scripts, and only need Docker:

```
dev/check.sh          # `code`; with --fix, it corrects the format first
dev/example.sh        # `example`: the finance example, in examples/finance/dist/public,
                      # and dbt's jaffle-shop
```

A check says how to fix what it found. Coverage is measured, not enforced: a percentage is
easy to reach with tests that prove nothing.

## A release

1. A pull request raises `version` in `pyproject.toml`.
2. The tag, `v` and the version, goes on its commit in `main`. The workflow `release` builds
   the package with [`dev/package.sh`](dev/package.sh), publishes it on
   [PyPI](https://pypi.org/project/enlightenviz/), and then on GitHub with its bill of
   materials: the list of what it installs, in CycloneDX.

Nobody holds a password for PyPI: it accepts the package from that workflow alone, by a
short-lived proof of identity that GitHub signs. The same proof signs the files, so anyone
can see which commit they were built from:

```
gh attestation verify enlightenviz-*.whl -R FilipeFantini/enlightenviz
```

## Repository settings

These live on GitHub, not in a file. They are listed so that a change to them is noticed.

| Setting | State |
|---|---|
| Ruleset on `main` | Pull request, the five required checks, and review threads resolved; no force push, no deletion, nobody bypasses it |
| Pages | Published by the workflow `demo`, only from `main` |
| Environment `pypi` | Only for tags that start with `v` |
| Merge | Squash only, auto-merge allowed; the branch is deleted |
| Secret scanning, push protection | On |
| Dependabot | Alerts and security updates on; [weekly updates](.github/dependabot.yml) of the actions, the Python packages and the images of the Dockerfiles |
| CodeQL default setup | On, for the workflows |
| Private vulnerability reporting | On |
| Actions | Pinned by full commit; the token only reads, except that `agent review` comments on pull requests, `demo` publishes to Pages and `release` creates the release; a run from any outside contributor waits for approval, except `agent review`, which stops at a fork |
| Actions policy | `pull_request_target`, which GitHub blocks in public repositories, is allowed for `agent-review.yml` alone |
