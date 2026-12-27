# Notes: `check-definition-equations`

## Design

- `check-definition-equations/` (Python, stdlib only) takes its git, diff, and file helpers from `check-common/diffscope.py` (gha#1856) and its diff arguments from `check-write-idiom`'s engine, so keep both directories beside it.
  Its `prose-only` rule (gha#2346) warns about a definition with no display equation, and never blocks unless a caller sets `prose-only: fail`.
  It re-exports `_run_git`, `_read_lines`, `_split_list`, and `_env_flag` for `check-definition-expectation`, `check-results-in-remarks`, and `check-result-definition-links`, which load it as their base, until each moves onto the module directly.
  `check-def-title-synonyms` also loads it, for `next_fence`, `DIV_RE`, `def_ident`, `displays`, `outside_displays`, and `DEFINER_RE`.
