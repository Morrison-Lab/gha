- **`make-lab-stubs`**, a script that writes downloadable copies of a site's lab pages without their solutions.
  Each page gets a Quarto file, a Jupyter notebook, a Python script, and an R script.
  The new `lab-stubs` bundle copies the script to a site.
  It comes from lds, and now works for any notes site.
  A link to an id of another site, such as `@sds:def-sample-mean`, now opens that site's page,
  where the lds copies held a dead address
  ([sds#761](https://github.com/Morrison-Lab/sds/issues/761)).
