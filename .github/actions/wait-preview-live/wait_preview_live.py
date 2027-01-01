"""Wait until a PR preview that was just pushed to gh-pages is live (gha#3415).

preview-deploy.yml writes a stamp file, unique to the run, into the preview
before the push. This script reads that file from the preview's URL until it
holds the stamp, which shows that a GitHub Pages build that includes the push
has gone live. It reads the served file rather than the Pages API, so the job
needs no `pages: read` permission, which every caller would have to grant.
"""

import os
import re
import sys
import time
import urllib.error
import urllib.request

POLL_SECONDS = 15
STAMP_FILE = "preview-stamp.txt"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Report a redirect instead of following it."""

    def redirect_request(self, *args, **kwargs):
        return None


def read_stamp(url):
    """Return the HTTP status and the text the stamp file holds, or (0, '') on a network error."""
    opener = urllib.request.build_opener(NoRedirect)
    request = urllib.request.Request(url, headers={"Cache-Control": "no-cache", "User-Agent": "gha-wait-preview-live"})
    try:
        with opener.open(request, timeout=20) as answer:
            return answer.status, answer.read().decode("utf-8", "replace").strip()
    except urllib.error.HTTPError as error:
        return error.code, ""
    except (urllib.error.URLError, TimeoutError, OSError):
        return 0, ""


def wait(url, stamp, minutes):
    """Return 'true' once the stamp is served, 'skipped' behind a sign-in, or 'false' when the time is up."""
    deadline = time.monotonic() + minutes * 60
    while True:
        status, text = read_stamp(f"{url}?t={int(time.time())}")
        if status == 200 and text == stamp:
            return "true"
        # A private Pages site sends a reader to sign in, which this job
        # cannot do, so waiting would only hold the runner.
        if 300 <= status < 400:
            print(f"The preview answers with a redirect (HTTP {status}), so it is behind a sign-in; not waiting.")
            return "skipped"
        # A plain line, not a notice: the annotation gate would fail every
        # caller's commit on a routine timeout (gha#2232).
        if time.monotonic() >= deadline:
            print(f"The preview was not live after {minutes} minutes (last answer: HTTP {status}); posting its link anyway.")
            return "false"
        time.sleep(POLL_SECONDS)


def main():
    """Read the settings, wait, and write `live=true|false|skipped`."""
    minutes = os.environ["WPL_WAIT_MINUTES"].strip()
    if not re.fullmatch("[0-9]+", minutes):
        print("::error::wait-minutes must be a whole number of minutes, 0 or more.")
        return 1
    base = os.environ.get("WPL_PREVIEW_URL", "").strip().rstrip("/")
    stamp = os.environ.get("WPL_STAMP", "").strip()
    if int(minutes) == 0 or not base or not stamp:
        print("The wait for the preview to go live is off.")
        live = "skipped"
    else:
        live = wait(f"{base}/{STAMP_FILE}", stamp, int(minutes))
        if live == "true":
            print(f"The preview is live at {base}/.")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
        out.write(f"live={live}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
