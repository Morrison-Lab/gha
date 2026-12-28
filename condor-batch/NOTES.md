# Notes: `condor-batch`

## Design

- `condor-batch/` holds `condor-batch.sh`, which `.github/actions/condor-batch` runs to send a job's steps to the WWU CS clusters as one HTCondor job,
  and `image/`, the Apptainer recipes those jobs run in.
  A repository that needs its own render image uses `image/repo-ci.def` through `image/build-repo-ci.sh <repo>`,
  and declares what differs in its own `.github/ci-image/` (`apt-packages.txt`, `tlmgr-packages.txt`, and the required `test.sh`),
  rather than gaining a recipe here (gha#2064).
  `.github/actions/student-copy-render` runs a grading repository's student-copy check as one such job, with its lines from `student-copy-render/`.
  The job first installs any `renv.lock` package the image lacks into its own user library (gha#3087),
  so a new package needs no image rebuild before its pull request can pass.
  Rebuild the image when convenient, to save that install on every run.
