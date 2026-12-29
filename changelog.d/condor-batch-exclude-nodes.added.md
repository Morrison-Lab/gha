- **`condor-batch` takes an `exclude-nodes` input**, a list of cluster nodes the job must not run on (gha#2312).
  Name a node there when jobs start on it and then hang.
  Free slots on the listed nodes are not counted when the heads are ranked.
  When the input is empty, the `CONDOR_EXCLUDE_NODES` environment variable supplies the list.
