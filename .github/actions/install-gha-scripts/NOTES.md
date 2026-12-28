# Notes: `.github/actions/install-gha-scripts`

## Design

- `.github/actions/install-gha-scripts/` -- copies named scripts out of
  `.github/workflows/scripts/`, or `scripts/` if the name is not there,
  into a runner temp directory and outputs that directory,
  so a reusable workflow can call one from inside a `run:` block.
  The deliberate exception to the wrap-and-run shape every other helper here
  uses: `ai-code-review.yml`'s candidate loop makes its decision *inside* a
  shell loop over a dynamic agent list, and a composite cannot be invoked
  mid-loop, so the alternative was inlining the matcher beyond the reach of the
  offline table tests this repo relies on for exactly that class of logic
  (gha#362).
  `update-snapshots.yml` uses it to wrap an R install in `with-r-install-lock.sh`,
  which the composites reach by path (gha#1424).
  It resolves via `github.action_path` for the same reason `run-review-guard`
  does.
  Two behaviours are load-bearing: a name carrying a path separator is refused
  rather than sanitized, since every real caller names a bare filename; and a
  missing script is an error rather than a silent no-op, which would leave the
  calling loop invoking a file that is not there.
