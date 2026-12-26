- `lint-changed-files`: lint the changed files in a repository that holds a symlink to itself.
  The unchanged-file list named each changed file again through the symlink,
  so `lintr` excluded all of them and the check passed without reading any (gha#2955).
  Each lint is also reported once instead of once per name.
