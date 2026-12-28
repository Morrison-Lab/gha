- `check-python-qmd-chunks` now reports findings only on the lines a pull request adds, not every finding in a page it touches,
  and no longer reports the length of a `#|` chunk option.
  It uses the lab's Ruff configuration in a repository with no `ruff.toml`,
  and `content-checks` now runs it in every repository that calls that bundle (Morrison-Lab/lds#4283).
