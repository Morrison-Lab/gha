- **The quota-skip notice no longer publishes an account email address**
  (#2759).
  Its "Account:" line printed `vars.CLAUDE_CODE_ACCOUNT_EMAIL` as set,
  so a repository that stores an address there posted it on every
  quota-skipped PR, public ones included.
  An address in the account or in the API message is now masked to its first
  letter and its domain, so the line still says which account ran out.
  A nickname with no `@` is shown unchanged.
