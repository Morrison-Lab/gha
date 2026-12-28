- **`check-links` treats a refused, cut, or unroutable connection as an unreachable host** (#3120).
  Such a link is now a warning when the change does not add it,
  as a timeout and a "Connection failed" error already were.
  Before, it failed the run on `main` and filed a "Broken links detected" issue
  although no link was broken (Morrison-Lab/psw#1073 and Morrison-Lab/psw#1090).
- **`check-links` fails on a host name that does not exist, wherever the link is** (#3121).
  lychee words that case as "Connection failed",
  so a link to a misspelled or lapsed domain was only a warning on `main`,
  although the reference page said that it fails the check.
  A runner behind a proxy cannot tell the two cases apart,
  so such a link is still a warning there.
