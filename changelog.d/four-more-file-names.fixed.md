- **`check-news`, `check-bibliography-dois`, `cleanup-pr-previews`, and `content-checks/run-caller-checks.py`
  read a name that git puts in quotation marks**
  ([#2921](https://github.com/Morrison-Lab/gha/issues/2921)).
  git quotes a name that holds an accented letter, a double quotation mark, a backslash, or a tab
  when it lists files,
  and these steps took the quoted text as the name.
  `check-news` did not count a changelog fragment with such a name.
  `check-bibliography-dois` checked the `.bib` files of a submodule at such a path instead of skipping them.
  `cleanup-pr-previews` left a stray submodule entry with such a name on `gh-pages`.
  `run-caller-checks.py` did not show the files of such a submodule to the checks.
- **`check-bibliography-dois` skips a submodule whose path holds `[`, `*`, or `?`, and nothing else**
  ([#2921](https://github.com/Morrison-Lab/gha/issues/2921)).
  It used the path as a pattern,
  so for a submodule at `a[b]` it checked that submodule's `.bib` files and skipped the repository's own files in `ab`.
