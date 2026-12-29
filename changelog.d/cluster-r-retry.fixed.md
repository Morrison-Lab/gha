- **A cluster render tries a failed R package download again** (#3220).
  One 404 from CRAN for `desc` stopped a render whose pages had all rendered.
  `install-cluster-r-packages.R` now installs the packages still missing a second time,
  from Posit's mirror first.
