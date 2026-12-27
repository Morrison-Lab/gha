- `render-per-file.py` now says that an undeclared format's render failed, with
  its exit code, and that the failure only warns because the page does not
  declare that format.
  The old warning said only "the page does not declare that format", which
  read as the cause and hid a missing LaTeX package (gha#2872).
