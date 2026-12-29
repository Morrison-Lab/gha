"""Decide how to install R: with r-lib's setup-r, or straight from Posit's packages (gha#3169).

r-lib's setup-r asks api.r-hub.io which R to download, for a pinned version too, and stops when
that service does not answer.
This script asks the service first.
When it does not answer, the script picks the version from Posit's own list and prints the address
of the same package that the service would have named.

Prints `route=r-lib`, or `route=direct` with `version=` and `url=` lines, for $GITHUB_OUTPUT.
"""

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

LOOKUP_URL = "https://api.r-hub.io/rversions"
POSIT_URL = "https://cdn.posit.co/r"
# Seconds to wait before each new try; setup-r itself tries four times after this.
WAITS = (2, 5)
NEWEST = {"release", "latest", "4", "4.x", "4.x.x"}


def service_answers(url, waits=WAITS, opener=urllib.request.urlopen, sleep=time.sleep):
    """Whether the lookup service gives any answer, a refusal such as a 404 included."""
    for wait in (*waits, None):
        try:
            with opener(url, timeout=15):
                return True
        except urllib.error.HTTPError as error:
            if error.code < 500 and error.code not in (408, 429):
                return True
            reason = f"HTTP {error.code}"
        except OSError as error:
            reason = str(error)
        print(f"No answer from {url}: {reason}", file=sys.stderr)
        if wait is not None:
            sleep(wait)
    return False


def pick(wanted, versions):
    """The entry of Posit's version list that setup-r's `r-version` input names, or None."""
    numbered = sorted((v for v in versions if re.fullmatch(r"\d+\.\d+\.\d+", v)),
                      key=lambda v: tuple(map(int, v.split("."))), reverse=True)
    if wanted in NEWEST:
        return next(iter(numbered), None)
    if wanted in versions:
        return wanted
    old = re.fullmatch(r"oldrel(?:[-/](\d+))?", wanted)
    if old:
        minors = list(dict.fromkeys(v.rsplit(".", 1)[0] for v in numbered))
        back = int(old.group(1) or 1)
        if back >= len(minors):
            return None
        wanted = minors[back]
    stem = re.sub(r"(\.x)+$", "", wanted)
    return next((v for v in numbered if v.startswith(stem + ".")), None)


def package_url(version, os_release, arch):
    """Address of Posit's R package for an Ubuntu release, or None for another system."""
    if os_release.get("ID") != "ubuntu":
        return None
    system = "ubuntu-" + os_release["VERSION_ID"].replace(".", "")
    return f"{POSIT_URL}/{system}/pkgs/r-{version}_1_{arch}.deb"


def read_os_release(text):
    """The fields of /etc/os-release."""
    pairs = (line.split("=", 1) for line in text.splitlines() if "=" in line)
    return {key: value.strip().strip('"') for key, value in pairs}


def main():
    """Print the route for the version in $R_VERSION."""
    wanted = os.environ.get("R_VERSION") or "release"
    with open("/etc/os-release", encoding="utf-8") as handle:
        system = read_os_release(handle.read())
    lookup = os.environ.get("SETUP_R_LOOKUP_URL") or LOOKUP_URL
    probe = f"{lookup}/resolve/release/linux-{system.get('ID')}-{system.get('VERSION_ID')}"
    if service_answers(probe):
        print("route=r-lib")
        return
    try:
        with urllib.request.urlopen(f"{POSIT_URL}/versions.json", timeout=30) as reply:
            versions = json.load(reply)["r_versions"]
    except (OSError, ValueError, KeyError) as error:
        print(f"Could not read Posit's version list: {error}", file=sys.stderr)
        versions = []
    arch = {"x86_64": "amd64", "aarch64": "arm64"}.get(os.uname().machine)
    version = pick(wanted, versions)
    url = version and arch and package_url(version, system, arch)
    if not url:
        print(f"No other source has R {wanted} for this runner.", file=sys.stderr)
        print("route=r-lib")
        return
    print(f"route=direct\nversion={version}\nurl={url}")


if __name__ == "__main__":
    main()
