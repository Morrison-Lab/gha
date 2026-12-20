- **`check-pr-size` no longer counts a file the PR deletes whole when
  `.gitignore` ignores its path** (#2522).
  Untracking Quarto render output (a `.html` page and its `_files/libs`)
  deleted thousands of lines a reviewer need not read and needed the
  `size-exempt` label.
  Every other deletion still counts.
