"""The student-copy step that installs the `renv.lock` packages the cluster image lacks."""

import shlex

# The image's R library comes from the lockfile as it was when the image was built (repo-ci.def), so a package
# added since is missing until the image is rebuilt (gha#3087). The user library is under the job's own home,
# so nothing outlasts the job. renv looks through every library first and installs into the first one.
# A failed install does not fail the step: the render that needs the package fails next and names it.
INSTALL_MISSING = """
missing <- setdiff(names(jsonlite::read_json("renv.lock")$Packages), rownames(installed.packages()));
if (length(missing) > 0) {
  message("The image lacks, so this job installs: ", paste(missing, collapse = ", "));
  library_dir <- Sys.getenv("R_LIBS_USER");
  dir.create(library_dir, recursive = TRUE, showWarnings = FALSE);
  renv::restore(lockfile = "renv.lock", library = c(library_dir, .libPaths()), packages = missing, prompt = FALSE)
} else message("The image has every package in renv.lock.")
"""

# The binary builds repo-ci.def restores from, in place of the lockfile's own CRAN mirror.
REPOSITORY = "https://packagemanager.posit.co/cran/__linux__/noble/latest"


def renv_line() -> str:
    code = " ".join(INSTALL_MISSING.split())
    return (
        'if [ ! -f renv.lock ]; then echo "No renv.lock, so no R packages to install."; '
        f"else RENV_CONFIG_AUTOLOADER_ENABLED=FALSE RENV_CONFIG_REPOS_OVERRIDE={REPOSITORY} "
        f"Rscript -e {shlex.quote(code)} "
        '|| echo "Could not install the missing R packages; a render that needs one fails below."; fi'
    )
