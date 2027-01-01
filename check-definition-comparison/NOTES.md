# Notes: `check-definition-comparison`

## Design

- `check-definition-comparison/` (Python, stdlib only, gha#3372) fails a PR that adds or changes a `#def-` div and has no `Definition compared:` line for its term in the description.
  The writer instruction is ai-config's `shared/writing/informal-definitions.md`, and the reviewer instruction is in its `.claude/agents/adversarial-reviewer.md`.
  A change to the accepted forms needs the same change there.
- It compares whole definitions, not added lines.
  Each definition is reduced to its words and math, and one that the changed files already held at the base passes.
  So a move, a new id, and a change to links, labels, or citations pass with no exemption.
- It asks for quoted words as well as links, because two links alone can be pasted without opening either source.
- One `same meaning` line can name several terms, since a pull request can reword many definitions at once (mcs `e775d71` rewords 20).
  A comparison names one term, since its quotations are about that term.
- Two definitions can share a word, as `def-tree-height` and `def-binary-height` in dsc both bold "height".
  A line covers the changed definition that the name fits best: by id, then by title, then by another word.
  When the name fits two equally well, it covers neither.
- It rejects a part of the template that nobody filled in, because its own message prints the template.
- Known gaps, left to the reviewer: a definition whose body is in an included file, a `same meaning` line on a new definition, and whether a quotation is right.
- It reads the current description through `check-common/prbody.py`, so its caller grants `pull-requests: read`.
- It has the shape that `content-checks` bundles, but does nothing there, because the bundle's callers do not run again when the description changes.

## Measurements

On 2026-12-31, over the last 49 to 54 first-parent commits of each site's local clone:

| Site | Commits | Commits with a flagged definition | Definitions flagged | New | Changed |
| ---- | ------- | --------------------------------- | ------------------- | --- | ------- |
| dsc  | 54      | 7                                 | 27                  | 8   | 19      |
| ifp  | 53      | 14                                | 32                  | 19  | 13      |
| mcs  | 49      | 12                                | 41                  | 11  | 30      |

Each listed change was read.
An early draft also flagged definitions whose only change was a citation in parentheses, and `meaning()` now drops those.
Most changed definitions are rewordings, which is why the `same meaning` form exists.

## Tests

`check-definition-comparison/tests/test_check_definition_comparison.py` covers each form of the line, what does not count as a change, the inputs, and the runs it skips, in throwaway git repositories.
CI runs it in the `definition-comparison` job in `_selftest-content-checks-2.yml`, followed by real `uses: ./check-definition-comparison` calls over a staged page.
