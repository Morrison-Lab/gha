# Lessons: remote sessions

## GitHub access in remote / web sessions

What a remote session can do on GitHub differs between sessions, so test it before you work around it.

- **Some sessions have `gh`** (Claude Code on the web, 2026-12-31).
  There `gh api` answers REST calls for the repositories that the session was given,
  and it can read check-run annotations and job logs.
  Commands that need GraphQL, such as `gh pr view`, are refused.
- **Others have no `gh` or `glab`.**
  In those, translate a skill or command that says to use `gh`, such as `/review` or `/code-review --comment`,
  to the GitHub MCP tools (`mcp__github__*`) in the table below.
  Those tools give no annotation text (seen on 2026-11-10, gha#1813).
- **In a local session**, use `gh` as the skill describes.

**A cloud session may be unable to download an Actions artifact.**
GitHub answers the download with an address on a `*.blob.core.windows.net` host, and the session's network settings can refuse that host
(seen on 2026-11-10 and 2026-12-31, gha#1813).

- **Do:** read the job log instead, or the check-run annotations if the session has `gh`, when they hold the fact you need.
  When only the artifact holds it, ask at once for a session on a self-hosted runner to read it,
  or name the host that Ezra would have to allow.
- **Don't:** schedule a retry, since the next attempt meets the same refusal.

This repo is `Morrison-Lab/gha` (moved there from `d-morrison/gha`), so MCP
calls use `owner: Morrison-Lab`, `repo: gha`.

**Use whichever owner the session was scoped with, not whichever one is
current.** A session's GitHub access is pinned to the repository name it was
started with, and the two names are not interchangeable at the tool layer even
though they are the same repository:

- A session scoped to the old `d-morrison/gha` keeps working, because the API
  follows the transfer redirect server-side. Passing `owner: Morrison-Lab` to
  that session fails with `Access denied: repository "morrison-lab/gha" is not
  configured for this session`, and `add_repo` cannot rescue it -- it refuses
  the cross-owner add outright.
- Some endpoints return `301 Moved Permanently` to the old name rather than
  following it, so a call can fail on the redirect alone. If one does, the
  answer is usually a different route to the same fact, not a different owner
  string.

So read the allowed-repositories list in the session's own context before
assuming an owner, and if the scoped name is the old one, keep using it.

**A Cursor Cloud Agent's `@claude review` / `/review` comment is not a
human collaborator comment.**
It posts as `cursor[bot]` with `author_association: NONE`, so the default
OWNER/MEMBER/COLLABORATOR gate skips the run (the workflow may still wake
and report every job `skipped`).
This repo's dogfood callers admit `cursor[bot]` on the caller-side `if:`;
`claude.yml`'s `trusted-bot-logins` input is the matching reusable-workflow
allowlist (default `[]`).
Until `@v2` carries that input, do not pass it in `with:` -- an unknown
`workflow_call` input fails the job at the call gate for every mention.
Prefer `/review` from `cursor[bot]` once `claude-review.yml` on `main`
admits that login: that path is entirely in the caller and does not wait
on a tag slide.
A human OWNER/MEMBER/COLLABORATOR `/review` or `@claude review` remains
the reliable workaround on any older pin.

**An agent session's own review requests take the `/review` path too, and a
direct `workflow_dispatch` is the trap that looks like it works.**
A Claude Code remote/web session acts as `claude[bot]`.
Its pushes carry `sender.type == 'Bot'`, so the reusable workflow's automatic
`pull_request` path skips every `review /` job.
A `workflow_dispatch` it issues itself does start a run --- that `if:` admits
`workflow_dispatch` unconditionally --- and `claude-code-action` then
short-circuits on the triggering actor, because `allowed-bots` defaults to
`github-actions[bot]` alone.
Measured on `Morrison-Lab/ai-config`, 2026-09-18.
Every dispatch with `triggering_actor: claude[bot]` --- all four that repo has
ever had --- packed `failure-kind: short-circuit`, `attempts: 1`,
`total-cost-usd: 0.0000`, `SELF_MOD: false`, with the "Run Claude Code Review"
step lasting 35ms:
[35267489584](https://github.com/Morrison-Lab/ai-config/actions/runs/35267489584),
[35268075963](https://github.com/Morrison-Lab/ai-config/actions/runs/35268075963),
[35312346178](https://github.com/Morrison-Lab/ai-config/actions/runs/35312346178),
[35312509759](https://github.com/Morrison-Lab/ai-config/actions/runs/35312509759).
The four `triggering_actor: github-actions[bot]` dispatches checked in the same
window reviewed normally:
[35311949751](https://github.com/Morrison-Lab/ai-config/actions/runs/35311949751),
[35312775441](https://github.com/Morrison-Lab/ai-config/actions/runs/35312775441),
[35312827292](https://github.com/Morrison-Lab/ai-config/actions/runs/35312827292),
[35312866850](https://github.com/Morrison-Lab/ai-config/actions/runs/35312866850).
Derive the population rather than recalling it:
`actions_list` `list_workflow_runs` on `claude-review.yml` filtered to
`event: workflow_dispatch`, read for `triggering_actor.login`.
A zero-cost short-circuit is also gha#368's signature, so read the actor
before reading the failure kind --- retrying reproduces this one exactly.
`claude[bot]` is therefore on `dispatch-on-comment`'s login allowlist: that
job's own dispatch runs under `GITHUB_TOKEN`, so it re-enters as
`github-actions[bot]` and clears both gates without loosening either.

- **Do:** post a `/review` comment from an agent session, and read the
  acknowledgement's link to the dispatch run.
  A PR that edits top-level workflow YAML gets no acknowledgment and no run,
  because the dispatch is skipped for such PRs (gha#921) while its job still ends green.
  Re-run all jobs of that PR's last `pull_request` review run instead
  (`POST .../actions/runs/<id>/rerun`), as gha#2272 needed after a quota failure.

- **Don't:** dispatch `claude-review.yml` directly from one --- the run
  starts, costs nothing, and fails.

- **Don't:** widen `allowed-bots` to admit `claude[bot]` instead; that admits
  the actor into every dispatched review rather than into the one path whose
  requester was checked.

**Some of these sessions have no local git checkout at all** (not just a missing
`gh` CLI) -- there is no working tree to run `git commit`/`git push` against, so
every change (branch, file edit, PR) must go through the MCP write tools below.
Editing a file means: `mcp__github__get_file_contents` first to get its current
blob `sha` (required on every update, not just the first -- re-fetch it after
each write since it changes on every commit), then
`mcp__github__create_or_update_file` with the **full** new file content (it
replaces the whole file, there is no patch/diff mode) and that `sha`. A stale
`sha` (from before another commit landed) fails the write -- re-fetch and retry
rather than guessing.

| Operation / `gh`/`glab` command | GitHub MCP equivalent |
| --- | --- |
| `gh pr list` | `mcp__github__list_pull_requests` |
| `gh pr view <n>` | `mcp__github__pull_request_read` (`method: get`) |
| `gh pr diff <n>` | `mcp__github__pull_request_read` (`method: get_diff`) |
| changed files in a PR | `mcp__github__pull_request_read` (`method: get_files`) |
| `gh pr status` / `gh pr checks` | `mcp__github__pull_request_read` (`method: get_status` / `get_check_runs`) |
| `gh pr create` | `mcp__github__create_pull_request` |
| read PR conversation comments | `mcp__github__pull_request_read` (`method: get_comments`) |
| read inline review comments | `mcp__github__pull_request_read` (`method: get_review_comments`) -- also returns `threadId`s |
| post a top-level PR comment | `mcp__github__add_issue_comment` |
| post inline review comments | `mcp__github__pull_request_review_write` (`method: create`, no `event`) → `mcp__github__add_comment_to_pending_review` per comment → `mcp__github__pull_request_review_write` (`method: submit_pending`) |
| reply to a review comment | `mcp__github__add_reply_to_pull_request_comment` |
| approve / request changes | `mcp__github__pull_request_review_write` (`method: create` with `event`) |
| resolve a review thread | `mcp__github__pull_request_review_write` (`method: resolve_thread`, `threadId: <id from get_review_comments>`) |
| `gh issue list` / `gh issue view <n>` | `mcp__github__list_issues` / `mcp__github__issue_read` |
| read a file / repo contents | `mcp__github__get_file_contents` |
| create/edit a file (no local checkout) | `mcp__github__create_or_update_file` -- needs the target branch, full new file content, and the file's current blob `sha` (from `get_file_contents`) if it already exists |
| create a branch (no local checkout) | `mcp__github__create_branch` |
| CI runs & job logs | `mcp__github__actions_list`, `mcp__github__actions_get`, `mcp__github__get_job_logs` |
| watch / stop watching PR activity | `mcp__github__subscribe_pr_activity` / `mcp__github__unsubscribe_pr_activity` |
| `glab mr ...` (GitLab) | N/A -- this repo is on GitHub; use the tools above |

Posting inline comments requires a **pending review to already exist** before
`mcp__github__add_comment_to_pending_review`; create the pending review first, add
each comment, then submit once at the end. Watch and respond to PR activity with
`mcp__github__subscribe_pr_activity` / `mcp__github__unsubscribe_pr_activity` (not
`gh pr checks --watch`).

### Reading repos outside the session's MCP scope

A task often needs files from a *sibling* repo (e.g. `d-morrison/qwt`) that the
session's GitHub MCP tools aren't scoped to -- those calls fail with
`Access denied: repository … is not configured for this session`. **Don't report
the repo as inaccessible from that alone.** First try the raw HTTP URL directly:
any **public** repo's files are fetchable with `curl` (or `WebFetch`) at
`https://raw.githubusercontent.com/<owner>/<repo>/<branch>/<path>`, which works
even when `gh` and the MCP tools don't. (This is how qwt's standalone workflows
were obtained to port them faithfully into the reusable workflows for #44/#45.)
Only fall back to "can't access it" -- or to whatever session tooling can add a
repo to scope, if any -- after the raw fetch also fails (private repo, or the
network policy blocks the host).

**A 403 from a *rendered* docs site is not the same as the content being
inaccessible.** A GitHub Pages / Quarto-rendered site (e.g.
`ucd-serg.github.io/lab-manual/coding-style.html`) can reject `WebFetch` (for
reasons unclear -- possibly anti-scraping) even though the *source* file it
was built from is a plain file in a public repo. Don't conclude the content is
unreachable -- find the source path (often the same repo, e.g.
`coding-style.qmd` for `coding-style.html`, sometimes with `_`-prefixed
included fragments) and raw-fetch that instead using the same
`<path>`-includes-its-extension template above, e.g.
`https://raw.githubusercontent.com/<owner>/<repo>/<branch>/coding-style.qmd`.
(Confirmed this way that `ettbc`'s `.lintr.R` predates
`UCD-SERG/lab-manual`'s move to a shared `lms` linter package (source:
[`UCD-SERG/lab-manual/.lintr.R`](https://github.com/UCD-SERG/lab-manual/blob/main/.lintr.R),
which calls `lms::default_linters()` from a package defined in that repo's own
`lms/` subdirectory) -- the manual's own docs page 403'd, but its `.qmd`
source and the referenced `.lintr.R` file both fetched cleanly.)
