- `check-sources-record` no longer reports an include inside a git submodule,
  such as `latex-macros/macros.qmd`, as unreadable when it checks an NC or SA
  license notice.
  The caller's checkout leaves submodules empty, so every page that loads the
  shared macros failed the check (Morrison-Lab/mcs#490).
  A submodule's text is another repository's, so it is left out of the search.
