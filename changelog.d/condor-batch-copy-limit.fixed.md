- **`condor-batch` stops waiting on a copy that a hung cluster disk has stalled**.
  A copy to the head that moves no data for `CONDOR_STALL_SECONDS` (default 300) now ends,
  and so does a sweep after a failed copy that takes that long.
  The script then exits 70, so the steps rerun on the runner where the caller allows it.
  Without a limit, the copy waited until the caller's job timeout,
  which cancelled the step before the fallback could run (gha#2592).
