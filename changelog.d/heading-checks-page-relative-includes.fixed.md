- `check-heading-siblings` and `check-heading-levels` now read a file that an included file includes
  when the path is written from the page's folder, as Quarto reads it (#3431).
  They skipped the headings of such a file before,
  so a crowded group of headings or a page that starts too deep could pass.
