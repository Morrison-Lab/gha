- Five content checks no longer read a `<!--` inside inline code as the start of a comment, which hid the rest of the page:
  `check-solution-citations`, `check-exercise-before-result`, `check-def-commentary`, `check-unexplained-choices`, and `check-unexplained-contrasts` (gha#1246).
  `check-exercise-before-result` also reads underlined headings, a bare `##`, and a quoted include path with a space.
