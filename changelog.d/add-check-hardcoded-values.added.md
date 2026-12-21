- `check-hardcoded-values`:
  add a composite action and a reusable workflow (gha#2334).
  The check is diff-scoped and warns by default.
  It flags a number typed into the prose of a page whose code could compute it:
  a decimal with three or more significant digits on a page that runs code,
  and a number equal to a literal the page's code assigns.
  Such a number belongs in the prose as inline code.
  `<!-- check-hardcoded-values: allow: reason -->` exempts a line,
  and the reference page gives the writer and reviewer instructions.
