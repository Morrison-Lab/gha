"""Read the list of wider permissions whose callers all grant them (gha#3381).

`audit_callee_permissions.py` stops the tag slide when a reusable workflow asks
for more than the tagged one did. That is right until every caller grants the
permission. The list records that someone checked, one change at a time, so the
audit can pass that change and still fail on every other one.
"""

from __future__ import annotations

import datetime
import re
from typing import Iterable, NamedTuple

from workflow_discovery import Unparsable

# A caller added or edited long after the check was never read.
MAX_AGE_DAYS = 30

FIELDS = frozenset(
    ["workflow", "job", "permission", "from", "to", "pull_request", "checked", "callers"]
)
TEXT_FIELDS = ("workflow", "job", "permission", "from", "to")
LEVELS = ("none", "read", "write")
CALLER = re.compile(r"[\w.-]+/[\w.-]+")


class Widening(NamedTuple):
    """One change to one permission of one job (`(workflow)` for the workflow level)."""

    workflow: str
    job: str
    permission: str
    old: str
    new: str


class VerifiedWidenings:
    """The listed changes, and the ones that the audit met."""

    def __init__(self, changes: Iterable[Widening] = ()) -> None:
        self.changes = frozenset(changes)
        self.used: set[Widening] = set()

    def covers(self, change: Widening) -> bool:
        """Return whether the list holds exactly this change, and record it if so."""
        if change not in self.changes:
            return False
        self.used.add(change)
        return True


def read_entry(entry: object, where: str) -> tuple[Widening, datetime.date]:
    """Return the entry's change and the day its callers were checked."""
    if not isinstance(entry, dict) or set(entry) != FIELDS:
        raise Unparsable(f"{where}: needs exactly the fields {', '.join(sorted(FIELDS))}")
    for field in TEXT_FIELDS:
        if not isinstance(entry[field], str) or not entry[field]:
            raise Unparsable(f"{where}: '{field}' is not text")
    if entry["from"] not in LEVELS or entry["to"] not in LEVELS:
        raise Unparsable(f"{where}: 'from' and 'to' must each be one of {', '.join(LEVELS)}")
    if LEVELS.index(entry["to"]) <= LEVELS.index(entry["from"]):
        raise Unparsable(f"{where}: 'to' is not wider than 'from'")
    if type(entry["pull_request"]) is not int:
        raise Unparsable(f"{where}: 'pull_request' is not a number")
    if type(entry["checked"]) is not datetime.date:
        raise Unparsable(f"{where}: 'checked' is not a date such as 2026-12-31")
    callers = entry["callers"]
    if not isinstance(callers, list) or not callers:
        raise Unparsable(f"{where}: 'callers' names no repository")
    for caller in callers:
        if not isinstance(caller, str) or not CALLER.fullmatch(caller):
            raise Unparsable(f"{where}: caller {caller!r} is not owner/repository")
    change = Widening(
        entry["workflow"], entry["job"], entry["permission"], entry["from"], entry["to"]
    )
    return change, entry["checked"]


def read_verified(
    content: str, path: str, today: datetime.date
) -> tuple[VerifiedWidenings, list[str]]:
    """Return the changes whose check still counts, and a notice per other entry."""
    # Imported here, since both need PyYAML and check-caller-permissions loads
    # this module without reading a list.
    import yaml

    from audit_example_stubs import StrictSafeLoader  # refuses a repeated key

    try:
        entries = yaml.load(content, Loader=StrictSafeLoader)
    except (yaml.YAMLError, ValueError) as exc:
        raise Unparsable(f"{path}: YAML parse error: {exc}") from exc
    if entries is None:
        entries = []
    if not isinstance(entries, list):
        raise Unparsable(f"{path}: top level is {type(entries).__name__}, not a list")

    verified: set[Widening] = set()
    notes: list[str] = []
    for number, entry in enumerate(entries, start=1):
        change, checked = read_entry(entry, f"{path}: entry {number}")
        # Two days ahead allows for time zones; later is a typing mistake.
        if checked > today + datetime.timedelta(days=2):
            raise Unparsable(f"{path}: entry {number}: 'checked' is in the future")
        if (today - checked).days > MAX_AGE_DAYS:
            notes.append(
                f"{path}: entry {number} ({change.workflow}, {change.permission}) is ignored: "
                f"its callers were checked on {checked}, over {MAX_AGE_DAYS} days ago. "
                "Check them again, or delete the entry if the tag carries the change."
            )
            continue
        verified.add(change)
    return VerifiedWidenings(verified), notes
