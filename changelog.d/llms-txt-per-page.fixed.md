- `render-per-file.py` keeps every html page in `llms.txt`.
  Quarto adds no entry to an existing file in a one-page render, so
  [a site with `html` in `per-file-formats` listed one page](https://github.com/Morrison-Lab/gha/issues/3195),
  and an incremental publish never listed a new page.
