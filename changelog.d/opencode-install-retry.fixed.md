- `opencode-code-review.yml`: the install of the OpenCode CLI is tried up to 5 times, 15 seconds apart.
  Before, one 503 on the installer's download failed the review with exit 127, and the comment on the pull request said only "No such file or directory" (gha#2933).
  When every try fails, the comment now says that the install failed.
