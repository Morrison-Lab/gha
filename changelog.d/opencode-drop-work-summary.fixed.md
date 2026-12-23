- **OpenCode review comments no longer end with the model's summary of its own work** ([#2689](https://github.com/Morrison-Lab/gha/issues/2689)).
  When a run filled the model's context, OpenCode printed that summary with the review.
  It quotes the review instructions, so a merge gate could read `REQUEST_CHANGES` in it as the verdict of a clean review.
  A clean review followed by a summary that says work was left is now reported as a failed review.
