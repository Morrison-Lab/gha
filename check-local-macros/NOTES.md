# Notes: `check-local-macros`

## Design

  `check-local-macros/` (Python, stdlib only, gha#1077 check 2) flags a macro
  definition command (`\newcommand`, `\def`, `\DeclareMathOperator` and the
  rest) on a line a PR adds, in `.qmd`/`.Rmd`/`.md`/`.tex`/`.sty`/`.cls`/`.html`,
  because new macros belong in `Morrison-Lab/macros`.
  It uses `check-literal-math-letters`'s diff model (added lines only, moved
  lines exempt, skip-not-fall-back, warn-only by default),
  taking its git, diff, and file helpers from `check-common/diffscope.py` and its Markdown masking from `check-common/mdmask.py` (gha#1856).
  It differs in what it skips: a code fence is skipped unless its language is
  `tex`, `latex` or a raw `{=tex}`/`{=latex}`/`{=html}` block, because that is
  where a Quarto page keeps definitions.
  An override file (`macros-override.*` by default) may redefine only a macro
  the library defines; the library's names come from the files in `library`,
  and with none given the override files are reported as unchecked rather than
  treated as clean.

  `check-local-macros/` bundles the same three pieces for flagging macros defined outside `Morrison-Lab/macros`;

## Tests

`check-local-macros/tests/test_check_local_macros.py` is a pytest suite over
what counts as a definition, what is skipped (code fences and spans, HTML
comments, front matter, `%` comments, the `allow` comment), the override rule
(a library macro is allowed, an unknown name is flagged, no library means
unchecked) and the diff scoping (throwaway git repos in `tmp_path`).
CI runs it in the `local-macros` job in `_selftest.yml`, followed by real
`uses: ./check-local-macros` calls over a staged page that defines a macro:
a warn-only call that must pass, a blocking call that must fail, a diff-scoped
call against `HEAD` that must also fail (proving `base-ref` arrives), a call
with no base that must skip, and two that must pass, one per input a wiring
typo would silently drop (`paths-ignore`, `globs`).
The defaults for `globs`, `override-files` and `fail` are declared in the
script, `action.yml` and the reusable workflow, and a test asserts they agree.
