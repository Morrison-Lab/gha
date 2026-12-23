- **`student-copy-render` says so when its `documents` list is empty** (#2084).
  The two document lines print "No documents to render.", as the question line already did,
  and the `fragments` input's description says that an empty value is refused.
  New tests cover failing renders, names that hold a space,
  names that look like shell commands,
  and the round trip of the steps through `GITHUB_OUTPUT`.
