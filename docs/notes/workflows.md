# Notes: workflows

## Design

- `preview/`, `quarto-publish/`, `open-sync-pr/`, `build-dependency-graph/` (gha#1125), and `resolve-pr-info/` are action-only (the last
  two are shared internal helpers: `open-sync-pr` for push-and-open-PR used by `bump-submodule`,
  `sync-shared-fragments`, and `sync-upstream`; `resolve-pr-info` for PR branch/head-repo/fork lookup used by `ai-code-review`, `gemini`, and `dispatch-review`).
- `.github/workflows/` -- the `workflow_call` reusable workflows that wrap the
  composites (one per consumer-facing capability -- the shared internal
  `open-sync-pr` composite has no wrapper), plus the `claude.yml` and
  `claude-code-review.yml` reusable wrappers, and `_selftest.yml`, which
  exercises composites on every PR -- local `./` refs for pre-release
  capabilities, and `@v1` through the reusable-workflow wrappers for stable ones.
  `claude-bot.yml` and `claude-review.yml` are event-triggered workflows that run
  the Claude bot in this repo, not `workflow_call` wrappers.
- Several workflows have no corresponding root composite: `check-news.yml`,
  `summary.yml`, and `preview-deploy.yml` are `workflow_call` reusable workflows
  that wrap external actions; `cleanup-pr-previews.yml` is a self-contained
  `workflow_call` reusable workflow (inline shell logic, no external
  composite); `r-cmd-check.yml` wraps `r-lib/actions` check steps in two
  mutually exclusive jobs (full OS x R-version matrix, plus a
  hard-dependencies-only job) because the matrix, the job `if:`, and the
  optional Linux container are job-level and cannot live in a composite;
  `altdoc-multiversion-docs.yml` is also self-contained but pairs
  inline shell logic with the three internal composites below --
  `generate-altdoc-version-dropdown`, `generate-altdoc-landing-page`, and
  `resolve-altdoc-base-url` -- no
  top-level render/deploy composite of their own (the render+deploy sequence
  is inherently stateful/ordered, so splitting it into a separate composite
  the way `quarto-publish`/`preview` do would add indirection without reuse
  value, per the one-genuine-consumer-pattern reasoning in
  `shared/principles/README.md`'s "How the principles relate" section of
  `Morrison-Lab/ai-config`);
  `bump-submodule.yml`, `sync-shared-fragments.yml`, and `sync-upstream.yml`
  are `workflow_call` reusable workflows that call the shared internal
  `open-sync-pr` composite (`sync-upstream` merges an upstream repo's branch
  into a fork via `git merge --squash` -- which stays out of a `MERGE_HEAD`
  state so `open-sync-pr`'s `git switch -C` works -- then lets `open-sync-pr`
  commit the merge and open the PR;
  both syncs pick their token with `choose-push-token`, [notes](../../.github/actions/choose-push-token/NOTES.md));
  `request-dependabot-review.yml` similarly calls the internal
  `build-reviewer-args` composite ([notes](../../.github/actions/build-reviewer-args/NOTES.md)) for its reviewer-list
  split/trim logic; `slide-major-tag.yml` runs on dispatch, after a
  selftest workflow finishes on `main`, and on a schedule, only in this repo.
