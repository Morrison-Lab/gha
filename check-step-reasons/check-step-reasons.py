#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag a derivation step that gives no reason (gha#2923).

The lab's rule (Morrison-Lab/ai-config's
``shared/writing/math-derivation-steps.md``): each line of a displayed
derivation carries its reason beside it, because a line with nothing beside it
can hide a skipped step.

A derivation is a chain of three or more relation rows (``&=``, ``&\le`` and
the like) in an ``aligned``, ``align``, ``split`` or ``\ba ... \ea`` display.
A row with its own left side starts a new chain, so a list of separate
equations is not a derivation.  Three things are flagged:

- **A row with no reason**: nothing after a second ``&``, no ``\text{(...)}``
  or ``\quad \text{...}``, and no text over the relation (``\overset``,
  ``\stackrel``).  A row passes with no reason when it and the row before it
  hold numbers alone, since that step is arithmetic.  A display in a
  definition div is skipped.
- **A derivation "from the definition" whose first step names no definition**:
  the sentence before a chain of two or more rows says "from the definition",
  "by definition" or the like, and the first row's reason names no
  definition.
- **"By definition" with no definition named** (gha#2929), in a sentence or
  beside a row: the reader has to guess which definition it uses.  "By the
  definition of ..." names one, and so does a link or a reference to a
  definition or an equation in the same sentence.  A blockquote is skipped.

The check cannot tell whether a reason is true or enough.  ``check-derivations``
proves the steps of the displays that opt in, and a reviewer reads the rest.
``<!-- check-step-reasons: allow: reason -->`` on the line before the
display exempts it; the reason is required.

Diff-scoped: a row counts when the diff adds a line of it, and a derivation
"from the definition" also when the diff adds the sentence.  A moved line is
not new.  With no base ref the check skips.  Warn-only by default.

Configuration (environment variables, set by the composite action):
  CSR_BASE_REF     Git ref/SHA to diff against; empty and not whole-tree => skip.
  CSR_GLOBS        Space-separated git pathspecs.
  CSR_PATHS_IGNORE Comma/newline-separated glob patterns to skip.
  CSR_FAIL         "true" => exit 1 on a finding.
  CSR_WHOLE_TREE   "true" => check every tracked matching file in full.
"""

import importlib.util
import os
import re
import sys
from typing import Dict, Iterator, List, NamedTuple, Optional, Set, Tuple

_HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(_HERE, os.pardir, "check-common"))
import diffscope  # noqa: E402
import mdmask  # noqa: E402

# The reader of definition divs is check-definition-equations'.
_DE_PATH = os.path.join(_HERE, os.pardir, "check-definition-equations", "check-definition-equations.py")
_spec = importlib.util.spec_from_file_location("check_definition_equations_base", _DE_PATH)
assert _spec is not None and _spec.loader is not None
base = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(base)

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

DEFAULT_GLOBS = "*.qmd"
_DEFAULT_FAIL = False
MIN_STEPS = 3
MIN_DEFINITION_STEPS = 2

# The start or end of a display whose rows this check reads.
EDGE_RE = re.compile(r"\\(?:(?P<begin>begin)|end)\{(?:aligned|align\*?|split)\}"
                     r"|(?:(?P<macro>\\ba)|\\ea)(?![A-Za-z])")
RELATION = (
    r"(?:=|:=|<|>|\\(?:eqdef|triangleq|coloneqq?|neq?|[lg]n?eq?(?:slant|q)?|[lg]t|ll|gg|"
    r"approx(?:eq)?|propto|equiv|cong|sim(?:eq)?|(?:prec|succ)(?:eq)?|in|to|mapsto|"
    r"(?:sub|sup)set(?:eqq?)?|iff|implies|impliedby|(?:[Ll]ong)?(?:[Ll]eft)?[Rr]ightarrow|(?:over|under)set|stackrel)(?![A-Za-z]))")
# After the "&", spacing may come first; "=&" puts the relation before it.
RELATION_RE = re.compile(r"(?:\s|\{\}|\\q?quad(?![A-Za-z])|\\[,;:! ])*" + RELATION)
RELATION_BEFORE_RE = re.compile(RELATION + r"\s*$")
# A relation that itself says "by definition".
DEFINING_RE = re.compile(r"\\(?:eqdef|triangleq|coloneqq?)(?![A-Za-z])")
INTERTEXT_RE = re.compile(r"\\(?:short)?intertext\{[^{}]*\}")
# The marks that split a display: a row end, a cell end, and what nests.
TOKEN_RE = re.compile(
    r"\\\\(?:\[[^\]]*\])?|\\begin\{[^}]*\}|\\end\{[^}]*\}|\\[A-Za-z]+|\\.|[{}&]", re.DOTALL)
INLINE_REASON_RE = re.compile(
    r"\\(?:overset|stackrel)(?![A-Za-z])|\\text\{\s*\(|\\q?quad\s*\\text\{\s*[A-Za-z(]")
# What a number is written with: none of these names a quantity.
NUMBER_COMMAND_RE = re.compile(
    r"\\(?:text(?:rm|bf|it)?|mathrm|operatorname)\{[^{}]*\}"
    r"|\\(?:begin|end)\{[bpv]?matrix\}"
    r"|\\(?:[dt]?frac|cd|cdot|times|div|left|right|[bB]igg?[lr]?|log|ln|exp|sqrt|pm|paren|"
    r"sb|cb|q?quad|pi|max|min|c?dots|ldots|approx|abs|top|ef?|expf?|logf?)(?![A-Za-z])"
    r"|\\[^A-Za-z]")
FROM_DEFINITION_RE = re.compile(
    r"\bby definition\b"
    r"|\b(?:from|by|using|apply|applying|with) (?:the|its|their|this|that|these) \[?definitions?\b",
    re.IGNORECASE)
# "By the definition of H, y = Hz, so" has already used the definition.
USED_ALREADY_RE = re.compile(r"\bso[,:]?$")
# "By definition" that goes on to name none, and what names one elsewhere in the sentence.
BARE_DEFINITION_RE = re.compile(r"\bby\s+(?:the\s+)?definition\b(?!\s+(?:of|above|below)\b)",
                                re.IGNORECASE)
CITES_DEFINITION_RE = re.compile(r"\bdef-|@eq-|\bdefinitions?\]?(?:\([^()]*\))?\s+of\b", re.IGNORECASE)
SENTENCE_EDGE_RE = re.compile(
    r"\n[ \t]*\n|\$\$|\\\\|(?<=[.?!])(?<!\be\.g\.)(?<!\bi\.e\.)(?<!\bcf\.)(?<!\bvs\.)\s+(?=[A-Z@$\[*])")
# A div fence or a heading, which is not part of the sentence beside it.
NOT_PROSE_RE = re.compile(r"^(?:[ \t]*:::|#{1,6}[ \t]).*$", re.MULTILINE)
FRONT_MATTER_RE = re.compile(r"\A---[ \t]*\n.*?^(?:---|\.\.\.)[ \t]*$", re.MULTILINE | re.DOTALL)
CHAIN_DISPLAY_RE = re.compile(
    r"\s*(?:\$\$(?:(?!\$\$)[\s\S])*?|\\\[(?:(?!\\\])[\s\S])*?)?(?:\\ba\b|\\begin\{(?:align|split))")
INLINE_CODE_RE = re.compile(r"`\{?r\}? [^`]*`")
CODE_SPAN_RE = re.compile(r"(`+)(?!`)(?:(?!\1).)+?\1(?!`)")
# A LaTeX comment, or a code span to step over, since a "%" there is R's.
LATEX_COMMENT_RE = re.compile(r"(?P<code>`[^`\n]*`)|(?<!\\)(?P<slashes>(?:\\\\)*)%.*")
DEFINITION_NAMED_RE = re.compile(r"definition|\bdefin(?:es|ed|ing)\b|\bdef\b|@def-",
                                 re.IGNORECASE)
ALLOW_RE = re.compile(r"<!--\s*check-step-reasons:\s*allow:\s*(?!-->)\S.*?-->")


class Display(NamedTuple):
    open: int    # offset of the display's opening command
    start: int   # offset of its body
    body: str


class Step(NamedTuple):
    start: int       # offset of the row in the page's text
    end: int
    left: str        # the left side, empty when the row carries on a chain
    value: str       # the right side of the relation
    reason: bool
    names_definition: bool


class Finding(NamedTuple):
    line: int
    spans: Tuple[Tuple[int, int], ...]   # first and last line of each faulty row
    message: str


def blank_code(match: "re.Match[str]") -> str:
    """Spaces for a code span; inline R stays, since a display can hold a computed number."""
    span = match.group(0)
    return span if INLINE_CODE_RE.fullmatch(span) else " " * len(span)


def masked_text(lines: List[str]) -> str:
    """The page with fenced code, code spans and comments blanked, line for line."""
    out: List[str] = []
    fence: Optional[Tuple[str, int]] = None
    in_comment = False
    for raw in lines:
        mark = None if in_comment else mdmask.FENCE_RE.match(raw)
        if fence is not None:
            if mark and mark.group(1)[0] == fence[0] and len(mark.group(1)) >= fence[1] \
                    and not mark.group(2):
                fence = None
            out.append("")
            continue
        if mark:
            fence = (mark.group(1)[0], len(mark.group(1)))
            out.append("")
            continue
        text, in_comment = mdmask.strip_comments(raw, in_comment)
        out.append(CODE_SPAN_RE.sub(blank_code, text))
    return "\n".join(out)


def blank_comment(match: "re.Match[str]") -> str:
    """Spaces for a LaTeX comment, so that every offset stays."""
    if match.group("code"):
        return match.group(0)
    slashes = match.group("slashes")
    return slashes + " " * (len(match.group(0)) - len(slashes))


def displays(text: str) -> Iterator[Display]:
    """Every display of a page, a nested one before the display that holds it."""
    math = LATEX_COMMENT_RE.sub(blank_comment, text)
    opened: List["re.Match[str]"] = []
    for edge in EDGE_RE.finditer(math):
        if edge.group("begin") or edge.group("macro"):
            opened.append(edge)
        elif opened:
            start = opened.pop()
            yield Display(start.start(), start.end(), math[start.end():edge.start()])


def rows(body: str) -> Iterator[Tuple[int, int, List[str]]]:
    """Each row of a display as ``(start, end, cells)``, split outside braces and inner blocks."""
    depth = start = cell = 0
    cells: List[str] = []
    for token in TOKEN_RE.finditer(body):
        mark = token.group(0)
        if mark == "{" or mark.startswith(r"\begin{"):
            depth += 1
        elif mark == "}" or mark.startswith(r"\end{"):
            depth -= 1
        elif depth == 0 and mark == "&":
            cells.append(body[cell:token.start()])
            cell = token.end()
        elif depth == 0 and mark.startswith(r"\\"):
            yield start, token.start(), [*cells, body[cell:token.start()]]
            cells, start, cell = [], token.end(), token.end()
    yield start, len(body), [*cells, body[cell:]]


def is_number(math: str) -> bool:
    """Whether an expression holds numbers and no symbol for a quantity."""
    rest = NUMBER_COMMAND_RE.sub(" ", INLINE_CODE_RE.sub("1", math))
    return bool(re.search(r"\d", rest)) and not re.search(r"[A-Za-z\\]", rest)


def chains(body: str, offset: int) -> List[List[Step]]:
    """The chains of relation rows in a display; ``offset`` is where its body starts."""
    found: List[List[Step]] = []
    for start, end, cells in rows(body):
        left, value = INTERTEXT_RE.sub("", cells[0]).strip(), cells[1] if len(cells) > 1 else ""
        relation = RELATION_RE.match(value)
        if relation:
            value = value[relation.end():]
        elif len(cells) > 1:
            relation = RELATION_BEFORE_RE.search(left)
            left = left[:relation.start()].strip() if relation else left
        text = body[start:end]
        defining = bool(DEFINING_RE.search(text))
        reason = defining or any(c.strip() for c in cells[2:]) or bool(INLINE_REASON_RE.search(text))
        defines = defining or reason and bool(DEFINITION_NAMED_RE.search(text))
        if not relation:
            # A row with no relation carries on the row above it.
            if found and found[-1] and not left:
                last = found[-1][-1]
                found[-1][-1] = Step(last.start, offset + end, last.left, last.value + " " + value,
                                     last.reason or reason, last.names_definition or defines)
            elif text.strip():
                found.append([])
            continue
        step = Step(offset + start + len(text) - len(text.lstrip()), offset + end,
                    left, value, reason, defines)
        if left or not found:
            found.append([step])
        else:
            found[-1].append(step)
    return [c for c in found if c]


def math_start(text: str, start: int) -> int:
    """Where the math block that holds the display at ``start`` opens.

    A lead-in such as ``f(x) =`` may stand between the ``$$`` and the display.
    """
    opening = max(text.rfind("$$", 0, start), text.rfind("\\[", 0, start))
    return opening if opening > text.rfind("\n\n", 0, start) else start


def sentence_before(text: str, start: int) -> str:
    """The sentence that leads into the display at ``start``."""
    before = text[:math_start(text, start)].rstrip()
    paragraph = re.split(r"\n[ \t]*\n", before)[-1]
    return re.split(r"(?<=[.?!])\s+(?=[A-Z@$\[])", paragraph)[-1]


def is_exempt(text: str, lines: List[str], start: int) -> bool:
    """Whether the allow comment stands right before the display's math block.

    Blank lines and an opening div fence may stand between the two.
    """
    index = text.count("\n", 0, math_start(text, start))
    if ALLOW_RE.search(lines[index]):
        return True
    index -= 1
    while index >= 0 and (not lines[index].strip() or re.match(r"\s*:::+\s*\S", lines[index])):
        index -= 1
    return index >= 0 and bool(ALLOW_RE.search(lines[index]))


def is_arithmetic(chain: List[Step], index: int) -> bool:
    """Whether a step goes from numbers alone to numbers alone."""
    before = chain[index - 1].value if index else chain[0].left
    return is_number(before) and is_number(chain[index].value)


def starts_from_definition(sentence: str) -> bool:
    """Whether the sentence says that the display after it starts from a definition."""
    return bool(FROM_DEFINITION_RE.search(sentence)) and not USED_ALREADY_RE.search(sentence)


def leads_into_chain(text: str, offset: int) -> bool:
    """Whether a display of two or more rows comes next."""
    display = CHAIN_DISPLAY_RE.match(text, offset)
    return bool(display) and "\\\\" in re.split(r"\\end\{|\\ea\b", text[display.end():], maxsplit=1)[0]


def display_open(text: str, offset: int) -> int:
    """Where the display around an offset opens, or the offset itself outside one."""
    if text.count("$$", 0, offset) % 2:
        return text.rfind("$$", 0, offset)
    opened = text.rfind("\\begin{align", 0, offset)
    return opened if opened > text.rfind("\\end{align", 0, offset) else offset


def unnamed_definitions(text: str) -> Iterator[int]:
    """The offset of each "by definition" whose sentence or row names no definition."""
    for not_prose in (FRONT_MATTER_RE, NOT_PROSE_RE):
        text = not_prose.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), text)
    edges = [0, *(m.end() for m in SENTENCE_EDGE_RE.finditer(text)), len(text)]
    for phrase in BARE_DEFINITION_RE.finditer(text):
        after = next(e for e in edges if e >= phrase.end())
        start = max(e for e in edges if e <= phrase.start())
        line = text[text.rfind("\n", 0, phrase.start()) + 1:phrase.start()]
        # The sentence that leads into a chain of rows is the rule above's to read.
        newline = text.find("\n", phrase.end())
        leads_in = newline >= 0 and text[phrase.end():after].strip(" \n,:$") == "" \
            and leads_into_chain(text, newline)
        if not line.lstrip().startswith(">") and not leads_in \
                and not CITES_DEFINITION_RE.search(text[start:after]):
            yield phrase.start()


def scan_file(lines: List[str]) -> List[Finding]:
    """Every derivation of a page with a step that lacks its reason."""
    text = masked_text(lines)
    found: List[Finding] = []
    definitions = [(div.start + 1, div.end + 1) for div in base.find_divs(lines)]

    def line_of(offset: int) -> int:
        return text.count("\n", 0, offset) + 1

    for env in displays(text):
        line = line_of(env.open)
        if is_exempt(text, lines, env.open) or any(first <= line <= last for first, last in definitions):
            continue
        for nth, chain in enumerate(chains(env.body, env.start)):
            undefined = (nth == 0 and len(chain) >= MIN_DEFINITION_STEPS
                         and not chain[0].names_definition
                         and starts_from_definition(sentence_before(text, env.open)))
            if undefined:
                span = (line_of(chain[0].start), line_of(chain[0].end))
                lead = sentence_before(text, env.open)
                at = text.rfind(lead, 0, env.open)
                found.append(Finding(span[0], (span, (line_of(at), line_of(at + len(lead)))),
                    "The sentence before this derivation says it starts from a definition, but the "
                    "first step's reason names none. Start with the definition's own form, with "
                    "\"definition of ...\" beside it, and give the next step a line of its own."))
            if len(chain) < MIN_STEPS:
                continue
            for index, step in enumerate(chain):
                if step.reason or is_arithmetic(chain, index) or (undefined and index == 0):
                    continue
                span = (line_of(step.start), line_of(step.end))
                found.append(Finding(span[0], (span,),
                    f"This step of a {len(chain)}-step derivation has no reason beside it, which "
                    "can hide a skipped step. Add the definition, result, assumption or operation "
                    "it uses after \"&&\", as in \"&& \\text{(LOTUS)}\"."))
    for offset in unnamed_definitions(text):
        line = line_of(offset)
        # A comment before a display covers its rows.
        first = line_of(display_open(text, offset))
        if not any(ALLOW_RE.search(kept) for kept in lines[max(first - 2, 0):line]):
            found.append(Finding(line, ((line, line),),
                "This says \"by definition\" and does not say which definition. Name it and link it, "
                "as in \"By the definition of [cross-entropy](#def-cross-entropy)\"."))
    return sorted(found)


class Report(NamedTuple):
    findings: List[Tuple[str, Finding]]
    files: int
    skipped: bool


def wanted_lines(base_ref: str, globs: List[str], whole_tree: bool
                 ) -> Optional[Dict[str, Optional[Set[int]]]]:
    """The lines to report per path (None for every line), or None when git cannot say."""
    if whole_tree:
        paths = diffscope.git_paths(["ls-files", "--", *globs])
        return None if paths is None else {path: None for path in paths}
    fork = diffscope.run_git(["merge-base", base_ref, "HEAD"]) if base_ref else None
    if fork is None or not fork.strip():
        return None
    diff = diffscope.run_git(["diff", "-U0", "--no-color", "--no-ext-diff",
                              fork.strip(), "--", *globs])
    return None if diff is None else dict(diffscope.new_lines(diff))


def run_check(base_ref: str, globs: List[str], ignores: list, whole_tree: bool) -> Report:
    wanted = wanted_lines(base_ref, globs, whole_tree)
    if wanted is None:
        return Report([], 0, True)
    findings: List[Tuple[str, Finding]] = []
    files = 0
    for rel in sorted(wanted):
        keep = wanted[rel]
        content = None if diffscope.ignored(rel, ignores) else diffscope.read_lines(rel)
        if content is None or keep == set():
            continue
        files += 1
        findings += [(rel, f) for f in scan_file(content)
                     if keep is None or any(first <= n <= last for first, last in f.spans
                                            for n in keep)]
    return Report(findings, files, False)


def main() -> int:
    base_ref = os.environ.get("CSR_BASE_REF", "").strip()
    globs = os.environ.get("CSR_GLOBS", "").split() or DEFAULT_GLOBS.split()
    ignores = diffscope.compile_ignores(
        diffscope.split_list(os.environ.get("CSR_PATHS_IGNORE", "")))
    fail = diffscope.env_flag("CSR_FAIL", _DEFAULT_FAIL)
    whole_tree = diffscope.env_flag("CSR_WHOLE_TREE", False)

    report = run_check(base_ref, globs, ignores, whole_tree)
    if report.skipped:
        reason = f"could not diff against '{base_ref}'" if base_ref else "no base-ref given"
        print(f"{'::warning::' if base_ref else ''}Skipping the step-reasons check for this run "
              f"({reason}; not falling back to a whole-tree scan).")
        return 0
    print(f"Examined {report.files} file(s) "
          f"(scope: {'whole tree' if whole_tree else f'lines added since {base_ref}'}).")
    severity = "error" if fail else "warning"
    for rel, f in report.findings:
        print(f"::{severity} file={diffscope.escape_property(rel)},line={f.line}::{f.message}")
    if not report.findings:
        print("Every examined derivation step has a reason beside it.")
        return 0
    print(f"\n{len(report.findings)} derivation step(s) with a missing reason or definition.")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
