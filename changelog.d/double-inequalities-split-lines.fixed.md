- `check-double-inequalities.yml`: a double inequality split across the lines of one `$$ ... $$` display,
  such as `0 <` on one line and `x < 1` on the next, is now flagged.
  Rows separated by `\\` are still not joined.
  A chain of three or more relations that wraps onto a second line is no longer flagged for its first line
  ([#1204](https://github.com/Morrison-Lab/gha/issues/1204)).
