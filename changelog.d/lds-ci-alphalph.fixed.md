- `condor-batch/image/lds-ci.def` installs the `alphalph` LaTeX package,
  which lds's handouts load for their prerequisite footnotes,
  so an lds PDF render on the cluster no longer stops on the read-only TinyTeX
  (gha#2872, seen on Morrison-Lab/lds#4323).
