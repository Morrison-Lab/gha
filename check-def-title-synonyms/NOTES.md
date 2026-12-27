# Notes: `check-def-title-synonyms`

## Design

- `check-def-title-synonyms/` (Python, stdlib only) takes its git calls and diff parser from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
  Its readers of code fences, definition divs, and display equations are `check-definition-equations`', loaded by path as its base (gha#1347), so keep that directory beside it too.
