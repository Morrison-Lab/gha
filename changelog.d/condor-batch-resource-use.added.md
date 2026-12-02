- **`condor-batch` logs each job's resource use against its request**.
  When the job ends, the log prints the CPUs, memory, and disk it used,
  requested, and was allocated, from the job-terminated event in `condor.log`,
  so a job that uses more CPUs than it requests shows in the run's log.
