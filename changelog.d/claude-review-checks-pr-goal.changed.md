- **The Claude review now checks a PR against its goal**, not only against style rules.
  The prompt in `.github/actions/run-claude-review-attempt/action.yml` tells the reviewer
  to read the PR description and the issues it closes,
  state the goal under a `### Goal` heading,
  and report as blocking any part of the goal the diff leaves undone or undoes.
  On later rounds it checks that a fix for an earlier finding did not delete
  something the request asked for.
  Before this, a review passed a head that had deleted a citation its request asked for,
  because the deletion broke no rule
  ([gha#2390](https://github.com/Morrison-Lab/gha/issues/2390)).
