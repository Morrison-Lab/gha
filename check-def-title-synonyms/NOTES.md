# Notes: `check-def-title-synonyms`

## Design

- `check-def-title-synonyms/` (Python, stdlib only) takes its git calls and diff parser from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
  Its patterns for code fences, definition divs, and display equations are `check-definition-equations`', loaded by path (gha#1347), so keep that directory beside it too.
  It walks the divs itself, because `find_divs` there keeps only the outermost definition.
