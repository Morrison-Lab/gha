- **Six more steps no longer let a name or a commit subject run a workflow command** (gha#2948).
  `checkout-submodules`, `bump-submodule.yml`, and `altdoc-multiversion-docs.yml` print submodule paths and commit subjects,
  `report-push-failure` prints a whole patch, `preview-deploy.yml` prints what a refused push says,
  and `check-paired-file-change` prints the names of deleted files.
  GitHub now ignores commands while each of them prints.
