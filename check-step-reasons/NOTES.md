# Notes: `check-step-reasons`

## Design

- `check-step-reasons/` (Python, stdlib only, gha#2923) flags a relation row of a displayed derivation that has no reason beside it.
  It came from a pds solution that said "From the definition" and began one step later, with nothing beside any row (Ezra, 2026-12-25).
  A chain is three or more relation rows, and a row with its own left side starts a new chain, so a list of separate equations never counts.
  A row with no relation belongs to the row above it, and so does its reason.
  A display inside another is read on its own, and the outer one is read too.
  A step from numbers alone to numbers alone is arithmetic and passes.
  Definition divs are skipped: a chain there writes one definition in several forms, or an ordering such as `x_0 < x_1 < ...`.
- The second rule reads the sentence before the display.
  When it says "from the definition", the first row's reason must name a definition, and it applies from two rows up.
  It does not look the definition up, so it cannot see a first row that differs from the definition's own display.
  The reviewer instructions on its reference page cover that.
- The third rule (gha#2929) flags "by definition" in a sentence, or beside a row, that names no definition.
  "By the definition of ..." names one, and a link or reference to a definition or an equation in the same sentence does too.
  A sentence that leads into a chain of rows is the second rule's to read.
  Measured 2026-12-25 over every page of eight notes sites: 3 in pds, 1 each in lds, lads, and sds, and none in the other four.
- `check-derivations` proves the steps of the displays that opt in.
  This check only asks that a reason is there.
- It loads `check-definition-equations` for its div reader, so keep that directory and `check-common` beside it.
- Measured 2026-12-25 with `whole-tree: true`: 263 findings in lds, 205 in mds, 158 in lads, 107 in vcods, 89 in pds, 56 in mcs, and 27 in sds.
  About 40 were read by hand, and each was a row with nothing beside it.
  With so many existing rows it is warn-only by default (`fail: false`).
- Its env vars use the `CSR_` prefix.

## Tests

`check-step-reasons/tests/test_check_step_reasons.py` is a pytest suite over the display forms,
what counts as a reason, arithmetic, separate equations, continuation rows, the two definition rules,
the allow comment with its required reason, diff scoping in throwaway git repos, the skip, `main()`'s exit codes,
and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `step-reasons` job in `_selftest-content-checks-2.yml`,
followed by real `uses: ./check-step-reasons` calls over a staged page.
