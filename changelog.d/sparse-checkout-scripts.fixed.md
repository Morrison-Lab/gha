- **`check-slide-overflow`, `check-accessibility`, and `check-pdf-margins` run again** (#3332).
  Since #3327 each stopped before it checked a page, with `pick-apt-mirror.sh: No such file or directory`,
  because its workflow checks out only part of this repository.
  The checkout now includes `scripts/`.
