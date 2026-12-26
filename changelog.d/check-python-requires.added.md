- **`check-python-requires`**
  (`check-python-requires.yml`): flags an import in a `{python}` chunk when no R code of its page names the package,
  so the build stops with `ModuleNotFoundError` on a machine without it (gha#2979).
  It is diff-scoped, blocks by default, and `content-checks` runs it.
