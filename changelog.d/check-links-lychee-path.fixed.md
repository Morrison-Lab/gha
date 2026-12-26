- **`check-links`** --
  runs lychee by its install directory after `lychee-action` installs it.
  `lychee-action` runs its entrypoint with `bash -l`,
  and on Debian `/etc/profile` resets the `PATH` that holds lychee's install directory
  (`lychee: command not found`, exit 127), so no link check could run on a self-hosted Debian runner.
