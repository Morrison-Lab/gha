# Notes: `.github/actions/classify-review-verdict`

## Design

- `.github/actions/classify-review-verdict/` -- wraps
  `scripts/classify-review-verdict.sh`, which classifies an extracted review
  text as clean or not and emits `clean` and `verdict` (gha#812).
  It exists for the reason every other composite here does, and the reason is
  worth stating because the bug it fixes was invisible in this repo: the
  posting job of the reusable `claude-code-review.yml` runs in the CONSUMER's
  checkout, which carries none of this repository's script tree, so the plain
  `run: bash .github/workflows/scripts/...` form that #790 shipped exited 127
  in every consumer repo.
  The failure was maximally confusing there, since the reviewer had already
  posted a clean verdict: `post-review` went red on the classify step and
  `require-review` and `require-clean-verdict` cascaded from it, so a PR with
  an approving review read as a failed review pipeline
  (measured on ucdavis/bcs#876, run 33622719245).
  `_selftest.yml` exercises it through two real `uses: ./` calls, one
  Ready-for-merge and one Needs-more-work, asserting BOTH outputs on each:
  `clean` alone is a boolean that a composite hardcoding its outputs would
  also satisfy, so the second call is what proves the passthrough carries the
  script's real answer (gha#813 review).
- The script also reads `UNREVIEWED_SHAS` from the calling step's env:
  the full SHAs of the unreviewed non-merge commits, one per line, which
  `compute-incremental-range.sh` writes and `claude-code-review.yml` sets on this step (gha#2871).
  A "no code changed" claim over unreviewed commits counts only when the review-data payload's
  `new_commits_read` matches that list one to one.
  It is step env, not an input, because the caller pins this composite at `@v3` (the bootstrapping gap).
  Unset or empty, the claim never counts, which is the behaviour before gha#2871.
