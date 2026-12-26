- `spellcheck` no longer checks the files that `exclude` names
  when the temporary directory is on another file system,
  puts an excluded relative link back,
  and fails when it cannot move an excluded file (gha#2941).
