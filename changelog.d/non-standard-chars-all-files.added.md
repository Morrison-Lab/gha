- `check-non-standard-chars.yml`, and every check suite that runs it, now accepts `*` as its list of extensions.
  It then reads every UTF-8 text file git tracks, whatever its extension, and no longer skips `.claude/`.
  The default lists are unchanged
  ([qwt#140](https://github.com/Morrison-Lab/qwt/issues/140)).
