# Notes: `check-tautological-equations`

## Design

- `check-tautological-equations/` (Python, stdlib only, Ezra's question of 2026-11-19 on Morrison-Lab/mds#835) fails when the two sides of an equality render identically once the shared macros are expanded, such as `\bform{\matr{A}}{\vx}{\vy} \eqdef \tp{\vx} \matr{A} \vy`.
  It expands every macro the macros file defines (`\providecommand`, `\newcommand`, `\renewcommand`, `\def` with parameters, and `\DeclareMathOperator`, multi-line bodies included), splits each equation only at a top-level relation (not inside braces, parentheses, or brackets in any mix, `\left...\right`, or a non-alignment environment), and compares neighbouring sides after dropping spacing, sizing, `\tag`, `\label`, single-token groups, and trailing punctuation.
  An argument-free macro that expands to a relation (`\eqdef`) is a split point, and in an alignment a row opening with a relation continues the previous row's chain.
  It takes the same diff model as `check-macro-expansions`, but an equation is reported when a PR adds any of its lines, and it blocks by default (`fail: true`).
  Measured 2026-11-19 over lds, mds, pds, sds, mcs, and psw: 13 hits in about 57,000 equations, four of them notation tautologies and the rest deliberate reflexivity statements that take `<!-- check-tautological-equations: allow -->`.
  Its env vars use the `TE_` prefix.
- **Same symbol** (gha#3128): the check also flags two argument-free macros of different concepts that print the same symbol in one equation, such as `\Noise` and `\noise` in a pds theorem that printed "Pr(ε ≤ ε)".
  It lives here, not in a check of its own, because it needs this check's expander and equation reader, and every caller gets it with no new workflow.
  It expands only the macros that take arguments, so each argument-free macro stays whole and can be named in the message.
  Two uses match only when the reader sees the same thing: the same accents, primes, scripts, and following parenthesis (`_marks_after`).
  A numeric power or a transpose is ignored, so `\Noise^2 \le \noise` is still a hit.
  Without the subscript, `\machineps_{\text{mach}} / \smallconst` was a false alarm five times in lds.
  Without the parenthesis, `\haz(t) = \rate` was one twice in pds.
  An alias, an `\h`/`\e` pair, and a row of `synonyms.csv` name one concept.
  An alias is not always a synonym (`\crossentropy` is an alias of `\entropy`), and the check misses such a pair on purpose.
  Add a row to `synonyms.csv` only for macros that name one object.
  Give two objects two symbols in Morrison-Lab/macros instead.
  Measured 2026-12-28 with `whole-tree: true` over psw, pds, sds, mds, and lds, with psw's copy of the macros: 5 hits in about 46,000 equations, all `\Noise` beside `\noise` in pds.
