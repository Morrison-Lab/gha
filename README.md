# Morrison-Lab/gha

Central, reusable GitHub Actions for the R-package and Quarto repositories
of the [Morrison Lab](https://github.com/Morrison-Lab) and its collaborators,
such as [UCD-SERG](https://github.com/UCD-SERG).
Modeled on
[`r-lib/actions`](https://github.com/r-lib/actions) and
[`easystats/workflows`](https://github.com/easystats/workflows): repos call a
reusable workflow with a tiny stub instead of carrying their own copy.

This repo is public, so a repository of any owner can call it.

## How it works

Each capability is shipped as two layers:

- **Composite action** (e.g. `check-bibliography-dois/action.yml`) -- bundles the
  real steps and any helper script. Referenced as
  `Morrison-Lab/gha/<name>@vN` (the major tag that capability currently
  recommends -- see [Versioning](#versioning) below).
- **Reusable workflow** (`.github/workflows/<name>.yml`, `on: workflow_call`) --
  wraps the composite, declares permissions, and checks out the caller's repo.
  This is what consumer repos target.

A consumer repo adds a small caller stub (see [`examples/`](examples)):

```yaml
name: Check Bibliography DOIs
on:
  push: { branches: [main] }
  pull_request:
  workflow_dispatch:
permissions: {}

jobs:
  check:
    permissions:
      contents: read
    uses: Morrison-Lab/gha/.github/workflows/check-bibliography-dois.yml@v3
```

Pin to the major tag that capability currently recommends (`@v3` in the
example above) -- see [Versioning](#versioning) below for the full breakdown,
since it varies per capability rather than defaulting uniformly to `@v1`. Do
not reference `@main` from consumers.

## Available reusable workflows

The [Workflows page](https://morrison-lab.github.io/gha/workflows.html) lists every reusable workflow
with its purpose and key inputs.
The site writes that table from the workflows and their reference pages each time it renders,
so this file keeps no copy of it ([#1862](https://github.com/Morrison-Lab/gha/issues/1862)).
In a checkout, `examples/<name>.yml` is a workflow's caller stub,
and `website/reference/<name>.qmd` describes the workflow and its inputs.

**Choosing the runner.**
Every `check-*` and `lint-*` workflow that takes no secrets,
plus `check-secrets.yml`, `cleanup-pr-previews.yml` and `annotation-gate-run.yml`,
accepts a `runs-on` input (default empty: the caller's `CI_RUNNER` variable if set, else `ubuntu-latest`),
so a private repository that sets `CI_RUNNER` to its self-hosted label runs every gha job there
while GitHub-hosted minutes are unavailable.
gha ignores `CI_RUNNER` for a public repository's events (it reads `github.event.repository.private`),
but leave it unset at the repository and the organization level in every public repository anyway.
The build workflows `preview.yml`, `preview-deploy.yml` and `quarto-publish.yml`
accept it too, for every job they run.
`preview.yml` and the build job of `quarto-publish.yml` read a `CI_RUNNER_HEAVY` variable before `CI_RUNNER`,
so a private repository can send its renders to a different runner label ([#1563](https://github.com/Morrison-Lab/gha/issues/1563)).
When a private repository's `CI_CLUSTER_RENDER` variable is `true`, those two jobs render on the cluster even if the caller leaves `cluster-render` off,
and read `CI_RUNNER_CLUSTER` (the submit-only runners' label) before `CI_RUNNER_HEAVY`.
The variable never applies with `use-renv` or `setup-chrome`, which the cluster image lacks, or to a preview PR labelled `preview:runner`,
and a repository opts out by setting its own `CI_CLUSTER_RENDER` to `false` ([#2007](https://github.com/Morrison-Lab/gha/issues/2007)).
`CI_CLUSTER_CHECK` does the same for the cluster jobs of `r-cmd-check.yml` and `test-coverage.yml`,
and for the build of `pkgdown.yml`,
which run in the R-package image named by `CI_CLUSTER_RPKG_IMAGE` and `CI_CLUSTER_RPKG_IMAGE_FILE`
([#1640](https://github.com/Morrison-Lab/gha/issues/1640)).
To keep every cluster job off a node where jobs start and then hang,
put the node's full name, such as `c-0-0.cluster.cs.wwu.edu`, in the organization variable `CI_CLUSTER_EXCLUDE_NODES`.
Separate several names with spaces or commas.
Each organization needs its own copy, because a workflow reads the variables of the repository that calls it.
A repository's own variable of that name replaces the organization's list
([#2312](https://github.com/Morrison-Lab/gha/issues/2312)).
A workflow that calls the `condor-batch` or `student-copy-render` action itself sets `CONDOR_EXCLUDE_NODES` in its job's `env:`.
When the cluster job of `r-cmd-check.yml` runs, its matrix drops the `ubuntu-*` cells of `config`,
so only the macOS and Windows cells run on hosted machines.
Never point a public repository at a self-hosted runner,
because a pull request from a fork can run arbitrary code on it
([#1167](https://github.com/Morrison-Lab/gha/issues/1167)).

## Permissions

A called reusable workflow cannot hold more `GITHUB_TOKEN` permissions than the
caller grants, and most repos default to a **read-only** token. So workflows
that need to write must have the **caller** grant it on the calling job:

- `check-links` (opens an issue on `main` failures) → grant `issues: write`,
  `pull-requests: read`, `contents: read`.
- `report-failure` (files or updates the issue tracking a failing workflow) →
  grant `issues: write` on the reporting job only; the job it watches keeps
  its own permissions.
- `report-main-failure` (re-runs an infrastructure failure once, otherwise
  files or updates the issue tracking a failing workflow) → grant
  `issues: write` and `actions: write` on the reporting job only.
- `pr-ci-watchdog` (dispatches missing PR CI and comments on the PR) → grant
  `actions: write`, `issues: write`, `checks: read`, `pull-requests: write`,
  `contents: read`.
- `triage-backlog` (adds priority labels to open issues) → grant
  `issues: write`, for a dry run too.
- `summary` (comments on issues, runs Claude through `claude-code-action`) → grant `issues: write`,
  `contents: read`; pass `secrets: inherit` for `CLAUDE_CODE_OAUTH_TOKEN`.

- A workflow whose jobs only read needs only `contents: read`.
  The [Permissions page](https://morrison-lab.github.io/gha/permissions.html) lists those workflows,
  written from their own `permissions:` blocks each time the site renders.
  Grant it on the calling job all the same, as the stubs do:
  zizmor and CodeQL flag a caller with no `permissions:` block.
  `test-coverage` additionally takes an optional `CODECOV_TOKEN` secret, and
  `cursor-code-review` a `CURSOR_API_KEY` secret, each passed through the
  caller's `secrets:` block.
- `update-snapshots` (pushes the snapshot-update commit back to the branch) →
  grant `contents: write`.
- `quarto-publish` (deploys to the `gh-pages` branch, which Pages serves) →
  grant `contents: write`, and set Settings → Pages → Source = "Deploy from a
  branch", branch `gh-pages` / `(root)` once. Grant `contents: write` even with
  `deploy: false` -- the deploy job is part of the workflow, so the caller must
  grant its permissions even when it is skipped.
- `pkgdown` (deploys to `gh-pages`) → grant `contents: write`, also with
  `deploy: false`, and set the same Pages source once.
- `altdoc-multiversion-docs` (deploys to `gh-pages` and comments PR previews)
  → grant `contents: write` and `pull-requests: write`,
  and set Settings → Pages → Source = "Deploy from a
  branch", branch `gh-pages` / `(root)` once.
- `claude` (pushes branches, opens PRs, dispatches the review workflow) → grant
  `contents: write`, `pull-requests: write`, `issues: write`, `id-token: write`,
  `actions: write`, and add either the `CLAUDE_CODE_OAUTH_TOKEN` or
  `ANTHROPIC_API_KEY` secret.
  - **Optional:** if Claude will edit files under `.github/workflows/`, also add
    a `WORKFLOW_TOKEN` secret (a PAT or GitHub App token with `contents:write` +
    `workflows:write`). The integrated `GITHUB_TOKEN` cannot push workflow-file
    changes --
    GitHub rejects them without the `workflows` scope. Repos that never

    touch `.github/workflows/` can omit it; pushes fall back to `GITHUB_TOKEN`.
    Note that, unlike `GITHUB_TOKEN`, a PAT/App-token push **does** trigger other
    `push`-based workflows, so enabling `WORKFLOW_TOKEN` can set off extra CI runs.
    When the secret is absent and Claude does edit a workflow file, the rejected
    push is reported as an error naming this secret, and Claude's commits are
    posted to the thread as a `git format-patch` so they survive the run.
  - **Optional:** set `checkout-submodules: true` so Claude can read submodule
    contents. Public submodules clone anonymously; private ones additionally need
    a `SUBMODULES_TOKEN` secret.
- `gemini` (pushes branches, opens PRs, dispatches the review workflow) → grant
  `contents: write`, `pull-requests: write`, `issues: write`, `id-token: write`,
  `actions: write`, and add the `GEMINI_API_KEY` secret.
  - **Optional:** if Gemini will edit files under `.github/workflows/`, also add
    a `WORKFLOW_TOKEN` secret.
  - **Optional:** set `checkout-submodules: true` so Gemini can read submodule
    contents. Public submodules clone anonymously; private ones additionally need
    a `SUBMODULES_TOKEN` secret.
- `claude-code-review` (read-only review) → grant `contents: read`,
  `pull-requests: write`, `issues: write`, `actions: read`,
  `checks: read` (required by the model job as of `@v3`),
  and either the `CLAUDE_CODE_OAUTH_TOKEN` or `ANTHROPIC_API_KEY` secret.
  The model job's `GITHUB_TOKEN` has no write scopes
  (`contents` / `pull-requests` / `issues` / `actions` / `checks: read`);
  write is confined to jobs that never run the model
  (`gather-context` stashes reviewers and posts
  the early dispatch notice; `post-review` downloads the review artifact
  and comments) (gha#580).
  `actions: read` is required on the caller: a `permissions:` block sets
  unspecified scopes to none, and `post-review` needs it to download the
  packed artifact.
  The reviewer is denied the `github_ci` MCP server and the other tools
  that read CI state, because it reviews the PR's content, not CI
  (gha#2332).
  Grant `checks: read` whichever tag you pin.
  `actions: read` covers workflow runs but not
  `GET .../commits/{ref}/check-runs`,
  so without `checks: read` the reviewer's check-status reads fail with
  HTTP 403 and a clean diff can be reported as blocked
  (ucdavis/bcs#964).
  The model job briefly lost this scope on `@v2`: a called workflow
  cannot request a permission its caller lacks, so the run ends in
  `startup_failure` before any job begins, and `@v2`'s original grant of
  `checks: read` on the model job broke startup for 17 of the 18
  repositories pinning this workflow at `@v2` that had not yet added the
  caller-side grant above
  ([gha#831](https://github.com/Morrison-Lab/gha/issues/831)).
  Dropping the scope from the model job un-broke those callers but
  reopened the 403 for everyone -- which is what
  [`v3`](https://github.com/Morrison-Lab/gha/issues/833) fixes by
  reinstating it there, now that the caller-side grant above is
  established practice.
  Keep granting `checks: read` regardless:
  it is optional at `@v2`
  (which no longer requests it, per gha#832)
  but required by the model job at `@v3`.
  A Dependabot bump from `@v2` to `@v3` is where a missing grant shows up,
  and it shows up as an absence:
  the bumped run ends in `startup_failure`,
  so the PR carries no review check at all rather than a red one.
  Add `checks: read` to the caller job in that same PR before merging it
  ([gha#1006](https://github.com/Morrison-Lab/gha/issues/1006);
  measured on Morrison-Lab/mds#78).

  - **Optional:** set `checkout-submodules: true` so the reviewer can read
    submodule contents instead of reporting them as uninitialized. Public
    submodules clone anonymously; private ones additionally need a
    `SUBMODULES_TOKEN` secret.

- `cursor-code-review` (queues a Cursor Bugbot review) is read-only, above,
  but does need the `CURSOR_API_KEY` secret (Enterprise, `admin:*` scope).
  Bugbot posts with the Cursor GitHub App, so this workflow needs no write
  permission on the PR.

- `opencode-code-review` (read-only OpenCode PR review) → grant `contents: read`,
  `pull-requests: write`, `issues: write`, and set an `OPENCODE_API_KEY`
  secret (an [OpenCode Zen](https://opencode.ai/zen) API key; free-tier
  models are available, but a private repository's default model needs an
  [OpenCode Go](https://opencode.ai/docs/go) subscription).
  Without the secret, reviews skip gracefully with a warning comment on each
  PR.
  The agent runs with edit/bash/webfetch/websearch denied, reads the diff as an
  attachment and the checkout for context, and posts its review through the
  workflow -- it never touches git or `gh`.

  - **Optional:** set `checkout-submodules: true` so the reviewer can read
    submodule contents instead of reporting them as uninitialized.
    Public submodules clone anonymously; private ones additionally need a
    `SUBMODULES_TOKEN` secret.

- `ai-code-review` (selects the first available AI reviewer and dispatches its
  review workflow) → grant `contents: read`, `pull-requests: read`,
  `issues: read`, `actions: write`, and pass the secrets of whichever agent
  review workflows are installed (see
  [`examples/ai-code-review.yml`](examples/ai-code-review.yml)).
  `issues: read` is required since the delivery classifier's comment scan
  landed ([gha#638](https://github.com/Morrison-Lab/gha/pull/638));
  a caller missing it fails at parse time with no API-visible diagnostic
  ([gha#685](https://github.com/Morrison-Lab/gha/issues/685) -- see
  [Widening permissions is a breaking change](#widening-permissions-is-a-breaking-change) under Versioning below).

- `gemini-code-review` (posts the Gemini review) → grant `contents: read`,
  `pull-requests: write`, `issues: write`, `id-token: write`, and the
  `GEMINI_API_KEY` secret.

  - **Optional:** set `checkout-submodules: true` so the reviewer can read
    submodule contents; private submodules additionally need a
    `SUBMODULES_TOKEN` secret.

- `antigravity-code-review` (posts the Antigravity review) → grant
  `contents: read`, `pull-requests: write`, `issues: write`,
  `id-token: write`, and the `GEMINI_API_KEY` secret.

  - **Optional:** set `checkout-submodules: true` so the reviewer can read
    submodule contents; private submodules additionally need a
    `SUBMODULES_TOKEN` secret.

- `small-model-agent` (posts the small-model agent's PR comment) → grant
  `contents: read`, `pull-requests: write`.

- `claude-manage-project` (files issues and updates the project board) →
  grant `contents: read`, `issues: write`, `repository-projects: write`, and
  add the `CLAUDE_CODE_OAUTH_TOKEN` secret (required).

- `opposition-research` (mines competitor feature demand and files opportunity
  issues) → grant `contents: read`, `issues: write`, and pass either
  `CLAUDE_CODE_OAUTH_TOKEN` or `ANTHROPIC_API_KEY`.

- `check-dependency-updates` (audits dependencies and files update issues) →
  grant `contents: read`, `issues: write`, and pass either
  `CLAUDE_CODE_OAUTH_TOKEN` or `ANTHROPIC_API_KEY`.

- `preview-deploy` (deploy half, pushes `gh-pages` + comments) → grant
  `contents: write`, `pull-requests: write`, `actions: read`.
  The `preview` build half is read-only, above.

- `check-equation-renders` downloads the build artifact, so a caller that
  narrows below the read-only default token still needs `actions: read`
  alongside `contents: read`.

- `check-slide-overflow` downloads the build artifact and comments on the PR,
  so grant `contents: read`, `actions: read`, and `pull-requests: write`.

- `check-pdf-margins` downloads the build artifact and comments on the PR,
  so grant `contents: read`, `actions: read`, and `pull-requests: write`.

- `check-accessibility` downloads the build artifact and comments on the PR,
  so grant `contents: read`, `actions: read`, and `pull-requests: write`.

- `check-news` reads the PR's labels live for its skip-label exemption, so a
  caller that narrows below the read-only default token still needs
  `issues: read` and `pull-requests: read` alongside `contents: read`.

- `version-check` reads the PR's labels live for its `no version increment`
  exemption, so a caller that narrows below the read-only default token still
  needs `pull-requests: read` alongside `contents: read`.
  Not `issues: read`: that scope alone returned 403 on the same call
  ([gha#724](https://github.com/Morrison-Lab/gha/issues/724)), because GitHub
  authorizes a label read on an issue object that is a pull request against
  the pull-requests permission.

- `cleanup-pr-previews` (commits deletions to `gh-pages` and queries
  workflow runs to verify deployment before pruning) → grant
  `contents: write`, `pull-requests: read`, `actions: read`.
- `bump-submodule`, `sync-shared-fragments`, `sync-upstream` (open a PR) → grant
  `contents: write`, `pull-requests: write`, and enable Settings → Actions →
  General → "Allow GitHub Actions to create and approve pull requests" so the
  integrated `GITHUB_TOKEN` can open the PR. For private submodules,
  `bump-submodule` also needs a `SUBMODULES_TOKEN` secret; `sync-upstream` takes
  an `UPSTREAM_TOKEN` for a private upstream. Add a `WORKFLOW_TOKEN` only to push
  to a protected branch; otherwise pushes fall back to `GITHUB_TOKEN`.
- `request-dependabot-review` (requests a reviewer on the PR) → grant
  `pull-requests: write`.
- `bump-dev-version` (opens/auto-merges a PR) → grant `contents: write`,
  `pull-requests: write`, and the same "Allow GitHub Actions to create and
  approve pull requests" setting as above; enable "Allow auto-merge" too for
  its default `auto-merge: true`. Add a `WORKFLOW_TOKEN` to push to a protected
  branch, and -- when `auto-merge` runs against required status checks -- to let
  the bump PR's checks run so it can merge at all (a `GITHUB_TOKEN`-authored PR's
  checks never report; see the reference page).
  A fine-grained PAT needs **Pull requests: Read and write** on that secret in
  addition to **Contents: write**.
  The workflow probes pull-request write access before any bump work.
  Its `version-check` counterpart is read-only, above.

The stubs in [`examples/`](examples) already include the right `permissions:`
blocks -- copy them as-is.

The two Claude workflows are a pair: an `@claude review` mention (or any commit
Claude pushes) routes through `claude.yml`, which dispatches `claude-code-review.yml`
via `workflow_dispatch`. Install both, and keep the review stub named
`claude-code-review.yml` (or set `claude.yml`'s `review-workflow-file` input to
match) so the dispatch resolves.

The `examples/claude-code-review.yml` stub defaults to this mention-triggered
path only (no automatic `pull_request` trigger).
Add `pull_request` in that stub if you want automatic review on each PR update
(note that GitHub suppresses `pull_request` runs for PRs with merge conflicts; gha#859).

Do not declare a `concurrency:` block reusing the callee's group in caller
stubs for review workflows (`claude-code-review.yml`,
`gemini-code-review.yml`, `antigravity-code-review.yml`,
`cursor-code-review.yml`, `opencode-code-review.yml`, `ai-code-review.yml`).
The reusable workflows manage per-PR concurrency internally on their review
jobs.
A caller block with a PR-scoped group name deadlocks GitHub Actions against
the nested job's group and cancels the run
([gha#437](https://github.com/Morrison-Lab/gha/issues/437)).
Both caller placements do it -- a top-level block, and one on the calling
job itself.
`audit_example_concurrency.py` checks these groups across their candidate
evaluated runtime values, flagging callers that declare colliding PR-scoped
group names ([gha#822](https://github.com/Morrison-Lab/gha/issues/822)).
The same rule covers the gh-pages family (`quarto-publish.yml`, whose deploy job declares `group: gh-pages-main`,
`cleanup-pr-previews.yml`,
`altdoc-multiversion-docs.yml`), whose deploy or cleanup job declares
`group: gh-pages`:
a caller-level `concurrency: { group: gh-pages }` deadlocks the same way,
and there the job fails with no runner, no steps, and no log, so the site
silently stops publishing
([gha#809](https://github.com/Morrison-Lab/gha/issues/809)).
`audit_example_concurrency.py` fails `_selftest.yml` when any stub under
`examples/` (or dogfood caller under `.github/workflows/`) declares a group
its called workflow already declares -- on either side's two placements,
so the stub's top level or its calling job against the callee's jobs or the
callee's own top level.
Expressions inside `${{ }}` are evaluated across ternary and fallback
branches, catching both literal constant collisions and expression-valued
collisions like review-family stubs and multiversion docs.

You can also start a review **directly**, without waking the `@claude` agent, by
commenting `/review` at the start of a PR comment -- but that path is opt-in:
enable the `issue_comment` trigger in `examples/claude-code-review.yml` first.
Then `claude-code-review.yml` listens for that comment and re-dispatches its own
`workflow_dispatch` review of the PR, and it works for
`OWNER`/`MEMBER`/`COLLABORATOR` commenters once the workflow is on your default
branch (widen the caller `if:` with a bot-login allowlist if a GitHub App such
as `cursor[bot]` should be able to post `/review`.
App comments usually have `author_association: NONE`.
It's a slash command rather than an `@claude review` mention on
purpose: any `@claude` substring would also trigger `claude.yml`, so the slash
command keeps the direct path independent.

For `@claude` / `@claude review` from an App bot, pass the same logins to
`claude.yml`'s `trusted-bot-logins` input **and** mirror them in the caller
job `if:` -- the reusable gate alone never runs if the caller skips first.

That reasoning holds only while `claude.yml` is enabled.
If you have switched the agent **off**, nothing answers `@claude` at all, and a
mention produces a one-second run with every job skipped and no comment posted.
In that case do two things, not one: enable the `issue_comment` trigger in the
stub, and set the repository variable `CLAUDE_AGENT_DISABLED` to `true`.
`dispatch-on-comment` only ever runs on an `issue_comment` event, so the
variable on its own changes nothing, and you get the same silence.
With both in place the stub accepts `@claude review` alongside `/review`.
Leave the variable unset whenever the agent is live, or both workflows answer
the same mention and dispatch two paid reviews of possibly different heads.

## Claude session visibility

GHA sessions (both `claude.yml` and `claude-code-review.yml`) run as headless
CI jobs and **cannot be remote-controlled or observed** from the
[claude.ai](https://claude.ai) web interface. The CLI's "Join session" feature
requires a live interactive terminal; `anthropics/claude-code-action` has no
parameter to enable it, and GitHub Actions runners don't expose that hook.

The table below lists what is available instead. Its "Action argument" column
gives the argument passed to `anthropics/claude-code-action`; these are **not**
caller-facing `workflow_call` inputs unless the "Caller-configurable?" column
says so.

| Feature | Action argument | Caller-configurable? |
|---|---|---|
| Live progress tracking comment on the PR | `track_progress` | No -- forced off (gha#580). Tag mode posts during the model turn, which needs a writable token in that job. The `track-progress` input is still declared so existing callers do not fail at the call gate, but it is ignored. The posting job submits the summary after the model finishes. Not used in `claude.yml`. |
| Full Claude SDK output in the job log | `show_full_output` | Yes -- driven by the `show-full-output` input of `claude-code-review.yml` (note the hyphen; off by default, turn on to diagnose silent auth / quota failures). Not surfaced in `claude.yml`. |
| Resume a prior session | `session_id` (internal step output of `anthropics/claude-code-action`) + `--resume` in `claude_args` | No -- neither reusable workflow declares `session_id` as a `workflow_call` output, so session resume is not available to consumers of `claude.yml` or `claude-code-review.yml`. |
| Dollar cost of the run | n/a (action *output*, not an argument) -- `total_cost_usd` on the execution output's `result` event | Yes, indirectly -- verified against `anthropics/claude-code-action` v1.0.162 (the SHA this repo pins): `src/entrypoints/format-turns.ts` writes the cost only to `GITHUB_STEP_SUMMARY`, and `src/github/operations/comment-logic.ts`'s comment builder receives `total_cost_usd` but never reads it when composing the comment. Both workflows extract that output and post it in a comment instead, gated on the `report-cost` input (default `true`). |

## PHI scanning (`check-phi`)

`check-phi` is a **heuristic tripwire, not a HIPAA compliance tool.** It flags
patterns that should almost never be committed -- US Social Security numbers,
medical record numbers, dates of birth, study/participant identifier literals,
and PHI-suggestive column headers in
delimited data files (`.csv`/`.tsv`/`.psv`) -- so a human reviews before the
data merges. It is tuned for high precision (few false positives), so it will
miss free-text PHI such as patient names. The `phone` and `email` detectors
exist but are **off by default** (too noisy in source); enable them via the
`detectors` input.

- **Diff-scoped on PRs.** Only lines *added* by the PR are scanned, so existing
  fixtures don't re-trip the check on unrelated edits. `push` runs scan the
  whole tracked tree (`git ls-files`).
- **Values are never printed.** A leaked identifier in a CI log is still a leak,
  so findings report only `file:line:col` and the detector name -- never the
  matched text. Findings appear as inline annotations on the PR.
- **Suppressing false positives** (e.g. synthetic test data): add a `phi-allow`
  comment on the line, or list a regex matching the value in an allowlist file
  (defaults to `.github/phi-allowlist.txt` when present; override with the
  `allowlist-file` input). Use `fail: false` to downgrade to warnings.

## Secret scanning (`check-secrets`)

`check-secrets` is `check-phi`'s counterpart for **credentials**.
`check-phi` detects identifiers and has no notion of a password or a token,
so a committed credential passes it cleanly.
This one runs [gitleaks](https://github.com/gitleaks/gitleaks) over the
repository,
catching API tokens, private keys, and high-entropy password assignments.

It shares `check-phi`'s stance in most respects,
and departs from it in three that matter.

- **It scans history, not the diff.**
  Every other check here is diff-scoped,
  so a fixture committed long ago does not re-trip it.
  That is the wrong default for a credential:
  a secret committed and then removed in a later commit is still exposed,
  because the orphaned commit stays fetchable through the GitHub API until
  the repository is garbage-collected.
  So the caller must check out with `fetch-depth: 0`,
  and a shallow clone is **refused** rather than reported clean on a partial
  scan.
  The scan reaches further than "history" suggests, too:
  gitleaks defaults to `git log -p -U0 --full-history --all`,
  so it covers **every ref** the checkout holds rather than only `HEAD`'s
  ancestry.
  A finding can therefore name a commit that is not an ancestor of the PR's
  own head,
  which is right for a credential -- an exposed one is exposed wherever it
  sits.
  Narrow it with `log-opts` only deliberately.
- **It blocks by default** (`fail: true`),
  where non-blocking prose checks only annotate.
  A leaked credential is not a style nit.
- **Its `paths-ignore` patterns are Go regexes, not globs**,
  because they become gitleaks allowlist entries directly,
  and gitleaks matches them **unanchored**.
  So `docs` suppresses every path containing that substring,
  `mydocs-secrets.env` included;
  anchor with `^` when that matters.
  Write `tests/fixtures/`, not `tests/fixtures/**`.
  The two glob forms fail differently, which is why the check warns rather
  than trusting you to notice:
  `**` does not compile, since Go rejects nested repetition,
  but a trailing `/*` is a perfectly valid regex that silently widens the
  match.

Otherwise it behaves as `check-phi` does.
**Values are never printed** -- a credential in a CI log is still a
credential -- so findings report only the rule, `file:line`, and the commit.
Suppress a false positive with a `gitleaks:allow` comment on the line,
a fingerprint in a `.gitleaksignore` file,
a regex in the `allowlist-file`
(defaults to `.github/secrets-allowlist.txt` when present;
one regex per line, and a comma there is regex syntax rather than a
separator, so a `{16,20}` quantifier is safe),
or a path in `paths-ignore`.
A line in `.github/workflows/` or `.github/actions/` setting the
`exclude-keys` or `bib-exclude-keys` input of gha's own bibliography checks is
always suppressed, since the `generic-api-key` rule reads a BibTeX key there as
a credential (gha#2113).
Site-specific credential formats the default ruleset does not know go in a
gitleaks TOML named by the `config` input (`.gitleaks.toml` by default),
which the generated config extends rather than replaces.

Two limits worth stating plainly.

**It complements GitHub's native secret scanning; it does not replace it.**
That is a repository setting,
it evaluates pushes rather than running as a PR check,
and no reusable workflow can supply it.
Enable both.

**Neither substitutes for rotating an exposed credential.**
Rewriting history does not un-expose one.
Treat any value this check names as compromised,
and rotate it before doing anything else.

### Why not `gitleaks/gitleaks-action`

The vendor's own action is proprietary:
its `action.yml` carries a commercial EULA header,
and its README states `GITLEAKS_LICENSE` is "required for organizations,
not required for user accounts".
Every consumer of this repo is an organization.
The gitleaks **CLI** is MIT,
so the composite installs the official release binary instead.
Integrity comes from one pinned constant:
the release's own `checksums.txt` is fetched and compared against the
`checksums-sha256` input,
and only then trusted to verify the platform tarball --
one value covering every architecture.
Bump `version` and `checksums-sha256` together.

## PR previews (`preview` family)

The PR-preview family publishes a rendered Quarto site for each open PR to a
`pr-preview/pr-<n>/` directory on `gh-pages`. It is **four** cooperating
workflows -- install all four stubs from [`examples/`](examples):

1. **`preview.yml`** (build) -- triggered on `pull_request`. Renders the site and
   uploads it plus the PR metadata as a `pr-preview-site` artifact. Runs
   **read-only** in the (possibly fork) PR context, so it can't write to the
   base repo.
2. **`preview-deploy.yml`** (deploy) -- triggered on `workflow_run` completion of
   the build. Downloads the artifact and publishes it to `gh-pages` in the
   **base-repo** context (where the token can write), then comments the preview
   link on the PR.
3. **`check-equation-renders.yml`** -- also triggered on `workflow_run`
   completion of the build. Downloads the same artifact and crawls it with a
   headless browser, failing when MathJax can't typeset an equation -- a failure
   mode invisible to the Quarto/pandoc build log, since MathJax only runs
   client-side.
   Runs independently of the deploy (no `gh-pages` write needed),

   not sequenced after it.
4. **`cleanup-pr-previews.yml`** (housekeeping) -- scheduled. Removes preview
   directories for PRs that have closed. Set `compact-history: true` to also
   orphan-squash `gh-pages` to a single commit each run, so the deleted
   snapshots don't accumulate and bloat the repo (branch-based Pages only).

The build/deploy split is a **trust boundary**: untrusted fork code only ever
runs in the read-only build half, while the privileged `gh-pages` push happens
in the deploy half against base-repo code. Don't collapse them into one job.

Two wiring requirements:

- The deploy stub's and the equation-check stub's `on: workflow_run: workflows:`
  value **must match the build stub's `name:`** (all default to `Quarto Preview
  Build` in the examples). That string is how `workflow_run` finds the build.
- `workflow_run` and `schedule` triggers only fire for the copy of the file on
  the **default branch**, so previews and cleanup don't take effect until the
  stubs are merged to `main`.

The build half is parameterized for non-rme consumers (R version, the apt
package list, renv on/off, `R CMD INSTALL .` on/off, Chrome, submodules, render
profile).
With no `formats`, a preview renders HTML only, so set `formats: default`,
as the stub does, to render slide decks and the other formats of `_quarto.yml`.
Label-gated extras are preserved: add `preview:pdf`, `preview:docx`,
or `preview:revealjs` to a PR to render those formats too, and `clear freezer`
to bypass the Quarto freeze cache (ensure caller workflows subscribe to
both `labeled` and `unlabeled` event types to react to label changes, and
configure `extra-preview-labels` with a JSON array string to extend the
label allowlist for custom triggers).
`preview:runner` is a build label too, since it moves a private repository's build off the cluster.
A label the build does not read, such as `ai-authored`, gets a concurrency group of its own,
so it neither starts a build nor cancels one (gha#1998).
So a caller needs no workflow-level `concurrency` group, and one that copies the build-label list goes stale when the list changes.
After restoring the freeze cache, the build drops the frozen results of every
page whose own file, included subfiles, or named files (named by the page, or
by a script it names) changed since the
cached render (`preview/prune-stale-freeze.py`), so `clear freezer` is no
longer needed when only a subfile changed; `quarto-publish.yml` does the same
when `freeze-cache` is on.
It also drops those of every page that embeds a changed file.
The same goes for a page whose code reads a changed file,
even when a script the page names does the reading.
A file that a page reads without naming it, such as one passed to
`knitr::knit_child()` by a computed path, needs a `<glob> <page>` pair in
`incremental-page-dependencies` (previews) and `page-dependencies` (publishes).
By default (`freeze-cache-save-on-failure: true`), a failed render still saves
the cache, so a re-run resumes from the pages that already executed;
pass `false` to skip that.
A publish with `freeze-cache: true` also seeds new PRs' previews, which fall
back to the default branch's latest cache.
A repo with its own post-render steps can run them through `post-render-command`.
Repos with bespoke build pipelines can maintain
a local build workflow and still use `preview-deploy.yml` and
`cleanup-pr-previews.yml` by producing the three-file `pr-preview-site` artifact
(`site/`, `meta/pr-number.txt`, and `meta/action.txt`).

## Large PDF passes (`quarto-publish` `per-file-formats`)

Decision (2026-10-22, [gha#1170](https://github.com/Morrison-Lab/gha/issues/1170)):
a format that exhausts Quarto's Deno heap is rendered one file at a time, in a fresh process per file.
The `mds` publish ([run 39843335598](https://github.com/Morrison-Lab/mds/actions/runs/39843335598)) died at a 12 GB heap in the single-process PDF pass.
Raising `deno-v8-options` only moves the cap on a 16 GB runner, and `formats` still runs one process over every page.

A caller lists its other formats in `formats` and the large one in `per-file-formats`:

```yaml
with:
  formats: 'html revealjs docx'
  per-file-formats: pdf
```

Why not a per-format whole-project pass for the large format:
without `--no-clean` it deletes the other formats' outputs.
A single-file render inside the project adds its output and touches nothing else.
`quarto-publish/render-per-file.py` finds the files with `quarto inspect` (falling back to the project's `render:` globs and each file's front matter where `quarto inspect` fails, as it does on includes written through a self-symlink or from the page's folder), skips a file that does not declare the format, and fails the run if any file fails or no file matches.
Leaving `formats` empty renders every format in the normal pass, PDF included, so the large format is rendered twice.

Each pass of a `formats` list rewrites `sitemap.xml` and `llms.txt` with its own pages only,
so a site published with `formats: 'html revealjs docx'` had a site map of slide decks and an empty `llms.txt`
([#2875](https://github.com/Morrison-Lab/gha/issues/2875), measured on pds on 2026-12-25).
`render-site.sh` keeps each pass's copy of both files and joins them after the last pass
(`quarto-publish/per_file/merge_site_indexes.py`):
the site map lists every URL once, with its latest `lastmod`,
and `llms.txt` keeps the fullest copy's title and headings, plus any page another copy lists.
A `parallel-formats` publish still takes these files from the first format's job.

### Parallel publish (`parallel-formats`)

Decision (2026-11-29, [gha#1420](https://github.com/Morrison-Lab/gha/issues/1420)):
the formats of a large site render in parallel jobs instead of one after another.
The `mds` publish took 70 minutes on [run 46261435667](https://github.com/Morrison-Lab/mds/actions/runs/46261435667):
about 35 for `html revealjs docx` and 32 for 54 PDFs rendered one at a time.
With `parallel-formats: true`, a `plan` job lists one `build` job per entry of `formats`
and `per-file-shards` jobs (default 4) that deal out the `per-file-formats` files between them.
A `merge` job copies the parts into one site in the reverse of that order,
so where two parts hold the same path (`search.json`, `sitemap.xml`, a post-render index) the format listed first wins,
and `site_libs` is the union of every format's files.
So `html` must come first, and the plan job refuses a list that puts it later.
Every job restores the freeze cache,
and the `merge` job saves the union of every job's `_freeze`,
so a publish with a failed job saves none.
`incremental` and `incremental-cache` cannot be combined with it,
because their cache would hold one job's part of the site.
A per-file job dealt no file uploads nothing, which the merge allows.
Without the input, `build` runs once and keeps its name.

A format listed in both `formats` and `per-file-formats` renders only one file at a time
(Morrison-Lab/mds#964, 2026-12-04).
Under `parallel-formats` it keeps its own job in `formats`'s order, unsharded,
so each single-file render adds its page to the same `search.json` and `sitemap.xml`,
and `html` rendered this way still wins the merge.
The `mds` html pass needed it: one process over 72 pages grew to 12 GB,
because Quarto keeps memory for every page it executes,
so the publish failed once a change touched enough subfiles to re-execute 22 pages
([run 47392457390](https://github.com/Morrison-Lab/mds/actions/runs/47392457390)).

## Dependency graphs (`build-dependency-graph`)

`build-dependency-graph` is a composite action with no reusable workflow, like `preview/` and `open-sync-pr/`.
Callers use it as a step, `Morrison-Lab/gha/build-dependency-graph@v3`.
It builds the prerequisite graph of a Quarto notes site's definition and result divs and ships the script that draws each div's graph.
See [`build-dependency-graph/README.md`](build-dependency-graph/README.md).

## Lab stubs (`make-lab-stubs`)

`make-lab-stubs` holds a script, not an action.
A notes site copies it with the `lab-stubs` bundle and runs it before the render.
It writes downloadable copies of each lab page that hold the exercises and no solutions.
See [`make-lab-stubs/README.md`](make-lab-stubs/README.md).

`check-cross-site-cycles` is a composite action that reads the graph built from a checkout
and fails when a link in it closes a cycle through another site's published graph.
See [`check-cross-site-cycles/NOTES.md`](check-cross-site-cycles/NOTES.md).

## Content sync (`bump-submodule`, `sync-shared-fragments`, `sync-upstream`)

Three workflows keep a repo current with content that lives elsewhere, without
hand-bumping.
The first two are the two directions of sharing single-source-of-

truth content between a pair of repos; the third tracks an upstream a fork was
cut from.

- **`bump-submodule`** -- for the side that vendors the other repo as a git
  submodule. A scheduled run advances the submodule to its upstream HEAD and
  opens a PR when it moved. (Used by `UCD-SERG/lab-manual`, which carries
  `Morrison-Lab/ai-config` as `.ai-config`.)
- **`sync-shared-fragments`** -- for the side that can't add a submodule because
  the other repo already submodules *it* (a mutual submodule would recurse).
  Instead it vendors a pinned **copy** of the named files into a `dest-dir`,
  records the source repo and commit in a JSON manifest, and opens a PR when the
  copy changes. (Used by `Morrison-Lab/ai-config` to vendor the lab manual's
  authored fragments.) Don't hand-edit the vendored copies -- edit them upstream
  and let the workflow refresh them; a consumer-side drift check can assert the
  copy matches the pinned commit.
  A site that wants the lab's shared site files names a **bundle** instead of the files:
  a list in [`vendor-shared-files/bundles/`](vendor-shared-files/bundles/),
  so a file added to that list reaches every site that names it, with no edit in the site.
  Naming any bundle also keeps the site's copies of the lab's Quarto extensions current.
- **`sync-upstream`** -- for a fork that tracks the project it was cut from. A
  scheduled run merges the upstream branch into a fork-owned automation branch
  and opens a PR when the merge brings changes, so the fork's own changes are
  preserved and upstream's updates are reviewed before they land. On a clean
  merge the PR is mergeable; on a conflict it carries the conflict markers for
  manual resolution (or set `fail-on-conflict` to fail the run instead). (Used
  by `d-morrison/altdoc`, a fork of `etiennebacher/altdoc`.)

All three reuse the `open-sync-pr` composite, which commits staged changes to a
reused automation branch and opens or updates one PR (no-op when nothing
changed). Schedule and `workflow_dispatch` triggers live in the caller stubs.
Its `repository` input opens the PR in another repository,
for a caller that writes into a checkout of that repository (gha#2377).
For `bump-submodule`/`sync-shared-fragments`, scope each side to the *other*
repo's shared content (not its own pointer/manifest) so the two auto-PRs don't
ping-pong.

## Versioning

Releases are tagged `vX.Y.Z`; the `vX` major tag moves to the latest compatible
release.
`@v1` was frozen at the pre-`2.0.0` snapshot when the breaking
`quarto-publish` change cut `@v2`, so any capability pinned there has picked up
no fixes since -- including non-breaking ones, like `cleanup-pr-previews`'s
`compact-history` input, which does not exist at `@v1` at all.
`@v2` is frozen too: it last moved on 2026-11-11, and only `@v3` moves now
([gha#2367](https://github.com/Morrison-Lab/gha/issues/2367)).
Pin each capability to the tag that its own [`examples/`](examples/) stub names.
The [Versioning page](https://morrison-lab.github.io/gha/versioning.html) lists the capabilities at each tag,
written from those stubs each time the site renders.
A caller that passes an input its tag lacks fails before any job starts.
The action-only `landing-page` has no stub: pin it to `@v3`.

`quarto-publish.yml` additionally has a genuine

behavioral fork: `@v1` deploys via the GitHub Actions Pages artifact, while
`@v2` and later deploy to the `gh-pages` branch instead -- required alongside the
PR-preview family (`preview.yml` / `preview-deploy.yml`), since Pages can only
have one Source.
See [`CHANGELOG.md`](CHANGELOG.md) for
what changes as a major tag moves and for any breaking-change migration steps.

### Advancing a major tag

A major tag no longer slides automatically on every push to `main` -- merging a
change does not, by itself, change what any consumer pinned to `@v1`/`@v2`
picks up next. Advancing the tag is a deliberate, manual step, so a change can
be tried out before every consumer has to deal with it:

1. Merge the change to `main`.
2. Optionally, validate it against one or a few consumer repos first: point a
   consumer's `uses:` line at `@main`, at a specific commit SHA, or temporarily
   at a feature branch of this repo, then let that consumer's own CI run
   against the unreleased change.
3. Once you're confident, advance the shared major tag to `main`'s current tip
   -- either by running
   [`slide-major-tag.yml`](.github/workflows/slide-major-tag.yml) via
   `workflow_dispatch` (Actions tab → "Slide major-version tag" → Run workflow,
   from `main`), or with `git tag -f`/`git push --force` directly (the
   `ai-config` repo's `slide-tag` skill automates this). Every consumer pinned
   to that tag picks up the change the next time its CI runs.

**A brand-new capability's own PR merging to `main` does not make it usable
at `@v2` yet.** If a consumer repo's PR needs to reference
`Morrison-Lab/gha/.github/workflows/<new-workflow>.yml@v2` right after that
workflow's own PR merged here, check whether `@v2` has actually been
advanced past that merge first (`git log -1 refs/tags/v2` vs. `main`) --- a
consumer referencing `@v2` before the slide gets a workflow-not-found error,
not a stale-but-working reference. ([gha#300](https://github.com/Morrison-Lab/gha/pull/300)/[ai-config#703](https://github.com/Morrison-Lab/ai-config/pull/703), 2026-07-25:
`check-new-line-breaks` merged here, but `@v2` was still 11 commits behind;
the tag had to be slid via step 3 above before ai-config's own migration PR
could actually resolve it.)

**Tag drift staleness signal.**
To prevent the manual slide step from going unnoticed when `main` moves
ahead of the major tag, a tag drift check (`check-tag-drift`) runs as part of
CI to surface when `main` has unreleased commits ahead of the active major
tag (e.g. `v2`).
It emits a GitHub Actions notice and job summary pointing to
[`slide-major-tag.yml`](.github/workflows/slide-major-tag.yml) whenever tag
advancement is pending.

Changelog entries are added as fragment files under
[`changelog.d/`](changelog.d) (one per PR, so parallel PRs never conflict on the
shared changelog) and collated into `CHANGELOG.md` at release time -- see
[`changelog.d/README.md`](changelog.d/README.md).

### Pinning third-party actions

Every **third-party** action is pinned to a full commit SHA, with the
human-readable version in a trailing comment, e.g.:

```yaml
uses: actions/checkout@9c091bb21b7c1c1d1991bb908d89e4e9dddfe3e0  # v7.0.0
```

This is GitHub's [recommended hardening posture](https://docs.github.com/en/actions/security-for-github-actions/security-guides/security-hardening-for-github-actions#using-third-party-actions):
a SHA is immutable, so a re-pointed tag or a compromised upstream can't silently
change what runs -- which matters here because jobs like the preview deploy run
with `contents: write` + `pull-requests: write`. [`.github/dependabot.yml`](.github/dependabot.yml)
bumps these pins as upstreams publish releases, so they stay current instead of
freezing.
When adding a new third-party action, pin it the same way.
Keep the version as the last text on the line, or Dependabot does not update it.
The [`lint-workflows` reference page](https://morrison-lab.github.io/gha/reference/lint-workflows.html)
has the zizmor setting that enforces these pins.

First-party `Morrison-Lab/gha/*` self-references and most [`examples/`](examples/)
templates intentionally track a moving major tag, the one that the
[Versioning](#versioning) section describes, and so are **not** SHA-pinned.

### Job timeouts

Every job that runs steps sets `timeout-minutes`, so a hung step fails in
minutes instead of occupying a runner until GitHub's six-hour default expires.
The values are deliberately generous -- roughly 10 minutes for gate and
dispatch jobs, 20 for checks and lints, 45 for builds and deploys, 60 for the
agent workflows -- because the goal is catching a hang, not budgeting a normal
run.

A job that calls a reusable workflow cannot set `timeout-minutes` itself
(GitHub rejects the key on a `uses:` job), so such a job inherits whatever
timeout the called workflow's own job declares.
`altdoc-multiversion-docs.yml`, `r-cmd-check.yml`,
`check-code-similarity.yml`, `claude.yml`, and `claude-code-review.yml`
additionally expose their timeouts as a `workflow_call` input,
which is the pattern to follow if a consumer ever needs to raise one.
`r-cmd-check.yml` defaults to 90 minutes
(an `R CMD check` matrix hang ceiling, not a budget).

### Widening permissions is a breaking change

A reusable workflow's job-level `permissions:` block is part of its caller
contract: a nested job cannot request more than the caller grants, so adding
a permission -- even a `read` -- fails every caller written against the old
contract at **parse time** (`Invalid workflow file`), with no API-visible
diagnostic (a `startup_failure` run exposes no jobs, logs, or annotations;
the error text appears only on the run page in the UI).
[gha#685](https://github.com/Morrison-Lab/gha/issues/685) measured this when
[gha#638](https://github.com/Morrison-Lab/gha/pull/638) added `issues: read`
to `ai-code-review.yml` and the `v2` slide delivered it: every consumer run
concluded `startup_failure` until the caller-side grant landed.
The exception is a key another job of the same workflow already requests:
every working caller grants it already, so a job may take it up to that level,
and `audit_callee_permissions.py` allows it
([gha#1365](https://github.com/Morrison-Lab/gha/issues/1365)).
So treat a `permissions:` widening like any other breaking change: prefer a
major-version bump; where a bump is disproportionate, find the callers and PR
the caller-side grant **before** sliding the tag, and name the required caller
edit in the change's changelog fragment.
Find them with the per-workflow code searches that
[`REVDEPS.md`](REVDEPS.md) documents, not by reading its consumer table:
that table is hand-maintained, and so is the owner list beside it.
Measured 2026-09-07, the owner list this change replaces returned 10 of the
18 repositories pinning `claude-code-review.yml@v2`, missing all 8 under
owners nobody had added.
Its names last changed 2026-06-18, so it had been wrong for as long as
nobody looked.
Run the unscoped search too and union the results, and treat any count as a
floor: a push to a caller's file can drop it out of the code-search index
until it is reindexed, so even a long-standing caller can be missing from
either form with nothing saying so.

## Reverse dependencies

[`REVDEPS.md`](REVDEPS.md) tracks repos that call these workflows, so consumers
can be notified before a breaking change. If your repo uses `gha`, please add
it there.

## Notes for private consumers

Reusable workflows in this public repo are callable from public repos
automatically. A **private** consumer must allow access to this repo under
*Settings → Actions → General → Access* before it can call these workflows.

## Scope

This started as the pilot set (the byte-identical / near-identical workflow
families) plus the PR-preview/publish family.
Additional families
(pr-commands) may be added later.
