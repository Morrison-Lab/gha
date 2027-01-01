- `check-page-length` now counts a file that an included file includes
  when the path is written from the page's folder, as Quarto reads it (#3429).
  It skipped such a file before, so a page over the limit could pass.
  A page whose count rises above a limit fails the next pull request that adds to it.
  For each page that the pull request adds to and the check measures,
  the job log now lists the includes that name no file.
