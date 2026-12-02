- Diff-scoped checks now read a line whose only change is how it writes a conditioning bar as moved.
  A `\mid` rewritten with `\condE`, `\condVar`, `\given`, or `\setbuild` no longer makes every other check judge the old line again.
