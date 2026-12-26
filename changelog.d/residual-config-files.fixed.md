- `claude.yml` no longer commits a file under `.claude` that the pull request deleted.
  The Claude action puts the base branch's copy back before it runs,
  and the end-of-run commit then added it to the pull request again
  ([ai-config#2403](https://github.com/Morrison-Lab/ai-config/issues/2403)).
