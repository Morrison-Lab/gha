# Lessons: pushes that touch workflows

## A push touching `.github/workflows/` can fail even though `WORKFLOW_TOKEN` is wired correctly in code

If a push from `claude.yml` (or `claude-bot.yml`'s dispatch of it) fails with:

```text
! [remote rejected] ... (refusing to allow a GitHub App to create or
  update workflow `.github/workflows/<file>` without `workflows` permission)
```

this means the `WORKFLOW_TOKEN` **repository secret** is unset or lacks
`contents:write` + `workflows:write` scope for this repo -- it is not a bug in
`claude.yml`'s own token-resolution code. `claude.yml` already resolves
`PUSH_TOKEN` as `${{ secrets.WORKFLOW_TOKEN || secrets.GITHUB_TOKEN }}`, and
`claude-bot.yml` already passes `WORKFLOW_TOKEN` through; `GITHUB_TOKEN` alone
can never push a `.github/workflows/` change, so the fallback reproduces this
exact rejection whenever `WORKFLOW_TOKEN` isn't configured with the right
scope. Only someone with admin access to this repo's Settings -> Secrets and
variables -> Actions can fix it (a classic PAT with `repo` + `workflow`
scopes, or an equivalent GitHub App installation token) -- an `@claude` session
has no path to set repository secrets itself. If you hit this, don't debug
`claude.yml`'s `PUSH_TOKEN` wiring; recover by pushing the already-committed
local branch from a differently-credentialed session/human, and flag that
`WORKFLOW_TOKEN` needs to be (re)configured. (Hit twice on 2026-07-24: PR #286
fixing #285, and PR #290 fixing #289, both editing `.github/workflows/*.yml`
-- both required manual recovery; see gha#292.)

**Recovery is cheaper than that paragraph implies once `@v2` carries gha#360:
the run now posts the commits back as a patch.** `claude.yml` captures the
push output, hands it to `report-push-failure` (see its notes), and
comments the explanation plus a `git format-patch` on the thread, so the work
comes back with `git am` instead of being redone from scratch.
Read the comment before re-doing the work; the diagnosis of the *cause* above
is unchanged, and still needs a human with admin access.

The same change closed a second, worse defect.
The rejection left the PR head SHA where it started, which is
indistinguishable from "Claude committed nothing" -- so the "Post Claude's
response if no code was committed" step ran and posted Claude's prose
describing the fixes it had just made, onto a branch carrying none of them
(gha#360, seen on
[Morrison-Lab/ai-config#805](https://github.com/Morrison-Lab/ai-config/pull/805)).
That step is now gated on the push not having failed.
When reading an older thread, treat a "here is what I did" comment as a claim
about the branch to verify rather than as a record of it, per the
SHA-comparison rule in
[`Morrison-Lab/ai-config`'s `shared/workflow/ardi.md`](https://github.com/Morrison-Lab/ai-config/blob/main/shared/workflow/ardi.md).

**A third, more direct mechanism used to produce the identical symptom without
`@v2` even entering the picture.**
`claude-code-review.yml` used to skip the review whenever the PR edited
the caller workflow (and, on dispatch, any top-level
`.github/workflows/*.yml` -- gha#386).
`review / claude-review` reported `success` with every post-guard step
`skipped`, and no verdict was produced.
Since gha#440 that skip is a `self_mod` job output and `require-review` is
gray rather than green.
gha#598 keeps the gray skip only when restoring default-branch workflow
files *fails*.
A successful restore continues into the review.
The skip is this workflow's own policy rather than an action 401: gha#580
forwards `github_token`, which skips the App-token exchange that used to fail
workflow-content validation until merge.
A green `claude-review` check is still easy to mistake for a real review.

**Reviews of workflow-editing PRs restore the default-branch
`.github/workflows/` tree after checkout (gha#598).**
`detect-pr-workflow-edits` classifies top-level workflow YAML (not
`workflows/scripts/`, not composite `action.yml`).
`restore-default-branch-workflows` then `rm -rf`s `.github/workflows/` and
checks it out from `origin/<default-branch>`, so a workflow the PR added is
deleted rather than left on disk.
`run-claude-review-attempt` passes `github_token` (`GITHUB_TOKEN`) on that
path so `claude-code-action` skips its OIDC App-token exchange and the
workflow-content check that exchange runs.
`setupGitHubToken` in `src/github/token.ts` returns early on
`OVERRIDE_GITHUB_TOKEN` and never calls `exchangeForAppToken`, which is
where the skip is thrown (anthropics/claude-code-action, read 2026-08-26).
`prepare.ts` reads that env var only for the write-permission path.
The prompt tells the reviewer that on-disk workflow files are the
default-branch copies and to take workflow diffs from the saved PR diff.
The restore drops `.github/workflows/.restored-from-default-branch` so
workflow-parsing test suites and audits detect the restore and skip rather
than measuring the default-branch copy (gha#765).

**Dispatched reviews skip dispatch when the PR edits workflow YAML (gha#921).**
Passing `--ref $PR_BRANCH` would execute untrusted PR-head workflow YAML
under repo credentials (gha#598).
Dispatching without `--ref` (or with `--ref $DEFAULT_BRANCH`) runs on the
default branch and registers check-runs against the default branch rather
than the PR head (gha#285).
Crucially, default-branch dispatches previously shared the `cancel-in-progress`
concurrency group (`claude-review-<PR>`) with the automatic `pull_request` run,
preempting and destroying the only review whose check-runs reached the PR head
(gha#921).
Dispatchers (`dispatch-review.sh`, `claude-review.yml`, `claude.yml`, `gemini.yml`,
and example stubs) now skip review dispatch on workflow-editing PRs with an
actionable notice explaining that push-triggered reviews evaluate the PR.
Review workflows also isolate default-branch dispatches into a separate
concurrency group (`claude-review-default-<PR>`) so manual dispatches cannot
preempt the PR head's `pull_request` review.

**This does not switch to `pull_request_target`.**
`pull_request` executes the PR's triggering workflow YAML.
`pull_request_target` executes the base copy and hands the job secrets plus
a write token -- a pwn-request if the job then runs code from the PR head.
Same-repo `pull_request` already has secrets.
The safe default-branch YAML for *dispatch* is "omit `--ref`".
For an automatic `pull_request` review of a PR that edits the *caller*,
GitHub has already selected that caller YAML before any step runs, so the
restore cannot un-execute it.
That path stays same-repo only (forks are skipped).
Do not "fix" it by flipping the trigger to `pull_request_target`.

**`self_mod` now means the restore failed**, not "the PR edits a workflow
file".
`require-review` still grays that case out.
A later re-run can recover if fetching the default branch was the problem.
Until `@v2` slides past this merge, consumers (this repo's dogfood caller
included) keep the pre-#598 skip: a green or gray `require-review` on an
older pin is that tag lag, not a contradiction.

**The action still carries its own workflow-content validation**, and it
does not print a literal `401`.
If restore fails, or `github_token` is not passed, a remaining content
mismatch still hits:

Splitting the offending line into a follow-up PR *would* clear the guard, at
the cost of leaving the sweep incomplete and its own docs overclaiming for a
release cycle.
(gha#329: a `timeout-minutes` hardening sweep across all 36 workflows touched
`claude-review.yml` for exactly one inserted line, and its review was silently
skipped -- caught only by noticing the job finished in 4 seconds.
Copilot, requested as a fallback, refused separately for quota, so the PR
merged on CI plus a self-review with no external verdict at all.)

**gha#580 is why the restore is paired with a token.**
`run-claude-review-attempt` forwards `github_token`
(`${{ github.token }}` from the read-only model job), so `setupGitHubToken()`
returns that token without calling `getIDToken()` or `exchangeForAppToken()`
(anthropics/claude-code-action v1.0.196 `src/github/token.ts`, measured
2026-08-26).
That exchange is where the workflow-content skip was thrown, so forwarding the
job token is what lets a restored checkout review at all.

```text
Exchanging OIDC token for app token...
##[warning]Skipping action due to workflow validation: Workflow validation
failed. The workflow file must exist and have identical content to the
version on the repository's default branch...
Exiting due to workflow validation skip
```

The action STEP reports `outcome=success` (it "gracefully skips"), runs only
~4-11s, and writes NO execution output -- so `check-review-execution.sh`
reports `Claude review produced no execution output -- treating as a failed
review`, and `claude-review` + `require-review` go RED with no verdict.
That is why gha#417 (bypass the skip without a token) was abandoned, and
why gha#598 pairs the restore with `github_token`.

Diagnostic tells for that **historical** validation skip, so an older run
log is not misdiagnosed as a `401`:

- The "Run Claude Code Review" STEP finishes in seconds (~4-11s measured)
  while writing no execution output; total job time is not a reliable tell,
  since checkout, submodules, and package installs run first and can dominate.

- Grepping the log for `401` finds nothing -- the auth failure the
  parenthetical above calls "401s" does not surface as a literal `401`
  string; grep for `workflow validation` / `Exiting due to workflow
  validation skip`, or just READ the "Run Claude Code Review" step's own
  output rather than grepping for a guessed string (per
  [`Morrison-Lab/ai-config`'s `shared/principles/fail-fast.md`](https://github.com/Morrison-Lab/ai-config/blob/main/shared/principles/fail-fast.md)).

- The validation keys on workflow CONTENT vs. the default branch, independent
  of trigger type.

The [Test changes against a template repo](testing-before-merge.md#test-changes-against-a-template-repo-before-declaring-ready-to-merge)
section used to hit that same OIDC content-validation abort;
`github_token` forwarding is what skips it now (gha#580).

## GitHub suppresses pull_request workflow runs for conflicting PRs (gha#859)

GitHub Actions platform policy dictates that no `pull_request` workflows run
(neither on PR creation nor on `synchronize` pushes)
when a pull request has merge conflicts with the target branch
(`git merge-tree` shows conflict markers).
This produces a symptom easily mistaken for a review outage:
all automated checks go completely silent
without even registering a skipped run.
For a conflicting PR, review must be triggered via the `workflow_dispatch` path:

```sh
gh workflow run claude-code-review.yml -f pr_number=N
```

or after merging the base branch to resolve the conflict.
