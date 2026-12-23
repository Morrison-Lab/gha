- **`ai-code-review` no longer skips a pull request that was marked ready seconds after a push** (#2716).
  A new `draft-state` job asks GitHub whether the pull request is a draft,
  where the workflow used to trust the event, which can be out of date.
  A caller with `!github.event.pull_request.draft` in its own `if:`, as the example had,
  must delete that condition to gain this.
