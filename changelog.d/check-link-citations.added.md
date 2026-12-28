- **`check-link-citations`**
  (Morrison-Lab/ai-config#6605):
  add a diff-scoped composite action and reusable workflow
  that fails when a pull request ends a sentence with a link in parentheses,
  such as `([a tutorial](https://ubuntu.com/...)).`,
  in a repository that keeps a bibliography.
  The source belongs in the bibliography, cited as `[@key]`.
  Links to GitHub and to the lab's own sites pass,
  and `<!-- check-link-citations: allow: <reason> -->` marks a deliberate use.
  Blocks by default; only lines a PR adds count.
