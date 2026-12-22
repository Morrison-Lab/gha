- **`check-redundant-citations` no longer counts `[@key]` in a code span or an HTML comment as a citation** (gha#2491).
  In every check that masks both, a `<!--` in a code span no longer hides the rest of the file.
