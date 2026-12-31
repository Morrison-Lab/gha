# Notes: `.github/actions/run-claude-review-attempt`

## Design

- `.github/actions/run-claude-review-attempt/` -- wraps the single
  `anthropics/claude-code-action` call `claude-code-review.yml` uses to review
  a PR (allowedTools/disallowedTools, the review prompt). Extracted into a
  composite action so `claude-code-review.yml` can invoke it a second time,
  unchanged, as a same-prompt retry when the first attempt completes without
  an SDK error but never states a verdict -- the "stub review" signature
  (gha#185): `check-review-execution.sh` surfaces this specific case via a
  `stub_review` output (through `run-review-guard`), and the workflow retries
  once before failing the check for real. Keeping the `claude-code-action`
  call itself in one place (rather than duplicating its ~100-line `with:`
  block between two near-identical steps) follows this repo's own DRY
  guidance.
  `claude-code-review.yml`'s "Resolve final review outcome"
  step is the single point that decides which attempt's output to use and the
  only step that actually fails the job when neither attempt produces a
  usable review -- both "Fail the check" steps are `continue-on-error: true`
  so a recovered retry doesn't leave the job red.

## The review session's home (gha#2824)

- claude-code-action snapshots `~/.gitconfig` and `~/.config/git/config` before the session,
  and after it restores any that changed, with a warning.
  On the private runners every job shares one NFS home,
  so a git config write by any other job during the review raised that warning,
  and the annotation gate failed a clean review on it (lds#4261, lds#4299).
- `make-job-home.sh` builds a home in `RUNNER_TEMP` that links every entry of the real home,
  then turns the links to those git config files, and to any file they include from the home, into copies.
  claude-code-action's session guard (`src/github/operations/session-guard.ts`) tracks every file `git config --list --includes --show-origin` names,
  so an include left as a link would still be shared.
  The `Run Claude Code Review` step sets `HOME` to it for that step only.
  Off a self-hosted runner, or when building the home or copying a file fails, the script prints the real home unchanged.
  When git cannot list the includes, it logs that they stay shared and still uses the job home.
  It skips a relative origin such as `.git/config`, which is the checkout's own config, not a file in the home.
  It logs and leaves alone an origin with `..` in its path, so it never replaces a link outside the job home.
  Such a file stays shared even when it is in the home, as with `path = ../../.gitconfig.common` in `~/.config/git/config`.
- It keeps the real home when the action found no pinned Claude Code binary.
  The action then installs Claude Code under `HOME` and links `~/.local/bin/claude` to it,
  and `~/.local` is a link to the shared home, so that launcher would point into a deleted job home.
- Anything else that writes an absolute `$HOME` path into a linked directory records the job home's path in shared state.
  Plugin installs do: `~/.claude/plugins/installed_plugins.json` and `known_marketplaces.json` record `<job home>/.claude/plugins/...`.
  Claude Code 2.1.316 still loads those plugins, because it derives the path from the current home,
  but a tool that reads `installPath` directly finds a deleted directory until the plugin is reinstalled or updated.
  A later `plugin install` that reports "already installed" leaves the old path in place (seen on 2.1.358).
- It cannot move a file named by `GIT_CONFIG_GLOBAL`, by `XDG_CONFIG_HOME`, or by an absolute include path into the home.
  For each it prints a plain log line (not a `::notice::`, which would fail the callers' annotation gate) and leaves that file shared.
  The include pass runs `git config` in the job's working directory, the checkout the review reads,
  so an `includeIf` that fires only in another repository is not copied and stays shared.
- Two kinds of include stop applying in the session, with no log line, because git resolves them against the job home:
  an `includeIf "gitdir:~/..."`, whose `~` now names the job home, so a checkout under the real home no longer matches,
  and a relative include that climbs out of the home (`path = ../x`), which now resolves under `RUNNER_TEMP`.
  The review then runs without that config, which the session guard cannot see as a change.
- No test can show that the step-level `HOME` reaches the session before the change merges,
  because callers' reviews run `@v3` (see [Testing before a merge](../../../docs/lessons/testing-before-merge.md)).
  After the slide, check a private-runner review's `Give the review session its own git config` step for a `review-home.` path.
- A git config write by the session itself still changes the copy, so the action still warns about it, as it should.
- Tests: `.github/workflows/scripts/tests/run-job-home-tests.sh`, run by `_selftest.yml`'s `review-fail-check` job.

## Telling the plugin that this is a review

- The `Run Claude Code Review` step sets `AI_CONFIG_REVIEW_RUN` to `true`.
  The ai-config plugin then skips the hooks whose request does not fit a review,
  such as one that asks the agent to install a missing tool.
  The list is `QUIET_IN_REVIEW` in ai-config's `scripts/lib/ci_run.py`
  ([ai-config#7913](https://github.com/Morrison-Lab/ai-config/issues/7913)).
- `claude.yml` must not set it, because the `@claude` bot keeps those hooks.
  `run-reviewer-allowlist-tests.py` checks both files.
