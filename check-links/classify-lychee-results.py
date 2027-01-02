#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""Decide the check-links verdict from lychee's JSON report (gha#1052).

lychee fails on every rejected link, including a 5xx from a host that is
briefly down. A github.com outage then fails every PR in every consumer,
for links in files the PR never touched. With a diff base, this script
demotes such a 5xx to a warning unless the link sits on a line the PR adds.
A link the merge base already holds is one the PR moved, not one it added,
so it is demoted too (gha#2993).
A host that cannot be reached at all (a timeout, or a network error saying
the connection failed, was refused, was cut, or had no route) is treated the
same way (gha#2121, gha#3120): it says the host is down, not that the link is
dead. Every other failure (a 404, a host name that does not exist, any other
network error) still blocks. lychee words a missing host name as "Connection
failed" too, so this script looks the name up itself (gha#3121).
A 404 from a host whose home page is a 404 too means the whole site is down,
so it is also treated as unreachable (gha#3201); this script asks for that page.

Environment:
  LYCHEE_JSON      path to lychee's ``--format json`` report (required)
  LYCHEE_EXIT      lychee's exit code (required): 0 clean, 2 link failures,
                   anything else a tool or configuration error
  LINKS_BASE_REF   which 5xx, unreachable-host and bad-certificate failures
                   block: ``all`` (the composite's default) means every one does, as lychee
                   itself decides; empty means none do (no line is known to
                   be added, as on a push); anything else is a git ref, and
                   one blocks only when it is on a line added since the
                   merge base of that ref and HEAD, and the merge base
                   holds the link nowhere
  LINKS_FAIL       ``true`` (default) exits 1 on a blocking failure
  LINKS_FAIL_IF_EMPTY  ``true`` exits 1 when lychee found no links

Exit status: 0 pass, 1 blocking failure, 2 unusable input.
"""

import json
import os
import re
import socket
import subprocess
import sys
from functools import lru_cache
from http.client import HTTPException
from typing import Callable, Dict, List, Optional, Set, Tuple
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, getproxies_environment, urlopen

_HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")
_MAPS = ("error_map", "timeout_map")


class UnusableReport(Exception):
    """The report cannot be trusted to describe the run."""


def _truthy(value: str) -> bool:
    return value.strip().lower() in ("true", "1", "yes")


def _normalize_path(path: str) -> str:
    # Strip a `./` prefix only; lstrip("./") would eat the dot of `.github/`.
    path = path.replace("\\", "/")
    while path.startswith("./"):
        path = path[2:]
    return path


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", "-c", "core.quotePath=false", *args],
        check=True, capture_output=True, text=True,
    ).stdout


def added_lines(base_ref: str) -> Dict[str, Set[int]]:
    """{repo-root-relative file: {new-file line numbers}} added since the
    merge base of base_ref and HEAD.

    Raises subprocess.CalledProcessError when git cannot compute the diff.
    The header parsing follows check-quarto-prose's _added_line_numbers.
    """
    diff = _git("diff", "--unified=0", "--no-color", f"{base_ref}...HEAD")
    result: Dict[str, Set[int]] = {}
    cur: Optional[str] = None
    lineno = 0
    in_hunk = False
    for raw in diff.split("\n"):
        if raw.startswith("diff "):
            in_hunk = False
            continue
        # Before the first "@@" these are headers; inside a hunk they are
        # a removed "-- x" or an added "++ y" line.
        if raw.startswith("--- ") and not in_hunk:
            continue
        if raw.startswith("+++ ") and not in_hunk:
            target = raw[4:].split("\t", 1)[0]
            if len(target) >= 2 and target[0] == '"' and target[-1] == '"':
                target = target[1:-1]
            if target == "/dev/null":
                cur = None
            else:
                cur = _normalize_path(target[2:] if target.startswith("b/") else target)
                result.setdefault(cur, set())
            continue
        if raw.startswith("@@"):
            in_hunk = True
            m = _HUNK_RE.match(raw)
            lineno = int(m.group(1)) if m else 0
            continue
        if raw.startswith("+"):
            if cur is not None:
                result[cur].add(lineno)
            lineno += 1
    return result


def repo_path(path: str, root: str, cwd: str) -> Optional[str]:
    """A report key as a path relative to the repository root, or None.

    lychee keys its report by each input as given: relative to the
    directory it ran in, or absolute. git's diff paths are relative to
    the repository root, so both must be brought to that form to compare.
    """
    full = path if os.path.isabs(path) else os.path.join(cwd, path)
    rel = os.path.relpath(os.path.realpath(full), os.path.realpath(root))
    if rel == ".." or rel.startswith(".." + os.sep) or os.path.isabs(rel):
        return None
    return _normalize_path(rel)


def link_in_tree(url: str, commit: str, root: str) -> bool:
    """True when a text file of ``commit`` holds ``url`` as a whole link.

    lychee adds a slash to a bare host, so a closing slash is optional.
    """
    stem = url.rstrip("/")
    if not stem:
        return False
    found = subprocess.run(
        ["git", "-C", root, "grep", "-hIF", "-e", stem, commit, "--"],
        capture_output=True, text=True, errors="replace",
    )
    # The lookahead keeps https://a.org/x from matching https://a.org/x.pdf.
    whole = re.compile(re.escape(stem) + r"/?(?![\w/?=&%#~+:@-]|[.,;][\w/])")
    return whole.search(found.stdout) is not None


class DiffScope:
    """Blocks a 5xx only on a link the diff adds, or in a file git cannot place."""

    def __init__(self, added: Dict[str, Set[int]], tracked: Set[str], root: str, cwd: str,
                 base: str):
        self.added, self.tracked, self.root, self.cwd = added, tracked, root, cwd
        self.base = base

    @classmethod
    def from_git(cls, base_ref: str) -> "DiffScope":
        root = _git("rev-parse", "--show-toplevel").strip()
        tracked = {
            _normalize_path(p)
            for p in _git("-C", root, "ls-files", "-z").split("\0") if p
        }
        base = _git("merge-base", base_ref, "HEAD").strip()
        return cls(added_lines(base_ref), tracked, root, os.getcwd(), base)

    def blocks(self, path: str, entry: dict) -> bool:
        rel = repo_path(path, self.root, self.cwd)
        if rel is None or rel not in self.tracked:
            # A file git does not know cannot be shown untouched, so it blocks.
            return True
        lines = self.added.get(rel, set())
        line = (entry.get("span") or {}).get("line")
        # No span: treat the link as added if the file has any added line.
        on_added_line = line in lines if isinstance(line, int) else bool(lines)
        return on_added_line and not link_in_tree(entry.get("url") or "", self.base, self.root)


def _status_code(entry: dict) -> Optional[int]:
    code = (entry.get("status") or {}).get("code")
    return code if isinstance(code, int) and not isinstance(code, bool) else None


def _int(report: dict, key: str) -> int:
    value = report.get(key)
    if not isinstance(value, int) or isinstance(value, bool):
        raise UnusableReport(f"its '{key}' count is missing or not an integer ({value!r})")
    return value


def failures(report: dict) -> List[Tuple[str, str, dict]]:
    """Every listed failure as (map, path, entry), checked against the report's counts."""
    listed: List[Tuple[str, str, dict]] = []
    for key in _MAPS:
        section = report.get(key, {})
        if not isinstance(section, dict) or not all(isinstance(v, list) for v in section.values()):
            raise UnusableReport(f"its '{key}' is not a mapping of file to list")
        listed += [(key, path, e) for path, entries in section.items() for e in entries]
    counted = _int(report, "errors") + _int(report, "timeouts")
    if counted != len(listed):
        raise UnusableReport(
            f"it counts {counted} error(s) and timeout(s) but lists {len(listed)}"
        )
    return listed


_UNTRUSTED_CERTIFICATE = "SSL certificate not trusted"


def untrusted_certificate(key: str, entry: dict) -> bool:
    """True for an error_map entry whose host's certificate chain lychee rejects.

    That is a fault of the host's chain or the runner's trust store, not a
    dead link (gha#1416: web.stanford.edu on 2026-11-03), so it warns on
    every line, as a 5xx does off the diff. lychee words it
    "Network error: SSL certificate not trusted. Use --insecure ...".
    """
    text = (entry.get("status") or {}).get("text") or ""
    return key == "error_map" and _UNTRUSTED_CERTIFICATE in text


def cached_repeat(key: str, entry: dict, urls: set) -> bool:
    """True for a repeat of a link that lychee already reported.

    lychee reports a URL it meets again in another file as "Error (cached)",
    with none of the first report's wording, so a text test misses it
    and the repeat blocks while the first warns (rme#1439: web.stanford.edu).
    The "Error (cached)" wording was read from rme's lychee 0.24 log on 2026-11-03.
    """
    text = (entry.get("status") or {}).get("text") or ""
    is_cached_error = key == "error_map" and text.startswith("Error (cached)")
    return is_cached_error and entry.get("url") in urls


# The other wordings lychee 0.25.0 gives a certificate it rejects, from
# analyze_certificate_error() in its lychee-lib/src/utils/reqwest.rs.
_BAD_CERTIFICATE_RE = re.compile(
    r"^Network error: SSL certificate (?:error|expired|hostname mismatch|verification failed)\b"
)


def bad_certificate(entry: dict) -> bool:
    """True for a link whose host sent a wrong or expired certificate.

    That is a fault of the host, which a pull request that does not add the
    link cannot fix (gha#3460: theory.cs.princeton.edu on 2027-01-02 failed
    acc#148, which touched no link). A misspelled host name can give the same
    wording, so it blocks the pull request that adds the link, and every run
    on no pull request, which reports a fault that lasts.
    """
    text = (entry.get("status") or {}).get("text") or ""
    return _BAD_CERTIFICATE_RE.match(text) is not None


# The wordings lychee 0.25.0 gives a connection that was not made or was cut,
# from its lychee-lib/src/utils/reqwest.rs. It names the operating system's
# error by kind in "I/O error (...)" when it has no wording of its own for it.
# "Permission denied", "Address already in use" and "Request interrupted" are
# left out: each is a fault of the runner, which should be seen and fixed.
_UNREACHABLE_RE = re.compile(
    r"^Network error: (?:"
    r"Connection (?:failed|refused|reset by server|broken|closed|was closed)"
    r"|Address not available"
    r"|(?:Request|HTTP operation) was canceled"
    r"|No route to host"
    r"|Network unreachable"
    r"|Request timed out"
    r"|HTTP connection channel closed"
    r"|I/O error \((?:HostUnreachable|NetworkDown|ConnectionReset|ConnectionAborted)\)"
    r")"
)


# The lookup errors that mean the name has no address. EAI_AGAIN (a resolver
# that is down for now) is not one. Not every platform defines EAI_NODATA.
_NO_SUCH_NAME = {
    getattr(socket, name) for name in ("EAI_NONAME", "EAI_NODATA") if hasattr(socket, name)
}


@lru_cache(maxsize=None)
def _name_is_missing(host: str) -> bool:
    try:
        socket.getaddrinfo(host, None)
    except socket.gaierror as exc:
        return exc.errno in _NO_SUCH_NAME
    except (OSError, UnicodeError):
        return False
    return False


def _behind_proxy() -> bool:
    # A proxy resolves names itself, so a lookup here says nothing about them.
    return any(scheme in getproxies_environment() for scheme in ("http", "https", "all"))


def _last_url(entry: dict) -> str:
    # After a redirect, lychee still reports the link's own address in "url",
    # though the request that failed was the one to the last redirect.
    hops = (entry.get("redirects") or {}).get("redirects") or []
    return (hops[-1] if hops else entry).get("url") or ""


def missing_host(entry: dict) -> bool:
    """True for a "Connection failed" entry whose host name does not exist.

    lychee 0.25.0 gives a failed name lookup the same words as a connection
    that failed: Rust's lookup error has the kind Uncategorized, and lychee
    keeps "DNS resolution failed" for other kinds (gha#3121).
    """
    text = (entry.get("status") or {}).get("text") or ""
    if not text.startswith("Network error: Connection failed") or _behind_proxy():
        return False
    try:
        host = urlsplit(_last_url(entry)).hostname
    except ValueError:
        return False
    return bool(host) and _name_is_missing(host)


_HOME_PAGE_TIMEOUT_SECONDS = 20


@lru_cache(maxsize=None)
def _home_page_is_404(home: str) -> bool:
    request = Request(home, headers={"User-Agent": "Mozilla/5.0 (check-links)"})
    try:
        with urlopen(request, timeout=_HOME_PAGE_TIMEOUT_SECONDS):
            return False
    except HTTPError as exc:
        return exc.code == 404
    except (OSError, ValueError, HTTPException):
        # No answer about the home page is no evidence that the site is down.
        return False


def site_is_down(key: str, entry: dict) -> bool:
    """True for a 404 from a host that answers 404 for its own home page too.

    link.springer.com did so on 2026-12-29, with a page titled "Application
    Unavailable", and failed five rme pull requests that touch none of its
    links (gha#3201).
    A host that never had a home page (some API and file hosts) looks the
    same, so a dead link there blocks only the pull request that adds it.
    """
    if key != "error_map" or _status_code(entry) != 404:
        return False
    try:
        url = urlsplit(_last_url(entry))
        is_web_page = url.scheme in ("http", "https") and bool(url.hostname)
        is_home = url.path in ("", "/") and not url.query
    except ValueError:
        return False
    # A link to the home page itself has nothing to be compared with.
    return is_web_page and not is_home and _home_page_is_404(f"{url.scheme}://{url.netloc}/")


def unreachable_host(key: str, entry: dict) -> bool:
    """True for a timeout, or an error_map entry whose connection failed or was cut.

    Either means the host did not answer, not that the link is dead
    (gha#2121: web.stanford.edu on 2026-11-20 failed mds#862, pds#474 and
    sds#642 on lines none of them touched; gha#3120: a refused connection and
    an unreachable network each filed a "Broken links" issue on psw on
    2026-12-28).
    A host name that does not exist is not included: a misspelled or lapsed
    name is a dead link.
    Nor is a certificate, TLS, redirect or malformed-response error: there
    the host did answer. bad_certificate() covers the certificate.
    """
    if key == "timeout_map":
        return True
    text = (entry.get("status") or {}).get("text") or ""
    return (
        key == "error_map"
        and _status_code(entry) is None
        and _UNREACHABLE_RE.match(text) is not None
        and not missing_host(entry)
    )


def quarto_anchor(entry: dict) -> bool:
    """True for a link whose anchor lychee did not find in a Quarto file.

    lychee 0.25.0 looks for the anchor of a ``page.qmd#fig-1`` link when the
    config sets ``include_fragments``, but it knows only the ids that Markdown
    gives, not those of Quarto's divs and figures (gha#3136).
    ``check-quarto-links`` knows both, and checks them with ``check-fragments``.
    """
    text = (entry.get("status") or {}).get("text") or ""
    if not text.startswith("Cannot find fragment"):
        return False
    url = urlsplit(entry.get("url") or "")
    return url.scheme == "file" and url.path.lower().endswith((".qmd", ".rmd"))


def classify(
    listed: List[Tuple[str, str, dict]],
    blocks_transient: Callable[[str, dict], bool],
    blocks_certificate: Callable[[str, dict], bool],
) -> Tuple[List[Tuple[str, dict]], List[Tuple[str, dict]]]:
    """Split failures into (blocking, demoted).

    Demoted are an untrusted certificate anywhere, and, off the diff, an
    error_map 5xx, a host that did not answer or sent a wrong or expired
    certificate (each with its cached repeats), or a 404 from a site that is
    down as a whole.
    """
    blocking: List[Tuple[str, dict]] = []
    demoted: List[Tuple[str, dict]] = []
    untrusted_urls = {
        e.get("url") for k, _, e in listed if untrusted_certificate(k, e)
    }
    unreachable_urls = {
        e.get("url") for k, _, e in listed if unreachable_host(k, e)
    }
    bad_certificate_urls = {
        e.get("url") for _, _, e in listed if bad_certificate(e)
    }
    for key, path, entry in listed:
        code = _status_code(entry)
        transient = (
            (key == "error_map" and code is not None and 500 <= code <= 599)
            or unreachable_host(key, entry)
            or cached_repeat(key, entry, unreachable_urls)
            or site_is_down(key, entry)
        )
        certificate = (
            bad_certificate(entry) or cached_repeat(key, entry, bad_certificate_urls)
        )
        if (
            untrusted_certificate(key, entry)
            or cached_repeat(key, entry, untrusted_urls)
            or (transient and not blocks_transient(path, entry))
            or (certificate and not blocks_certificate(path, entry))
        ):
            demoted.append((path, entry))
        else:
            blocking.append((path, entry))
    return blocking, demoted


def _escape(text: str) -> str:
    # Workflow-command data escaping, so a URL cannot end the annotation early.
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def _describe(entry: dict) -> str:
    code = _status_code(entry)
    status = (entry.get("status") or {}).get("text") or "unknown status"
    prefix = f"[{code}] " if code is not None else ""
    return f"{prefix}{entry.get('url', '?')}: {status}"


def _repo_root() -> Optional[str]:
    try:
        return _git("rev-parse", "--show-toplevel").strip() or None
    except (subprocess.CalledProcessError, OSError):
        return None


def _escape_property(text: str) -> str:
    # Workflow-command property escaping, so a comma or colon in a file
    # name cannot end the `file=` value early.
    return (_escape(text).replace(":", "%3A").replace(",", "%2C"))


def _code_span(text: str) -> str:
    # CommonMark: the delimiter must be longer than any backtick run inside.
    longest = max((len(run) for run in re.findall("`+", text)), default=0)
    fence = "`" * (longest + 1)
    # CommonMark strips one space from each end, so pad whenever either end
    # is a space or a backtick; the padding is then what gets stripped.
    pad = " " if text[:1] in (" ", "`") or text[-1:] in (" ", "`") else ""
    return f"{fence}{pad}{text}{pad}{fence}"


def _display_path(path: str, root: Optional[str]) -> str:
    # GitHub attaches `file=` relative to the repository root, while lychee
    # keys its report relative to the directory it ran in.
    # A remote input or stdin is not a file, so it keeps the key as given.
    if not root or "://" in path or path == "stdin":
        return _normalize_path(path)
    rel = repo_path(path, root, os.getcwd())
    return rel if rel is not None else _normalize_path(path)


def _annotate(level: str, path: str, entry: dict, suffix: str = "",
              root: Optional[str] = None) -> str:
    line = (entry.get("span") or {}).get("line")
    loc = f" file={_escape_property(_display_path(path, root))}"
    if isinstance(line, int):
        loc += f",line={line}"
    return f"::{level}{loc}::{_escape(_describe(entry) + suffix)}"


def _summary(blocking, demoted, root: Optional[str] = None) -> str:
    out = ["## Link check", ""]
    out.append(f"{len(blocking)} blocking failure(s), {len(demoted)} demoted warning(s).")
    for title, rows in (("Blocking", blocking),
                        ("Demoted (a 5xx, unreachable host, site that is down or bad "
                         "certificate on a link not added here, or an untrusted "
                         "certificate)", demoted)):
        if rows:
            out += ["", f"### {title}", ""]
            out += [f"- {_code_span(_display_path(p, root))}: {_describe(e)}" for p, e in rows]
    return "\n".join(out) + "\n"


def _scope(base_ref: str) -> Callable[[str, dict], bool]:
    if base_ref == "all":
        return lambda path, entry: True
    if base_ref == "":
        return lambda path, entry: False
    try:
        return DiffScope.from_git(base_ref).blocks
    except (subprocess.CalledProcessError, OSError) as exc:
        detail = getattr(exc, "stderr", "") or str(exc)
        print(f"::warning::cannot diff against base-ref {base_ref!r} "
              f"({detail.strip()}); every 5xx, unreachable host and bad "
              "certificate blocks this run.")
        return lambda path, entry: True


def main() -> int:
    report_path = os.environ.get("LYCHEE_JSON", "")
    exit_raw = os.environ.get("LYCHEE_EXIT", "")
    base_ref = os.environ.get("LINKS_BASE_REF", "all").strip()
    fail = _truthy(os.environ.get("LINKS_FAIL", "true"))
    fail_if_empty = _truthy(os.environ.get("LINKS_FAIL_IF_EMPTY", "false"))

    if not exit_raw.strip().isdigit():
        print(f"::error::lychee exit code is missing or not a number: {exit_raw!r}")
        return 2
    lychee_exit = int(exit_raw)
    if lychee_exit not in (0, 2):
        print(f"::error::lychee exited {lychee_exit}, a tool or configuration "
              "error rather than a link failure; see the lychee step's log.")
        return 1 if fail else 0
    try:
        with open(report_path, encoding="utf-8") as fh:
            report = json.load(fh)
    except (OSError, ValueError) as exc:
        print(f"::error::cannot read lychee's JSON report {report_path!r}: {exc}. "
              "Remove any --format, --output, or --preprocess from lychee-args.")
        return 2
    try:
        if not isinstance(report, dict):
            raise UnusableReport("it is not a JSON object")
        total = _int(report, "total")
        listed = failures(report)
        if (lychee_exit == 2) != bool(listed):
            raise UnusableReport(
                f"lychee exited {lychee_exit} but the report lists {len(listed)} failure(s)"
            )
    except UnusableReport as exc:
        print(f"::error::lychee's JSON report is unusable: {exc}; "
              "refusing to call the run clean.")
        return 2

    links = [row for row in listed if not quarto_anchor(row[2])]
    if len(links) < len(listed):
        print(f"Not judged: {len(listed) - len(links)} link(s) to an anchor in a Quarto "
              "file. Set check-fragments in check-quarto-links to check them.")
    scope = _scope(base_ref)
    # With no diff base, no pull request is held up, so the run reports the certificate.
    blocking, demoted = classify(links, scope, scope if base_ref else _scope("all"))
    untrusted_urls = {
        e.get("url") for _, e in demoted if _UNTRUSTED_CERTIFICATE in _describe(e)
    }
    bad_certificate_urls = {
        e.get("url") for _, e in blocking + demoted if bad_certificate(e)
    }
    root = _repo_root()
    for path, entry in demoted:
        if _UNTRUSTED_CERTIFICATE in _describe(entry) or cached_repeat(
            "error_map", entry, untrusted_urls
        ):
            why = (" (the host's certificate is not trusted, so the link is unverified, "
                   "not known dead; not failing the check)")
        elif entry.get("url") in bad_certificate_urls:
            why = (" (the host sent a wrong or expired certificate, on a link this change "
                   "does not add; not failing the check)")
        elif _status_code(entry) == 404:  # only site_is_down() demotes a 404
            why = (" (host is down, its home page is a 404 too, on a link this change "
                   "does not add; not failing the check)")
        elif _status_code(entry) is not None:
            why = " (server error on a link this change does not add; not failing the check)"
        else:
            why = (" (host did not answer, on a link this change does not add; "
                   "not failing the check)")
        print(_annotate("warning", path, entry, why, root))
    # A cached repeat has none of the first report's wording, only its address.
    missing_urls = {e.get("url") for _, e in blocking if missing_host(e)}
    for path, entry in blocking:
        missing = entry.get("url") in missing_urls
        why = " (its host name, or the one it redirects to, does not exist)" if missing else ""
        print(_annotate("error", path, entry, why, root))

    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as fh:
            fh.write(_summary(blocking, demoted, root))
    output_path = os.environ.get("GITHUB_OUTPUT")
    if output_path:
        with open(output_path, "a", encoding="utf-8") as fh:
            fh.write(f"blocking={len(blocking)}\ndemoted={len(demoted)}\n")

    print(f"lychee checked {total} link(s): {len(blocking)} blocking failure(s), "
          f"{len(demoted)} demoted warning(s).")

    if fail_if_empty and total == 0:
        print("::error::No links were found. This usually indicates a configuration error.")
        return 1
    if blocking and fail:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
