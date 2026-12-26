- **`lint-markdown` and `lint-qmd` read a file whose name holds an accented letter**
  ([#2913](https://github.com/Morrison-Lab/gha/issues/2913)).
  git puts such a name in quotation marks when it lists files,
  as it does a name that holds a double quotation mark, a backslash, or a tab,
  and both actions took the quoted text as the name.
  `lint-qmd` then stopped with an error.
  So did the code block length and split-table checks in `lint-markdown`,
  and its list-item splice check when `base-ref` was set.
  The `markdownlint` step passed over the file without a message,
  so a repository with such a file may see new findings in it.
  That step still passes over a name that holds a backslash
  or that `markdownlint-cli2` reads as a pattern, such as `notes (1).md`
  ([#2916](https://github.com/Morrison-Lab/gha/issues/2916)).
