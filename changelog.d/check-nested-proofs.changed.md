- **`check-proof-statements` flags a proof nested in the theorem it proves**
  ([gha#3181](https://github.com/Morrison-Lab/gha/issues/3181)).
  A proof div inside a `#thm-`, `#lem-`, `#cor-`, or `#prp-` div prints as part of the statement,
  and no check reported it.
  The finding appears when a pull request adds any line to the file, as for a proof hidden from the slides.
