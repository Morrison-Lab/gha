#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag notation on a line a PR adds when nothing in the repository introduces it.

Every other definition check reads words: check-term-links blanks math before
it scans, and check-informal-definitions looks for a concept defined in prose.
So a symbol used with no definition anywhere, such as ``\Pr(X \in dx)`` in
Morrison-Lab/pds's definition of expectation, passed every check and every
review (Ezra, 2026-12-11, in the lds project: "how did the checks and reviews
miss this?").

This check knows a list of notation forms, one regular expression per form, in
``forms.csv`` beside it (and in a caller's ``forms-file``). A use of a form in
math on an added line is reported unless some file the globs match introduces
the form. A line introduces a form when one of these holds:

* the form sits left of a defining relation (``\eqdef``, ``\coloneqq``,
  ``\defeq``, ``\triangleq``, ``:=``) in the same math span, so
  ``\E{X} \eqdef \int x \Pr(X \in dx)`` defines ``\E{X}``, not ``dx``;
* the line is inside a ``.notation`` div, or in a file whose name matches
  ``notation-files`` (by default a page with "notation" in its name, or a
  ``_notation*`` or ``_sec-notation*`` subfile, but no other subfile);
* the line's prose says it is giving notation (``denote``, ``stands for``,
  ``shorthand``, ``notation``). "We write" does not count: psw names
  notation with "denote" (psw#671);
* the line is in a ``$$`` display whose announcing line, the last prose line
  before it, ends with a colon and says it is giving notation, as in
  "the probability of a small interval is denoted by:".

What is not flagged: code fences and spans, HTML comments, YAML front matter,
a line that defines a macro, and a line carrying, or following,
``<!-- check-undefined-notation: allow: <reason> -->``.

A PR can also break notation it never touches, by deleting the line that
introduced it (Morrison-Lab/mcs#448 deleted ``\Nat \eqdef \{0, 1, ...\}`` and
left an untouched note using ``\Nat``; gha#2569). So in diff mode the check
reads what the base introduced in the files the diff touches: the forms, and
the semantic macros a definition opens with (``\Nat``) or that open a math
span in a notation div or page, but not an update step that also uses the
macro on its right side. At the head a looser rule is applied over the whole
tree (a "denotes" sentence, or any macro in a notation div), so a rewording
can only hide a removal, never report one. Any of those that nothing introduces after the diff is reported at every
use, added or not. TeX's own commands (Greek letters, accents, fonts) are never
tracked this way.

The list of forms is a ratchet: when a review finds another piece of notation
used without a definition, add its form to ``forms.csv`` so the next use is
caught by the check rather than by a person.

Design notes, in the model of ``check-bare-mid``: diff-scoped by default (added
lines only, moved lines exempt), skip rather than fall back to a whole-tree
scan, the search space reported, and blocking by default (``CUN_FAIL``). The
introductions are read from the whole tree, since a definition far from the
changed line still defines it.

Configuration (environment variables, set by the composite action):
  CUN_BASE_REF       Git ref/SHA to diff against. Empty and not whole-tree =>
                     skip the check.
  CUN_GLOBS          Space-separated git pathspecs.
  CUN_PATHS_IGNORE   Comma/newline-separated glob patterns to skip.
  CUN_FAIL           "false" => warn only.
  CUN_WHOLE_TREE     "true" => scan every tracked matching file in full.
  CUN_FORMS_FILE     Extra forms, a CSV with the columns id, pattern, name.
  CUN_NOTATION_FILES Space-separated base-name globs of notation pages.
  CUN_INTRO_DIRS     Space-separated directories of prerequisite sites (such as
                     checkouts of mcs and mds). What their pages introduce counts
                     as introduced here; they are read, never scanned for uses.
  CUN_MACROS         "true" => every semantic macro used in math is a form too,
                     not only the forms in the forms files (gha#2419).
  CUN_MACROS_IGNORE_FILE  More macros that name no notation, one per line.
"""

import csv
import fnmatch
import os
import re
import sys
from typing import Dict, Iterator, List, NamedTuple, Optional, Set, Tuple

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, "check-common"))
import diffscope  # noqa: E402
import mdmask  # noqa: E402

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

DEFAULT_GLOBS = "*.qmd *.Rmd *.md"
# A page, or a page's own notation section. A remark, note, or example about some notation,
# such as _congruence-notation_rem.qmd, uses macros that it does not introduce (gha#3014).
DEFAULT_NOTATION_FILES = "notation* [!_]*notation* _notation* _sec-notation*"
_DEFAULT_FAIL = True
BUNDLED_FORMS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "forms.csv")
# Shared macros that spell layout or a plain symbol, not notation a reader must
# be told about, so macros mode never asks for their introduction.
BUNDLED_LAYOUT_MACROS = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                     "layout-macros.txt")
# Shared macros that print a familiar shape, such as a sum. Macros mode skips them
# too, but a site may define one, so its removal is still reported.
BUNDLED_SHAPE_MACROS = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                    "shape-macros.txt")


def load_macro_list(paths: List[str]) -> Set[str]:
    r"""Macro names, one per line with its backslash (``\cd``); ``#`` starts a comment."""
    found: Set[str] = set()
    for path in paths:
        with open(path, encoding="utf-8") as handle:
            for raw in handle:
                name = raw.split("#", 1)[0].strip()
                if name:
                    found.add(name if name.startswith("\\") else "\\" + name)
    return found

ALLOW_RE = re.compile(r"<!--\s*check-undefined-notation:\s*allow:\s*\S.*?-->")

# A line that defines a macro is the macro library's business, not a use.
MACRO_DEFINITION_RE = re.compile(
    r"\\(?:def|newcommand|renewcommand|providecommand|DeclareMathOperator)\*?(?![A-Za-z])")

# A defining relation: what sits left of it in the same span is being defined.
DEFINES_RE = re.compile(r"\\(?:eqdef|coloneqq|defeq|triangleq)(?![A-Za-z])|:=")

# Any relation that can hold a definition's display together (\eqdef, =, \equiv).
RELATION_RE = re.compile(DEFINES_RE.pattern + r"|\\equiv(?![A-Za-z])|=")

# Prose that announces notation.
NOTATION_PROSE_RE = re.compile(
    r"\b(?:denot(?:e|es|ed|ing)|"
    r"stands? for|shorthand for|notation for)\b"
    # "(shorthand: $X_i\ \iid$)", as pds's i.i.d. definition writes it (gha#2419).
    r"|\bshorthand:", re.I)

# What may come before the macro that opens a defining relation's left side:
# a style switch, a sizing delimiter, an environment opener, a wrapper macro
# such as \paren, or an opening bracket.
LEADING_WRAPPER_RE = re.compile(
    r"\s*(?:\\(?:displaystyle|textstyle|scriptstyle|left|bigl|Bigl|biggl|Biggl"
    r"|big|Big|bigg|Bigg|paren|cb|sb"
    r"|hat|widehat|bar|overline|tilde|widetilde|vec|dot|ddot|check|breve)(?![A-Za-z])"
    r"|\\begin\{[^}]*\}(?:\{[^}]*\})?|[{(\[])")
# The macro that opens a defining relation's left side: \Nat, \E{X}, \Var(X).
LEADING_MACRO_RE = re.compile(r"\s*(\\[A-Za-z]+)")
MACRO_RE = re.compile(r"\\[A-Za-z]+")

# TeX and amsmath commands a reader needs no introduction for. A macro that a
# PR stops introducing is tracked only when it is not one of these.
TEX_COMMANDS = frozenset("""
alpha beta gamma delta epsilon varepsilon zeta eta theta vartheta iota kappa
lambda mu nu xi pi varpi rho varrho sigma varsigma tau upsilon phi varphi chi
psi omega Gamma Delta Theta Lambda Xi Pi Sigma Upsilon Phi Psi Omega
hat widehat bar overline tilde widetilde dot ddot vec check breve acute grave
underline overbrace underbrace mathbf mathrm mathit mathsf mathtt mathcal
mathbb mathfrak mathscr boldsymbol bm text textrm textbf textit operatorname
left right big Big bigg Bigg bigl bigr Bigl Bigr middle
frac dfrac tfrac sqrt sum prod int iint oint lim limsup liminf sup inf max min
log ln exp sin cos tan sec csc cot arcsin arccos arctan sinh cosh tanh det dim
ker deg gcd arg Pr
cdot times div pm mp ast star circ bullet le leq ge geq ne neq approx equiv sim
simeq cong propto in notin ni subset subseteq supset supseteq cup cap setminus
emptyset varnothing infty partial nabla forall exists neg land lor to mapsto
rightarrow leftarrow Rightarrow Leftarrow iff implies ldots cdots vdots ddots
dots quad qquad mid vert Vert lvert rvert lVert rVert langle rangle lfloor
rfloor lceil rceil prime
ell hbar aleph Re Im wp imath jmath
displaystyle textstyle scriptstyle begin end tag label nonumber notag
mathop limits nolimits binom tbinom dbinom overset underset stackrel
hspace vspace phantom hphantom vphantom color textcolor cancel boxed
eqdef coloneqq defeq triangleq
Longleftrightarrow Longrightarrow Longleftarrow longleftrightarrow
uparrow downarrow updownarrow Uparrow Downarrow longrightarrow longleftarrow
xrightarrow xleftarrow bigcup bigcap bigoplus bigotimes tprod tsum dprod dsum
substack not neq ncong nsubseteq aligned gathered cases matrix pmatrix bmatrix
vmatrix smallmatrix array
""".split())


def family_introduced(macro: str, introduced: Set[str]) -> bool:
    r"""Whether ``macro``, or the symbol or applied form paired with it, is introduced.

    The lab's macros pair a symbol with the form that applies it to arguments
    (``\cdf`` and ``\cdff``, ``\Var`` and ``\Varf``), so introducing either
    introduces both (gha#2419). A symbol of fewer than three letters is left
    out, so ``\cd`` (a dot) does not introduce ``\cdf``.
    """
    if macro in introduced:
        return True
    if len(macro) > 3 and macro + "f" in introduced:
        return True
    return len(macro) > 4 and macro.endswith("f") and macro[:-1] in introduced

DIV_FENCE_RE = re.compile(r"^\s*(:{3,})\s*(.*?)\s*$")
DEFINITION_DIV_RE = re.compile(r"[{ ]#def-")
NOTATION_CLASS_RE = re.compile(r"(?:^|[\s{])\.?notation(?:[\s}]|$)")


class Form(NamedTuple):
    id: str
    pattern: "re.Pattern[str]"
    name: str


class Use(NamedTuple):
    line: int
    form: str
    introduces: bool


def load_forms(paths: List[str]) -> List[Form]:
    """The forms in each CSV file, in order; a later id replaces an earlier one."""
    forms: Dict[str, Form] = {}
    for path in paths:
        with open(path, encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                ident = (row.get("id") or "").strip()
                pattern = (row.get("pattern") or "").strip()
                if not ident or not pattern:
                    continue
                forms[ident] = Form(ident, re.compile(pattern),
                                    (row.get("name") or ident).strip())
    return list(forms.values())


def _is_notation_div(header: str) -> bool:
    return bool(NOTATION_CLASS_RE.search(header))


def _announces_display(prose: str) -> bool:
    """Whether a prose line announces notation for the display after it ("is denoted by:")."""
    return prose.rstrip().endswith(":") and bool(NOTATION_PROSE_RE.search(prose))


class MathLine(NamedTuple):
    number: int
    masked: str
    spans: List[Tuple[int, int]]
    context: bool   # the whole line introduces what it uses (notation div, "denotes", ...)
    allowed: bool
    notation_block: bool   # inside a .notation div or on a notation page
    notation_prose: bool   # a "denotes" sentence, or a display it announces
    in_display: bool       # part of a $$ display that spans several lines
    display_ends: bool     # ... and that display closes on this line
    definition: int        # the line that opened the #def- div this line is in, or 0
    display: bool          # part of a $$ display, on one line or several


def _math_lines(lines: List[str], notation_file: bool) -> Iterator[MathLine]:
    """Each line that holds math, outside fences, comments, front matter and macro definitions."""
    fence: Optional[Tuple[str, int]] = None
    in_comment = False
    in_display = False
    announcing = False
    divs: List[bool] = []
    definitions: List[int] = []   # for each open div, its line when it is a #def- div, else 0
    in_front = bool(lines) and lines[0].strip() == "---"
    for number, raw in enumerate(lines, 1):
        if in_front:
            if number > 1 and raw.strip() in ("---", "..."):
                in_front = False
            continue
        m = mdmask.FENCE_RE.match(raw)
        if fence is None and m and not in_comment:
            fence = (m.group(1)[0], len(m.group(1)))
            continue
        if fence is not None:
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= fence[1] \
                    and not m.group(2):
                fence = None
            continue
        div = DIV_FENCE_RE.match(raw)
        if div and not in_comment and not in_display:
            if div.group(2):
                divs.append(_is_notation_div(div.group(2)))
                definitions.append(number if DEFINITION_DIV_RE.search(div.group(2)) else 0)
            elif divs:
                divs.pop()
                definitions.pop()
            continue
        started_in_display = in_display
        masked, in_comment = mdmask.mask_markdown_line(raw, in_comment)
        spans, in_display = mdmask.math_spans(masked, in_display)
        display_line = started_in_display or masked.lstrip().startswith("$$")
        prose = masked
        for start, end in spans:
            prose = prose[:start] + " " * (end - start) + prose[end:]
        announced = display_line and announcing
        if display_line:
            if not in_display:
                announcing = False
        elif masked.strip():
            announcing = _announces_display(prose)
        if not spans:
            continue
        if MACRO_DEFINITION_RE.search(masked):
            continue
        allowed = bool(ALLOW_RE.search(raw)
                       or (number > 1 and ALLOW_RE.search(lines[number - 2])))
        block = notation_file or any(divs)
        prose_says = announced or bool(NOTATION_PROSE_RE.search(prose))
        multi = started_in_display or in_display
        yield MathLine(number, masked, spans, block or prose_says, allowed, block,
                       prose_says, multi, multi and not in_display,
                       max(definitions, default=0), display_line)


def scan_file(lines: List[str], forms: List[Form],
              notation_file: bool = False) -> Tuple[List[Use], int]:
    """``([Use, ...], lines examined)``: every use of a form, and whether it introduces it."""
    uses: List[Use] = []
    for line in _math_lines(lines, notation_file):
        for start, end in line.spans:
            math = line.masked[start:end]
            relation = DEFINES_RE.search(math)
            for form in forms:
                for hit in form.pattern.finditer(math):
                    introduces = line.context or bool(relation and hit.start() < relation.start())
                    if line.allowed and not introduces:
                        continue
                    uses.append(Use(line.number, form.id, introduces))
    return uses, len(lines)


def introduced_macros(lines: List[str], notation_file: bool = False,
                      lenient: bool = False) -> Set[str]:
    r"""The semantic macros a file introduces, such as ``\Nat`` in ``\Nat \eqdef \{0, 1, ...\}``.

    Strictly (the base of a diff), a macro counts when it opens the left side
    of a defining relation, or opens a math span in a notation div or page.
    Only that leading macro counts: the others on the line are uses. An update
    step whose right side uses the same macro (``\vx \eqdef \vx - g``) is an
    assignment, not a definition. A display spanning several lines is read as
    one piece of math, split at its ``\\`` row breaks.

    ``lenient`` (the head of a diff, and the macros mode) also counts every
    macro in a notation div or page, and the macro that opens a span in a
    "denotes" sentence. When a plain letter opens that span, the first
    semantic macro in it counts instead, so ``(shorthand: $X_i\ \iid$)``
    introduces ``\iid`` (gha#2419), while ``$\vx \in \Nat^n$ denotes`` still
    introduces only ``\vx``. The head may only introduce more than the base,
    so a rewording can only hide a removal, never report one. TeX's own
    commands never count.
    """
    found: Set[str] = set()
    pending: List[str] = []
    for line in _math_lines(lines, notation_file):
        pieces = [line.masked[start:end] for start, end in line.spans]
        if line.in_display:
            pending.extend(pieces)
            if not line.display_ends:
                continue
            pieces, pending = re.split(r"\\\\", " ".join(pending)), []
        for math in pieces:
            macro = _leading_macro(math, line.notation_block
                                   or (lenient and line.notation_prose))
            if macro:
                found.add(macro)
            elif lenient and line.notation_prose and re.match(r"\s*[A-Za-z]", math):
                # A plain letter opens the span, as in $X_i\ \iid$ or
                # $Y \sim \Pois(\mean)$: the first semantic macro is the notation.
                macro = next((m for m in MACRO_RE.findall(math)
                              if m[1:] not in TEX_COMMANDS), None)
                if macro:
                    found.add(macro)
            if lenient and line.notation_block:
                found.update(MACRO_RE.findall(math))
    return {macro for macro in found if macro[1:] not in TEX_COMMANDS}


def defined_macros(lines: List[str]) -> Set[str]:
    r"""The semantic macros a file's ``#def-`` divs explain, for the macros mode (gha#2419).

    A definition often shows its notation without ``\eqdef`` or "denotes", as in
    "the **transpose** of $\mA$ is the matrix $\tp{\mA}$". So every macro in
    a definition's inline math counts, and every macro left of the relation in
    its first display. A macro right of that relation is used, not explained.
    This rule is loose on purpose, and only the macros mode reads it: when a
    diff removes an introduction, one of these does not stand in for it.
    """
    found: Set[str] = set()
    shown: Set[int] = set()   # definitions whose first display has been read
    display: List[str] = []
    for line in _math_lines(lines, False):
        if not line.definition:
            continue
        pieces = [line.masked[start:end] for start, end in line.spans]
        if not line.display:
            found.update(macro for math in pieces for macro in MACRO_RE.findall(math))
            continue
        display.extend(pieces)
        if line.in_display and not line.display_ends:
            continue
        math, display = " ".join(display), []
        relation = RELATION_RE.search(math)
        if relation and line.definition not in shown:
            found.update(MACRO_RE.findall(math[:relation.start()]))
        shown.add(line.definition)
    return {macro for macro in found if macro[1:] not in TEX_COMMANDS}


def _leading_macro(math: str, names_symbol: bool) -> Optional[str]:
    """The macro a math span introduces, if any, skipping wrappers before it."""
    relation = DEFINES_RE.search(math)
    if relation:
        head = math[:relation.start()]
    elif names_symbol:
        head = math
    else:
        return None
    macro = _first_macro(head)
    if macro and relation and re.search(re.escape(macro) + r"(?![A-Za-z])",
                                        math[relation.end():]):
        return None  # an update step: the right side uses the old value
    return macro


def _first_macro(head: str) -> Optional[str]:
    pos = 0
    while True:
        wrapper = LEADING_WRAPPER_RE.match(head, pos)
        if not wrapper or wrapper.end() == pos:
            break
        pos = wrapper.end()
    macro = LEADING_MACRO_RE.match(head, pos)
    return macro.group(1) if macro else None


def macro_form(macro: str) -> Form:
    """A form that matches one macro and no longer name that starts with it."""
    return Form(f"macro {macro}", re.compile(re.escape(macro) + r"(?![A-Za-z])"),
                f"the macro {macro}")


def format_message(form: Form) -> str:
    return (f"Notation used but never introduced: {form.name} (form '{form.id}'). "
            "Define it before its first use: in a #def- div whose defining relation "
            "(\\eqdef) has it on the left, in a .notation div, or in a sentence that "
            "says it is notation ('let ... denote ...'). A symbol on the right of a "
            "definition is used, not defined. If a sibling site defines it, link that "
            "definition and add <!-- check-undefined-notation: allow: <where> -->.")


def format_removed_message(form: Form) -> str:
    return (f"This line uses {form.name}, and this PR removed its last introduction "
            "(a definition with it left of \\eqdef, a .notation div or page, or a "
            "'denotes' sentence). Restore the introduction, introduce it where it is "
            "still used, or rewrite this use. If a sibling site defines it, link that "
            "definition and add <!-- check-undefined-notation: allow: <where> -->.")


class Finding(NamedTuple):
    path: str
    use: Use
    removed: bool   # the diff removed the form's last introduction


class Report(NamedTuple):
    findings: List[Finding]
    files: int
    lines: int
    skipped: bool
    removed: List[str] = []


def _notation_file(rel: str, patterns: List[str]) -> bool:
    base = os.path.basename(rel)
    return any(fnmatch.fnmatch(base, pat) for pat in patterns)


def _glob_match(rel: str, globs: List[str]) -> bool:
    """Whether ``rel`` matches a pathspec glob, as git matches one at any depth."""
    base = os.path.basename(rel)
    return any(fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch(base, pat) for pat in globs)


def _site_files(root: str, globs: List[str]) -> Iterator[Tuple[str, List[str]]]:
    """``(relative path, lines)`` for each file under a sibling site that the globs match.

    Symlinks to directories are not followed: the notes sites link themselves
    (``pds -> .``), which would loop.
    """
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames
                             if not d.startswith(".") and d not in ("_site", "_freeze"))
        for name in sorted(filenames):
            path = os.path.join(dirpath, name)
            rel = os.path.relpath(path, root)
            if os.path.islink(path) or not _glob_match(rel, globs):
                continue
            try:
                with open(path, encoding="utf-8", errors="replace") as handle:
                    yield rel, handle.read().split("\n")
            except OSError:
                continue


class SiteIntroductions(NamedTuple):
    forms: Set[str]
    macros: Set[str]
    defined: Set[str]   # what its #def- divs explain, for the macros mode only


def site_introductions(dirs: List[str], globs: List[str], forms: List[Form],
                       notation_files: List[str]) -> SiteIntroductions:
    r"""What the prerequisite sites in ``dirs`` introduce: form ids and macros.

    Read with the head's lenient rule, since nothing there is diffed.
    """
    form_ids: Set[str] = set()
    macros: Set[str] = set()
    defined: Set[str] = set()
    for root in dirs:
        for rel, lines in _site_files(root, globs):
            notation_file = _notation_file(rel, notation_files)
            form_ids.update(use.form for use in scan_file(lines, forms, notation_file)[0]
                            if use.introduces)
            macros.update(introduced_macros(lines, notation_file, lenient=True))
            defined.update(defined_macros(lines))
    return SiteIntroductions(form_ids, macros, defined)


def used_macros(lines: List[str], notation_file: bool = False) -> Set[str]:
    """Every semantic macro a file uses in math, TeX's own commands left out."""
    found: Set[str] = set()
    for line in _math_lines(lines, notation_file):
        for start, end in line.spans:
            found.update(MACRO_RE.findall(line.masked[start:end]))
    return {macro for macro in found if macro[1:] not in TEX_COMMANDS}


def run_check(base_ref: str, globs: List[str], ignores: List["re.Pattern[str]"],
              whole_tree: bool, forms: List[Form],
              notation_files: List[str],
              intro_dirs: Optional[List[str]] = None,
              all_macros: bool = False,
              macros_ignore: Optional[Set[str]] = None,
              macros_shapes: Optional[Set[str]] = None) -> Report:
    """Scan the added lines since ``base_ref``, or every line when whole-tree.

    ``intro_dirs`` are prerequisite sites whose introductions count here.
    ``all_macros`` makes every semantic macro used in math a form (gha#2419),
    except the layout macros in ``macros_ignore``, which name no notation, and
    the familiar shapes in ``macros_shapes``, whose removed definitions still count.
    """
    tree = diffscope.git_paths(["ls-files", "--", *globs])
    if tree is None:
        return Report([], 0, 0, True)
    wanted: Dict[str, Optional[Set[int]]] = {}
    if whole_tree:
        for rel in tree:
            if not diffscope.ignored(rel, ignores):
                wanted[rel] = None
    else:
        if not base_ref:
            return Report([], 0, 0, True)
        base = diffscope.run_git(["merge-base", base_ref, "HEAD"])
        if base is None or not base.strip():
            return Report([], 0, 0, True)
        diff = diffscope.run_git(["diff", "-U0", "--no-color", "--no-ext-diff",
                                  base.strip(), "--", *globs])
        if diff is None:
            return Report([], 0, 0, True)
        added, deleted = diffscope.parse_diff(diff)
        for rel, numbered in added.items():
            if diffscope.ignored(rel, ignores):
                continue
            wanted[rel] = {n for n, text in numbered.items()
                           if not (text.strip() and text in deleted)}

    # What the base introduced in the files this diff touches. Every other
    # file is the same at both ends, so these are the only introductions the
    # diff can have removed (gha#2569).
    base_forms: Set[str] = set()
    removed_macros: Set[str] = set()
    files_in_scope = sorted(set(tree) | set(wanted))
    site = site_introductions(intro_dirs or [], globs, forms, notation_files)
    if all_macros:
        # Every macro a scanned file uses that no file here and no
        # prerequisite site introduces becomes a form of its own.
        used: Set[str] = set()
        local: Set[str] = set()
        for rel in files_in_scope:
            content = diffscope.read_lines(rel)
            if content is None:
                continue
            notation_file = _notation_file(rel, notation_files)
            local |= introduced_macros(content, notation_file, lenient=True)
            local |= defined_macros(content)
            if rel in wanted:
                used |= used_macros(content, notation_file)
        introduced_here = local | site.macros | site.defined
        known = {form.id for form in forms}
        skipped = set(macros_ignore or ()) | set(macros_shapes or ())
        forms = forms + [macro_form(m) for m in sorted(used - skipped)
                         if not family_introduced(m, introduced_here)
                         and macro_form(m).id not in known]
    if not whole_tree:
        base_forms, base_macros = _base_introductions(base.strip(), globs, forms,
                                                      notation_files)
        # Judged by the same leading-macro rule as at the base, over the whole
        # tree, since a macro may now be introduced in a file the diff moved it to.
        # A prerequisite site that introduces the macro still introduces it.
        # A layout macro names no notation, so its removal takes nothing away.
        removed_macros = set(base_macros) - site.macros - set(macros_ignore or ())
        for rel in files_in_scope:
            if not removed_macros:
                break
            content = diffscope.read_lines(rel)
            if content is not None:
                removed_macros -= introduced_macros(
                    content, _notation_file(rel, notation_files), lenient=True)
        known = {form.id for form in forms}
        forms = forms + [macro_form(m) for m in sorted(removed_macros)
                         if macro_form(m).id not in known]

    introduced: Set[str] = set(site.forms) | {macro_form(m).id for m in site.macros}
    by_file: Dict[str, List[Use]] = {}
    for rel in files_in_scope:
        content = diffscope.read_lines(rel)
        if content is None:
            continue
        uses = scan_file(content, forms, _notation_file(rel, notation_files))[0]
        introduced.update(use.form for use in uses if use.introduces)
        by_file[rel] = uses

    removed = (base_forms - introduced) | {macro_form(m).id for m in removed_macros}
    findings: List[Finding] = []
    files = lines = 0
    for rel in sorted(by_file):
        keep = wanted.get(rel, set())
        if rel in wanted:
            files += 1
            lines += len(diffscope.read_lines(rel) or []) if keep is None else len(keep)
        elif diffscope.ignored(rel, ignores):
            continue
        seen: Set[Tuple[int, str]] = set()
        for use in by_file[rel]:
            if (use.line, use.form) in seen:
                continue  # one annotation per line and form
            seen.add((use.line, use.form))
            if use.form in removed:
                # Every use left behind, on any line: the diff took away what
                # an untouched line relied on.
                findings.append(Finding(rel, use, True))
            elif use.form not in introduced and (keep is None or use.line in keep):
                findings.append(Finding(rel, use, False))
    return Report(findings, files, lines, False, sorted(removed))


def _base_introductions(base: str, globs: List[str], forms: List[Form],
                        notation_files: List[str]) -> Tuple[Set[str], Set[str]]:
    r"""``(form ids, macros)`` introduced at ``base`` in the files the diff touches."""
    changed = diffscope.git_paths(["diff", "--name-only", "--no-renames", base, "--", *globs])
    form_ids: Set[str] = set()
    macros: Set[str] = set()
    for rel in changed or []:
        text = diffscope.run_git(["show", f"{base}:{rel}"])
        if text is None:
            continue  # the file is new
        lines = text.split("\n")
        notation_file = _notation_file(rel, notation_files)
        form_ids.update(use.form for use in scan_file(lines, forms, notation_file)[0]
                        if use.introduces)
        macros.update(introduced_macros(lines, notation_file))
    return form_ids, macros


def main() -> int:
    base_ref = os.environ.get("CUN_BASE_REF", "").strip()
    globs = os.environ.get("CUN_GLOBS", DEFAULT_GLOBS).split() or DEFAULT_GLOBS.split()
    ignores = diffscope.compile_ignores(
        diffscope.split_list(os.environ.get("CUN_PATHS_IGNORE", "")))
    fail = diffscope.env_flag("CUN_FAIL", _DEFAULT_FAIL)
    whole_tree = diffscope.env_flag("CUN_WHOLE_TREE", False)
    notation_files = (os.environ.get("CUN_NOTATION_FILES", "").split()
                      or DEFAULT_NOTATION_FILES.split())
    form_files = [BUNDLED_FORMS]
    extra = os.environ.get("CUN_FORMS_FILE", "").strip()
    if extra:
        if not os.path.isfile(extra):
            print(f"::error::forms-file '{extra}' does not exist.")
            return 2
        form_files.append(extra)
    forms = load_forms(form_files)
    by_id = {form.id: form for form in forms}

    intro_dirs = os.environ.get("CUN_INTRO_DIRS", "").split()
    missing = [d for d in intro_dirs if not os.path.isdir(d)]
    if missing:
        print(f"::error::intro-dirs names no directory: {' '.join(missing)}.")
        return 2
    all_macros = diffscope.env_flag("CUN_MACROS", False)
    ignore_files = [BUNDLED_LAYOUT_MACROS]
    extra_ignore = os.environ.get("CUN_MACROS_IGNORE_FILE", "").strip()
    if extra_ignore:
        if not os.path.isfile(extra_ignore):
            print(f"::error::macros-ignore-file '{extra_ignore}' does not exist.")
            return 2
        ignore_files.append(extra_ignore)
    macros_ignore = load_macro_list(ignore_files)

    report = run_check(base_ref, globs, ignores, whole_tree, forms, notation_files,
                       intro_dirs, all_macros, macros_ignore,
                       load_macro_list([BUNDLED_SHAPE_MACROS]))

    if report.skipped:
        reason = f"could not diff against '{base_ref}'" if base_ref else "no base-ref given"
        level = "::warning::" if base_ref else ""
        print(f"{level}Skipping the undefined-notation check for this run "
              f"({reason}; not falling back to a whole-tree scan, which would "
              f"reflag every undefined form the repository already has).")
        return 0

    scope = "whole tree" if whole_tree else f"lines added since {base_ref}"
    print(f"Examined {report.lines} line(s) across {report.files} file(s) "
          f"for {len(forms)} notation form(s) used with no introduction (scope: {scope}).")
    if report.removed:
        print("This diff removed the last introduction of: "
              + ", ".join(report.removed)
              + ". Every remaining use of these is reported, on any line.")
    if not report.findings:
        print("No undefined notation.")
        return 0

    severity = "error" if fail else "warning"
    for rel, use, removed in report.findings:
        form = by_id.get(use.form) or macro_form(use.form.split(" ", 1)[1])
        message = format_removed_message(form) if removed else format_message(form)
        print(f"::{severity} file={diffscope.escape_property(rel)},line={use.line}::{message}")
    print(f"\n{len(report.findings)} use(s) of undefined notation.")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
