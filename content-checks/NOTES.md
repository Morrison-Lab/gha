# Notes: `content-checks`

## Design

- `content-checks/` (Python, gha#1848) is not a check either: it runs every bundled content check from one caller,
  so merging a check here is all of its wiring.
  It bundles a check whose `action.yml` has the uniform shape: a `base-ref` input, at most a setup-python step, a step that installs the bundle's own `requirements.txt` (exactly the command in `INSTALL`), and one `python3` step on a script beside it, and env values that are all `${{ inputs.X }}`.
  A check that needs another site's files clones them in its own script (`check-common/priorsites.py`), not in its workflow, or the bundle cannot give them (gha#2473).
  Each check runs with `CONTENT_CHECKS_BUNDLE=true`, so one that needs what many callers lack, such as a sidebar, can skip there with a log line instead of a warning.
  A check of another shape is not bundled and keeps its own caller.
  A bundled check with an `exempt` input (`check-pr-concerns`, `check-pr-size`) is lifted by its label (`mixed-ok`, `size-exempt`), the labels the standalone workflows use (gha#2456).
  The reusable workflow passes the labels from the event payload as `pr-labels`, a JSON array (`toJSON`), so a label name holding a comma or a bracket stays whole and cannot lift a check by one of its parts; it needs no `pull-requests` permission, because widening permissions breaks callers.
  The input takes only that JSON form (empty or `null` is no labels), so no label name is ambiguous, and `exempt-labels:` rejects any value that is not a non-empty string.
  The payload freezes the labels, so a reopen or a push refreshes them.
  The example caller also runs on `labeled` and `unlabeled`, so adding or removing a label runs the checks again; a re-run replays the old payload (gha#2524).
  `EXEMPT_LABELS` in the script holds the defaults and `exempt-labels:` in the caller's config renames one, for a check that declares an `exempt` input only.
  A check that writes its own section to the job summary writes it to a temporary file, which `run_all` appends after the last row, so the section cannot cut the result table in two.
  It runs each check through `run-check/run-check.sh`, and the checks load `check-common/`, so keep both beside it.
  `run-caller-checks.py` beside it is the pre-push form (gha#2120, gha#2566): in a consumer's checkout it runs the bundle and each standalone caller of a bundled check that the consumer's own workflows call.
  It also runs the `check-ai-tells` caller, an R script the bundle leaves out, when `Rscript` is on the PATH (gha#2772).
  It passes each caller's `with:` values, merges the base in a temporary worktree as CI's merge ref does, and lists the calls it cannot run, so a check that joins the bundle needs nothing there.
