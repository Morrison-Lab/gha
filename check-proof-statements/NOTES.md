# Notes: `check-proof-statements`

## Design

- `check-proof-statements/` (Python, stdlib only, gha#1351) flags two proof rules (psw#426):
  a proof inside a `content-hidden` wrapper for `revealjs`, in any file a PR adds a line to,
  and reasoning words ("so", "because", and others) on an added line inside a `#thm-`, `#lem-`, `#cor-`, or `#prp-` statement.
  gha#1491 removed the hidden-proof rule on a paraphrase that Ezra did not confirm (2026-11-11), and psw says to show every proof on the slides.
  It loads `check-write-idiom`'s engine like `check-avoided-words`.
  It sets `scan_file.wants_scope`, so `run_check` passes it the added-line set and reports its findings as returned,
  because the hidden-proof rule is file-level, not line-level.
  Its env vars use the `CPS_` prefix.
