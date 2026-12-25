- `check-page-length` no longer counts lines that define a TeX macro,
  which show nothing on the page,
  so a page does not pass the limit because the shared macros file grew (#2853).
