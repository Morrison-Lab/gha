# Notes: `check-self-credits`

## Design

  `check-self-credits/` (Python, stdlib only, gha#1076) bundles the composite action, script, and pytest suite
  for flagging a formal credit to the group's own work: a citation of a bibliography entry the consumer marks as own,
  or a credit phrase ("adapted from", a `Source:` line or div) in the same paragraph as an own site or name;
  the consumer lists its own `urls`, `names`, `authors`, `keys` and `allow-keys` in `.github/own-works.yml`,
  so credits to outside people never match and a link for further reading is never flagged;
  it takes the same diff model and is warn-only by default (`fail: false`);

- `check-self-credits/` (Python, stdlib only) takes its git, diff, listing, file, and path-ignore helpers from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
