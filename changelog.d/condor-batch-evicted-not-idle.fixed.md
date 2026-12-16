- `condor-batch` no longer removes an evicted job as one that "did not start" (gha#2488).
  An eviction puts a running job back in the queue (`JobStatus` 1), so the idle limit now also asks condor.log for an execute event (001) and leaves a started job to the wait limit.
  The step log now says how many times the job was evicted, and why.
- `condor-batch` keeps the image when it moves a job from a desktop head to a cluster head (gha#2488).
  It cleared the exported `CONDOR_IMAGE` for the desktop head, so the retry on the next head ran its steps on the host, with no image.
