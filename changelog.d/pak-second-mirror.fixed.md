- **Site builds on a self-hosted runner no longer stop when one CRAN mirror lacks an old version** (#3336).
  The preview and publish actions and the DOI check ask pak for jsonlite 2.0.0,
  and pak looked for it on one mirror only.
  They now name `cloud.r-project.org` when R names no mirror,
  and try a failed install once more from a second one.
