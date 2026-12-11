- **`preview` and `quarto-publish` no longer overflow the stack on include-heavy pages**
  ([#2413](https://github.com/Morrison-Lab/gha/issues/2413)).
  Both now add `--stack-size=4000` to the Deno V8 options they set, raising V8's default stack of about 1 MB to 4 MB,
  under the runner's 8 MB `ulimit -s`.
  A whole-site render of Morrison-Lab/pds stopped with `RangeError: Maximum call stack size exceeded`
  on a page with 129 includes, inside Quarto's cell-option validation, while the same page rendered alone.
