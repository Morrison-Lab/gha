# Notes: `check-fform-paren`

## Design

  `check-fform-paren/` (Python, stdlib only, gha#1082) flags `\name\paren{...}` (or `\sb{`, `\cb{`) on a line a PR adds when the macros file defines `\namef`,
  and suggests `\namef{...}`.
  It takes its diff model from `check-common/diffscope.py` (gha#1856): added lines only, moved lines exempt, skip-not-fall-back, warn-only by default.
  It takes its Markdown masking from `check-common/mdmask.py` (gha#1856), so keep `check-common` beside it.
  The known f forms are read from `macros-file` (`latex-macros/macros.qmd` by default), and a missing file skips with a warning, because without it no f form is known;

## Tests

`check-fform-paren/tests/test_check_fform_paren.py` is a pytest suite over
the f-form reading, what is flagged and what is not (a bare `\paren{`, a macro
with no f form, the f form itself), the skips (code fences and spans, HTML
comments, front matter, the `allow` comment), the diff scoping (throwaway git
repos in `tmp_path`), the missing-macros-file skip through `main()`, and the
defaults the script, `action.yml` and the reusable workflow must agree on.
CI runs it in the `fform-paren` job in `_selftest.yml`, followed by real
`uses: ./check-fform-paren` calls over a staged macros file and page.
Five mutations were confirmed to turn a named case red: matching nothing,
dropping the f-form condition, dropping the moved-line exemption, never
opening a code fence, and treating a missing macros file as readable.
