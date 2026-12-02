- **`annotation-gate`: allow the notice `check-equation-renders` emits when it skips its crawl.**
  Since gha#2108, `check-equation-renders` skips its browser crawl on a self-hosted runner
  and says so with a notice.
  The gate failed on that notice,
  so a commit whose equation check ran on a self-hosted runner got a red `annotation-gate`,
  as a Morrison-Lab/lds commit on main did on 2026-11-29.
  The notice is now in `default-allow`,
  and a test reads the notice's text from the action,
  so rewording it without updating the gate fails the gate's own tests.
