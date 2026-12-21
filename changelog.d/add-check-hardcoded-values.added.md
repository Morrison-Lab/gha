- `check-hardcoded-values`:
  add a composite action and a reusable workflow (gha#2334).
  The check is diff-scoped and warns by default.
  It flags a number typed into the prose of a page whose code could compute it:
  a decimal with three or more significant digits on a page that runs code,
  and a number equal to a literal the page's code assigns.
  Its reference page gives the allow comment and both instructions.
