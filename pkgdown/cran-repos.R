# The package repositories a cluster build installs from.
#
# R's own default for CRAN is the placeholder "@CRAN@", and install.packages()
# stops on it in a script. Where nothing has set a mirror, use the one the
# cluster image names (`R_REPOS_PPM`), and cloud.r-project.org without it.
cran_repos <- function(repos, image_mirror) {
  if (!"CRAN" %in% names(repos) || repos[["CRAN"]] %in% c("", "@CRAN@")) {
    repos["CRAN"] <- if (nzchar(image_mirror)) {
      image_mirror
    } else {
      "https://cloud.r-project.org"
    }
  }
  repos
}
