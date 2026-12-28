- **`condor-batch` keeps uv's Pythons where `reticulate` finds them.**
  Inside an image, uv installed Python under `/work/.uvpy`.
  `reticulate` recognizes a Python from uv by `/uv/python/` in its path,
  so each page with a Python chunk downloaded the next older Python instead of using the last one.
  On mlg#519 a run of 330 questions went from 3.13.15 down to 3.12.4,
  and then seven questions stopped with "Python shared library not found".
