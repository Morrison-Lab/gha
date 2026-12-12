- **`check-citation-locators`**
  (Morrison-Lab/lds#3923, a private repository):
  add a diff-scoped composite action and reusable workflow
  that fails when a pull request writes a citation locator
  that "and" or "&" cuts in two, such as `[@key, Sections 1.1 and 4.1]`.
  Pandoc ends a locator at the first word,
  so a numeric style prints "[4, Sec. 1.1] and 4.1",
  with the tail outside the citation and its link.
  A braced locator (`{Lectures 3 and 4}`) or a list (`Sections 1.1, 4.1`) passes,
  and `<!-- check-citation-locators: allow: <reason> -->` marks a deliberate use.
  Blocks by default; only lines a PR adds count.
