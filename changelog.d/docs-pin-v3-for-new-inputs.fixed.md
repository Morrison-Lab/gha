- In the docs and `examples/`, 14 workflows now pin `@v3` instead of `@v2`,
  because `@v2` last moved on 2026-11-11 and lacks inputs their pages show,
  such as `install-jags` in `lint-changed-lines.yml` (gha#2367).
  At `@v3`, `claude-code-review.yml` needs `checks: read` in the caller's `permissions:` block.
