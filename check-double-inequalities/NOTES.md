# Notes: `check-double-inequalities`

## Design

- `check-double-inequalities/` (Python, stdlib only, psw's "Avoiding double inequalities", from Ezra's question on Morrison-Lab/pds#492) flags a double inequality in math on a line a PR adds, such as `a < x < b` or `0 \le p \le 1`, where interval membership says it once.
  A clause is exactly three operands joined by two order relations pointing the same way.
  A longer chain, or one mixing in `=`, is an ordering or a derivation and passes.
  It loads `check-precedence-parens`' tokenizer and parser by path, so a group (`\Pr{a < X \le b}`) is a clause of its own, and separators and connectives end one.
  Keep `check-precedence-parens` and `check-common` beside it.
  The lines of one `$$ ... $$` display are tokenized one at a time and parsed together (gha#1204), so `0 <` on one line and `x < 1` on the next is one clause.
  Each token is a `str` that carries its line number, so a clause is in scope when the diff adds any of its lines, and it is reported at the first added one.
  Measured 2026-12-26 over clones of the lab's notes sites: joining the lines raised the hits from 608 to 626 (some sites counted twice, from two clones), and every added one is a bound such as `a \le b \le c` written over two or three lines.
  Measured 2026-11-24 with `whole-tree: true`: 66 hits in pds and 6 in psw, the psw ones on the pages that state the rule.
  It takes the same diff model as `check-precedence-parens` and blocks by default (`fail: true`).
  The allow comment needs a reason: `<!-- check-double-inequalities: allow: <reason> -->`.
  Its env vars use the `CDI_` prefix.

## Tests

`check-double-inequalities/tests/test_check_double_inequalities.py` is a pytest suite over
the flagged forms (every relation spelling, both directions, and a clause inside a macro argument),
the unflagged ones (interval membership, a longer chain, a chain with `=`, opposite directions, a clause split at a separator, and an empty operand),
clauses split across the lines of a display, and the display rows that are not one clause,
the skips, the diff scoping with moved lines,
the blocking default of `main()`, its warn mode, and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
The allow comment's reason is required, and a test pins that.
CI runs it in the `double-inequalities` job in `_selftest-content-checks.yml`, followed by real
`uses: ./check-double-inequalities` calls over a staged page.
