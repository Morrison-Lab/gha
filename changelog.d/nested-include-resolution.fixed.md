- `check-geometric-figures` and `check-function-graphs` now resolve a nested `include` the way Quarto does,
  trying the including subfile's directory, then each ancestor up to the repository root,
  and following a symlink such as mds's `mds -> .` to the tracked file.
  Before, an mds definition whose include was written `mds/_subfiles/...` never found the example after it,
  so every mds function definition was flagged (gha#2264).
