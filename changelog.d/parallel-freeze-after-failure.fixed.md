- `quarto-publish.yml` with `parallel-formats` saves the freeze cache when a
  render job fails, so the next run does not execute the same pages again (gha#2331).
- `prune-stale-freeze.py` removes the whole restored freeze when it fails,
  such as on a malformed dependency pair.
  Before, a failed run could save the unpruned freeze under the new commit,
  and later runs took its old results for current ones.
