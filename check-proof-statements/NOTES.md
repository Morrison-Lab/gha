# Notes: `check-proof-statements`

## Design

- `check-proof-statements/` (Python, stdlib only, gha#1351) flags four proof rules (psw#426, gha#3181, gha#3182):
  a proof inside a `content-hidden` wrapper for `revealjs`, in any file a PR adds a line to,
  a proof inside the `#thm-`, `#lem-`, `#cor-`, or `#prp-` div it proves, with the same file-level scope,
  reasoning words ("so", "because", and others) on an added line inside a `#thm-`, `#lem-`, `#cor-`, or `#prp-` statement,
  and wording that defines notation for the whole page ("in this chapter", "the ... notation ... means") on an added line inside a proof.
  On 2026-12-29 the notation rule had no finding in the 1,466 proofs of twelve notes sites, after rme#2050 fixed the one that prompted it.
  gha#1491 removed the hidden-proof rule on a paraphrase that Ezra did not confirm (2026-11-11), and psw says to show every proof on the slides.
  `check-one-div-per-subfile` leaves nested divs out, so this check is the one that reports a nested proof.
  It loads `check-write-idiom`'s engine like `check-avoided-words`.
  It sets `scan_file.wants_scope`, so `run_check` passes it the added-line set and reports its findings as returned,
  because the hidden-proof and nested-proof rules are file-level, not line-level.
  A diff that only deletes or moves lines has an empty added-line set but can still nest a proof (gha#3196).
  For such a file the scanner also scans the merge-base version, and it reports a nesting that version lacked.
  A nesting is identified by the id of the result that holds the proof.
  Its env vars use the `CPS_` prefix.
