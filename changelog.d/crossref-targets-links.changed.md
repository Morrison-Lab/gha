- **`check-crossref-targets`** also flags a link to an id that nothing defines,
  such as `[squares](#exr-squares)`, which goes nowhere without any warning,
  and it counts the ids an `aliases` attribute lists as defined
  ([gha#1273](https://github.com/Morrison-Lab/gha/issues/1273)).
