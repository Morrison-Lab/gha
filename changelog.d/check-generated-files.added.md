- **`check-generated-files`**
  ([ai-config#6610](https://github.com/Morrison-Lab/ai-config/issues/6610)):
  add a blocking composite action and reusable workflow
  that run a caller's generator and fail when a committed generated file no longer matches its source.
  It names each stale file, prints the start of the diff,
  and stops with an error when the tree was already changed before the run
  or the generator exits non-zero.
