# Notes: `check-iterate-subscripts`

## Design

- `check-iterate-subscripts/` (Python, stdlib only, lds#2435) flags a gradient-descent iterate written with a subscript (`\vcoef_t`, `\vcoef_{t+1}`) on a line a PR adds, and suggests `\iterpoint{\vcoef}{t+1}` (psw#543).
  It takes the same diff model as `check-fform-paren` (added lines only, moved lines exempt, skip-not-fall-back), and takes its git, diff, and file helpers from `check-common/diffscope.py` and its Markdown masking from `check-common/mdmask.py`, so keep `check-common` beside it.
  It blocks by default (`fail: true`), because the rule is deterministic once the `symbols` (default `vcoef steplen`) and `indices` (default `t \iter`) are named.
  A number index (`\vcoef_0`, often a true parameter) and a letter not in `indices` (`k`, often a coordinate) pass, so a caller adds `k` only where a page uses it for an iteration.
  Its env vars use the `CIS_` prefix.

## Tests

`check-iterate-subscripts/tests/test_check_iterate_subscripts.py` is a pytest suite over
the flagged forms (a bare index, a braced index, `t`, `t-1`, `\iter+1`, both default symbols),
the unflagged ones (`\iterpoint`, a number index, `k` by default, a coordinate such as `{t,j}`, a longer macro name, an escaped backslash),
the skips (fences, spans, comments, front matter, the `allow` comment), the diff scoping with moved lines,
`main()`'s blocking default, its `CIS_FAIL=false` warn mode, and the defaults the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `iterate-subscripts` job in `_selftest.yml`, followed by real
`uses: ./check-iterate-subscripts` calls over a staged page.
