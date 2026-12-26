- **The `markdownlint` step of `lint-markdown` reads a file whose name looks like a pattern**
  ([#2916](https://github.com/Morrison-Lab/gha/issues/2916)).
  `markdownlint-cli2` reads each file name it is given as a pattern,
  so it passed over `notes (1).md`, `brace{a,b}.md`, `#hash.md`, and `!bang.md` without a message.
  A repository with such a file may see new findings in it.
  The settings that leave files out, such as `ignores` and `gitignore`, still apply.
  `markdownlint-cli2` cannot read a name that holds a backslash,
  so the step now prints the name of each such file.
