- **`check-new-line-breaks`: skips more lines that are not prose, and runs from a command line or GitLab.**
  Morrison-Lab/gla kept its own copy of the script, and the two had drifted apart.
  This brings over what only that copy had, so one script can serve both (gha#1927).
  The check now skips link reference definitions (`[label]: target "title"`),
  underlined headings, tables without leading pipes, and indented code.
  In a blockquote it skips the same blocks as outside one.
  A fence now closes only on a line that holds nothing but the fence,
  and a line that starts with an inline code span no longer opens one.
  A fence or comment that is never closed no longer hides the rest of the file.
  A line deleted from a file in `paths-ignore` no longer exempts the same line added elsewhere.
  The script takes a flag for each `NLB_*` variable (`--base-ref`, `--no-fail`),
  and `--codequality-report` writes a GitLab Code Quality report.
