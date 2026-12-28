- `check-pdf-margins.yml` no longer reads a chunk's own figure file, under `<page>_files/figure-<format>/`.
  Such a picture has no margins, so its axis labels were reported as cut off.
