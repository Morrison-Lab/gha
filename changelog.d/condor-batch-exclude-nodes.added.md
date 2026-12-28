- **`condor-batch` takes an `exclude-nodes` input**, a list of cluster nodes the job must not run on (gha#2312).
  Name a node there when jobs start on it and then hang until the wait limit.
  The `CONDOR_EXCLUDE_NODES` environment variable sets the same list, and nodes on it do not count as free slots when the heads are ranked.
