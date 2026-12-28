- **`check-links` treats a refused, cut, or unroutable connection as an unreachable host** (#3120).
  Such a link is now a warning when the change does not add it,
  as a timeout and a "Connection failed" error already were.
  Before, it failed the run on `main` and filed a "Broken links detected" issue
  although no link was broken (Morrison-Lab/psw#1073 and Morrison-Lab/psw#1090).
  A 404 and a DNS error still fail the check.
