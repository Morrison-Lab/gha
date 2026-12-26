- **Ten more checks and the `preview` action read a file whose name git puts in quotation marks**
  ([#2915](https://github.com/Morrison-Lab/gha/issues/2915)).
  git quotes a name that holds an accented letter, a double quotation mark, a backslash, or a tab
  when it lists files,
  and these steps took the quoted text as the name.
  - `lint-yaml`, `lint-workflows`, `check-python-qmd-chunks`, and the whole-tree mode of `check-source-overlap`
    stopped with an error.
    With `fail` off, `check-python-qmd-chunks` passed without linting any page.
  - `check-one-function-per-file` and `check-duplicate-roxygen` skipped such a file when `base-ref` was set.
  - `check-corollary-sources`, `check-definition-expectation`, `check-result-definition-links`,
    and `check-results-in-remarks` already read an accented letter,
    and skipped a name that holds one of the other characters.
  - `preview` kept the stored results of a changed page with such a name.

  A repository with such a file may see new findings in it.
