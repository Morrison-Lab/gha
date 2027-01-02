# Notes: `content-checks`

## Design

- `content-checks/` (Python, gha#1848) is not a check either: it runs every bundled content check from one caller,
  so merging a check here is all of its wiring.
  It bundles a check whose `action.yml` has the uniform shape: a `base-ref` input, at most a setup-python step, a step that installs the bundle's own `requirements.txt` (exactly the command in `INSTALL`), and one `python3` step on a script beside it, and env values that are all `${{ inputs.X }}`.
  A check that needs another site's files clones them in its own script (`check-common/priorsites.py`), not in its workflow, or the bundle cannot give them (gha#2473).
  Each check runs with `CONTENT_CHECKS_BUNDLE=true`, so one that needs what many callers lack, such as a sidebar, can skip there with a log line instead of a warning.
  A check of another shape is not bundled and keeps its own caller.
  A bundled check with an `exempt` input (`check-pr-concerns`, `check-pr-size`) is lifted by its label (`mixed-ok`, `size-exempt`), the labels the standalone workflows use (gha#2456).
  The reusable workflow passes the labels from the event payload as `pr-labels`, a JSON array (`toJSON`), so a label name holding a comma or a bracket stays whole and cannot lift a check by one of its parts.
  The script then reads the current labels through `check-common/prbody.py`, with the token it already has for the body,
  so a re-run of a failed job sees a label added since, and the failure clears on the same commit (gha#3267).
  In a public repository the read needs no `pull-requests` permission.
  A private repository's token cannot do it without that permission, and widening permissions breaks callers,
  so there the event's labels are used, which only a reopen, a push, or a label event refreshes.
  The input takes only that JSON form (empty or `null` is no labels), so no label name is ambiguous, and `exempt-labels:` rejects any value that is not a non-empty string.
  The example caller also runs on `labeled` and `unlabeled`, so adding or removing a label runs the checks again (gha#2524).
  `EXEMPT_LABELS` in the script holds the defaults and `exempt-labels:` in the caller's config renames one, for a check that declares an `exempt` input only.
  A check that writes its own section to the job summary writes it to a temporary file, which `run_all` appends after the last row, so the section cannot cut the result table in two.
  It runs each check through `run-check/run-check.sh`, and the checks load `check-common/`, so keep both beside it.
  `run-caller-checks.py` beside it is the pre-push form (gha#2120, gha#2566): in a consumer's checkout it runs the bundle and each standalone caller of a bundled check that the consumer's own workflows call.
  It also runs the `check-ai-tells` caller, an R script the bundle leaves out, when `Rscript` is on the PATH (gha#2772).
  It passes each caller's `with:` values, merges the base in a temporary worktree as CI's merge ref does, and lists the calls it cannot run, so a check that joins the bundle needs nothing there.
  A check that reads other sites gets them by running its workflow's own cloning step (gha#3449), so the default list of sites stays in one place.
  Without them `check-term-links` is wrong both ways: on psw#1217 it passed a commit with 15 unlinked terms, and told the next commit to delete the allow comments that CI needs.
  So it is listed as not run when a clone fails.
  In this repository it reads the selftest steps that run a local check on the pull request's own diff, and `check-diff-scoped.sh` runs it (gha#3440).
