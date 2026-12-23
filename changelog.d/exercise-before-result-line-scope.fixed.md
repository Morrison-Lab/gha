- `check-exercise-before-result` now reports an inline result div only when the diff adds a line between its opening and closing fences
  ([#2694](https://github.com/Morrison-Lab/gha/issues/2694)).
  An edit anywhere in a chapter used to report every older inline result in that chapter.
  A result in its own included file is still judged by any line of that file.
