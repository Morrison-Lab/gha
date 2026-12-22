- **Each OpenCode review keeps its own session database** ([#2639](https://github.com/Morrison-Lab/gha/issues/2639)).
  Self-hosted runners on one host share a home folder, so parallel reviews shared one database file.
  When it was damaged, every later review there failed with "file is not a database", and a rerun did not help.
  The review step now points OpenCode's data and state folders at a new temporary folder.
