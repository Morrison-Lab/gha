- `check-heading-siblings`:
  also flag a page a pull request changes that runs past 500 words with fewer than two sections,
  that is, with no headings or with only one (Ezra, 2026-12-23),
  or that runs past 500 words before its first section (gha#2818).
  A heading that repeats the page title does not count as that first section.
  Consumers on the reusable workflow get both rules without opting in.
  Pass `section-words: '0'` to turn them off.
- `check-heading-siblings`: an include written from the project root (`/lads/_subfiles/...`)
  is now expanded, and a subfile included through a site's symlink to itself is matched to its path in the diff,
  so headings a pull request adds in such subfiles are checked.
  An include inside a one-line HTML comment is no longer expanded, since a reader does not see it.
