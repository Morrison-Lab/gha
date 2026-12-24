# Notes: `lint-markdown`

## Tests

`lint-markdown/check_list_item_splices.mjs` (tested by
`node lint-markdown/tests/test_list_item_splices.mjs`) flags list-item merge
splices: a list item spliced directly onto preceding paragraph text
with no intervening blank line (gha#324, gha#895).
CI runs it as part of the `lint-markdown` composite action and job in
`_selftest.yml`.

The condition flags a list item whose immediately-preceding line is non-blank
and belongs to a paragraph rather than an existing list item or block structure (gha#324).
To avoid false positives on ordinary wrapped lists (gha#895), the check walks back
from the preceding line to identify whether it belongs to a preceding list item:
tight wrapped continuations and indented paragraphs of loose list items are recognized,
so the subsequent list item is admitted without requiring an artificial intervening blank line.
Thematic break detection requires matching characters and admits spaced delimiters
(such as `* * *` and `- - -`) per CommonMark.
The check is diff-scoped via `LIST_ITEM_SPLICE_BASE_REF` on PRs (set to `all`
for a full scan, or skipped with a warning when empty).
Negative controls in `test_list_item_splices.mjs` verify that ordinary wrapped lists
(with or without blank lines, and loose multi-paragraph items), fenced code blocks
(` ``` `, `~~~`), table rows, headings, blockquotes, and thematic breaks (compact or spaced)
pass cleanly without triggering splice errors.

`lint-markdown/check_table_splits.mjs` (tested by
`node lint-markdown/tests/test_table_splits.mjs`) flags split GFM tables
(gha#558).
A GFM table whose body rows are split across a blank line without repeating the
delimiter row (`|---|---|`) or a table with a blank line between the header row
and delimiter row loses its tabular rendering in GitHub Flavored Markdown.
The check detects orphaned table rows and split table headers across tracked
Markdown files, with negative controls asserting that standalone tables with
delimiter rows, single pipes in prose/code spans, and fenced code blocks pass
cleanly.

`lint-markdown/tests/test_pathspec.mjs` tests `lint-markdown/_pathspec.mjs`
(and its shared pattern mirrored across `lint-qmd` and `lint-yaml`), asserting
correct ignore compilation, list splitting, and cross-platform path matching
for both POSIX and Windows backslash paths.
