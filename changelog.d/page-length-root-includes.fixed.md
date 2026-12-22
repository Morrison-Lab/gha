- `check-page-length` expands an include whose path starts with `/`,
  which Quarto reads from the project root (gha#2402).
  Pages built from such includes were undercounted,
  so a page may be reported as over the limit for the first time.
  An edit to an included file now counts as an edit to the page
  when the include path goes through a symlink or is read from the project root.
