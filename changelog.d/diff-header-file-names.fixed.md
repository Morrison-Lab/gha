- **`check-merge-drops`, `check-source-overlap`, `check-typed-output`, and `lint-markdown` read a file name that holds a space**
  ([#2892](https://github.com/Morrison-Lab/gha/issues/2892)).
  In a diff, git puts a tab after such a name, and these checks kept the tab as part of it.
  `check-merge-drops` then could not find the file in the merge,
  so it could report lines that the merge had reworded or had deleted on purpose.
  `check-source-overlap`, `check-typed-output`, and the list-item splice check in `lint-markdown`
  passed over the lines that a pull request added to the file.
  `check-merge-drops` and `check-source-overlap` now also read a name that git puts in quotation marks,
  such as one that holds a double quotation mark.
  `lint-markdown` still stops on a name with an accented letter
  ([#2913](https://github.com/Morrison-Lab/gha/issues/2913)).
