- `annotation-gate` no longer fails a commit on `actions/cache`'s warning "Cache save failed.",
  which two jobs of one build usually cause by saving the same cache at once.
  A later run only has to build that cache again.
  A wrong cache path prints the same line, so the gate does not catch a cache that is never saved.
  ([#3406](https://github.com/Morrison-Lab/gha/issues/3406))
