"""Wait until no GitHub Pages build of this repository is running."""

import json
import os
import re
import subprocess
import sys
import time

BUILD_PATH = "dynamic/pages/pages-build-deployment"
POLL_SECONDS = 20


def running_builds(repository):
    """Return the ids of the Pages builds that have not completed.

    One request reads every run and its status together. Asking for the
    `queued` runs and then for the `in_progress` ones misses a build that
    changes from one to the other, or is in neither, between its two jobs
    (gha#3413).
    """
    # One page is enough: a push cancels the build before it, so a build that
    # has not completed is among the newest.
    url = f"repos/{repository}/actions/runs?event=dynamic&per_page=100"
    answer = subprocess.run(["gh", "api", url], check=True, stdout=subprocess.PIPE)
    runs = json.loads(answer.stdout)["workflow_runs"]
    return [run["id"] for run in runs if run["path"] == BUILD_PATH and run["status"] != "completed"]


def wait(repository, minutes):
    """Return True once no build is running, or False when the time is up."""
    deadline = time.monotonic() + minutes * 60
    while True:
        builds = running_builds(repository)
        if not builds:
            return True
        if time.monotonic() >= deadline:
            return False
        print(f"Waiting for Pages build {builds[0]} to finish.", flush=True)
        time.sleep(POLL_SECONDS)


def main():
    """Read the settings, wait, and report how the wait ended."""
    minutes = os.environ["WPB_WAIT_MINUTES"].strip()
    if not re.fullmatch("[0-9]+", minutes):
        print("::error::wait-minutes must be a whole number of minutes, 0 or more.")
        return 1
    if int(minutes) == 0:
        print("The wait for a running Pages build is off.")
        return 0
    if wait(os.environ["GITHUB_REPOSITORY"], int(minutes)):
        print("No Pages build is running.")
    else:
        print(f"::notice::A Pages build was still running after {int(minutes)} minutes. The next push to gh-pages cancels it.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
