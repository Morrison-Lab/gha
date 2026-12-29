"""How the diff-scoped checks read a moved, relinked, or respelled line (gha#2469).

Each check runs as CI runs it, over a throwaway repository, on a sample it
flags.  A check that judges what a line says must pass a sample that moved to
another page as it was.  A check that judges where a line stands must still
flag it, since the move can bring in the fault.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "check-common"))
import diffscope  # noqa: E402

SOLUTION = "::: {{#exr-a}}\n{ask}\n:::\n\n::: {{#sol-a}}\n{answer}\n:::\n"
SMOOTH = "```{r}\n#| label: fit\nggplot(hers, aes(x, y)) +\n  geom_smooth()\n```\n"
CHUNK = "```{r}\n#| label: fit\n#| code-fold: false\nfit <- lm(y ~ x)\n```\n"

# check: (environment prefix, a sample it flags)
SAYS = {
    "check-bare-yes-no": ("BYN", SOLUTION.format(ask="Is it?", answer="No.")),
    "check-base-r-tabs": ("CBR", "::: {.panel-tabset}\n\n#### R (tidymodels)\n\nSee [fit](a.qmd#x).\n\n#### Python\n\nB.\n\n:::\n"),
    "check-code-fold": ("CCF", CHUNK),
    "check-code-messages": ("CCM", SMOOTH),
    "check-corollary-sources": ("CCS", "::: {#cor-a}\nThe mean is one.\n:::\n\n::: proof\nBy arithmetic.\n:::\n"),
    "check-def-title-synonyms": ("DTS", "::: {#def-a}\n\n#### Logistic function (also called the [sigmoid](a.qmd#x))\n\nA map.\n\n:::\n"),
    "check-definition-equations": ("DE", "::: {#def-a}\nThe [mean](a.qmd#x) is:\n\n$$\\mu = a = b$$\n:::\n"),
    "check-definition-expectation": ("DX", "::: {#def-a}\nThe [mean](a.qmd#x) is:\n\n$$\\mu \\eqdef \\sum_x x p(x)$$\n:::\n"),
    "check-extracted-lemmas": ("EL", "::: {#sol-a}\n\nFor any random variable $Z$, $E[Z^2] = 1$, see [this](a.qmd#x).\n\n:::\n"),
    "check-figure-placement": ("FPL", "::: {#fig-a}\n![](a.png)\n\nThe [mean](a.qmd#x).\n:::\n"),
    "check-heading-titles": ("HTT", "# Why the [cost](a.qmd#x) falls\n\nText.\n"),
    "check-informal-definitions": ("INFORMAL_DEFS", "A **level set** is a set of points, see [this](a.qmd#x).\n"),
    "check-key-equations-displayed": ("KED", "::: proof\nThis [step](a.qmd#x) yields $D \\beta = y$.\n:::\n"),
    "check-result-definition-links": ("CRDL", "::: {#thm-a}\nThe mean is one.\n:::\n"),
    "check-results-in-remarks": ("RIR", "::: {#rem-a}\nThe [mean](a.qmd#x) equals:\n\n$$x = 1$$\n:::\n"),
    "check-self-reference": ("SRF", "The following example shows the [mean](a.qmd#x).\n"),
}
STANDS = {
    "check-exercise-before-result": ("CEB", "::: {#thm-a}\nThe [mean](a.qmd#x) is one.\n:::\n"),
    "check-heading-levels": ("HLV", "# One\n\n### Two in [part](a.qmd#x)\n\nText.\n"),
    "check-heading-siblings": ("CHS", "# One\n\n## The [only](a.qmd#x) part\n\n# Two\n\nText.\n"),
    "check-restated-results": ("RR", SOLUTION.format(ask="Derive the [mean](a.qmd#x).", answer="$$\nx = 1\n$$")),
}
EVERY = {**SAYS, **STANDS}
NOTE = "::: {{#def-a}}\n\n#### The {title}\n\nA sum.\n\n:::\n"
# A check that passes a sample when it only leaves a list item.
LEAVES_A_LIST = {
    **SAYS,
    "check-heading-titles": ("HTT", NOTE.format(title="[mean](a.qmd#x)")),
    "check-notes-name-links": ("CNL", "- One.\n\n  See the DATA 471 notes.\n"),
    "check-new-line-breaks": ("NLB", "- One.\n\n  One sentence is here. Another one follows it.\n"),
}
# check: (environment prefix, a page with no fault, that page after some lines lost their indent)
DEDENT_IS_THE_FAULT = {
    "check-tree-lists": ("TLS", "::: {#exm-t}\nA parse tree:\n\n  - r\n  - a\n    - b\n:::\n",
                         "::: {#exm-t}\nA parse tree:\n\n- r\n  - a\n    - b\n:::\n"),
    "check-stub-sections": ("CSS", "- I\n\n  ## Means\n\n  Means moved to [Means](m.qmd).\n",
                            "- I\n\n## Means\n\nMeans moved to [Means](m.qmd).\n"),
    "check-note-sheet-rows": ("NSR", "- [Mean](a.qmd#x): $m$\n  This is the usual average.\n",
                              "- [Mean](a.qmd#x): $m$\n\nThis is the usual average.\n"),
    "check-rubric-checklists": ("RCL", "- Part.\n\n  Grading (4 points):\n\n  One item per criterion.\n\n  - [ ] 4 points: slope\n",
                                "- Part.\n\nGrading (4 points):\n\nOne item per criterion.\n\n- [ ] 4 points: slope\n"),
}
PREFIX = {check: row[0] for check, row in {**LEAVES_A_LIST, **DEDENT_IS_THE_FAULT, **EVERY}.items()}


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],  # phi-allow
                   cwd=repo, check=True, capture_output=True)


def flags(repo: Path, check: str, before: dict[str, str], after: dict[str, str],
          settings: dict[str, str] | None = None) -> bool:
    """Whether `check` flags the change from the pages `before` to the pages `after`."""
    git(repo, "init", "-q", "-b", "main")
    for pages in (before, after):
        for name, text in pages.items():
            (repo / name).write_text(f'---\ntitle: "T"\n---\n\n{text}')
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "x")
    prefix = PREFIX[check]
    env = {"PATH": os.environ["PATH"], f"{prefix}_BASE_REF": "HEAD^1", f"{prefix}_FAIL": "true",
           "INFORMAL_DEFS_DIFF_SCOPED": "true", **(settings or {})}
    result = subprocess.run([sys.executable, str(ROOT / check / f"{check}.py")], cwd=repo, env=env,
                            capture_output=True, text=True, check=False)
    assert "Skipping" not in result.stdout and "Traceback" not in result.stderr, result.stdout + result.stderr
    assert (result.returncode != 0) == ("::error" in result.stdout), result.stdout
    return result.returncode != 0


OLD, NEW = "old.qmd", "new.qmd"
PLAIN = "Plain text.\n"


@pytest.mark.parametrize("check", EVERY)
def test_a_new_sample_is_flagged(tmp_path: Path, check: str) -> None:
    assert flags(tmp_path, check, {OLD: PLAIN, NEW: PLAIN}, {OLD: PLAIN + "\nMore.\n", NEW: EVERY[check][1]})


@pytest.mark.parametrize("check", EVERY)
def test_a_sample_moved_to_another_page(tmp_path: Path, check: str) -> None:
    sample = EVERY[check][1]
    moved = flags(tmp_path, check, {OLD: sample, NEW: PLAIN}, {OLD: PLAIN, NEW: sample})
    assert moved == (check in STANDS)


DEDENT = """\
diff --git a/a.qmd b/a.qmd
--- a/a.qmd
+++ b/a.qmd
@@ -1,3 +1,4 @@
-  see [x](a.qmd#x)
-  plain
-- item
+see [x](b.qmd#x)
+see x
+plain
+  - item
"""


def test_a_dedented_line_is_placed_and_not_new() -> None:
    # Line 2 lost its link, and line 4 gained an indent.
    assert diffscope.new_lines(DEDENT) == {"a.qmd": {2, 4}}
    assert diffscope.placed_lines(DEDENT) == {"a.qmd": {1, 2, 3, 4}}


ITEM = "- An item:\n\n"


@pytest.mark.parametrize("check", LEAVES_A_LIST)
@pytest.mark.parametrize("moved", [True, False])
def test_a_sample_that_leaves_a_list_item(tmp_path: Path, check: str, moved: bool) -> None:
    sample = LEAVES_A_LIST[check][1]
    indented = "".join("  " + line if line.strip() else line for line in sample.splitlines(keepends=True))
    old = ITEM + (indented if moved else "")
    assert flags(tmp_path, check, {OLD: old, NEW: PLAIN}, {OLD: ITEM, NEW: sample},
                 {"NLB_GLOBS": "*.qmd"}) != moved


@pytest.mark.parametrize("check", DEDENT_IS_THE_FAULT)
def test_a_dedent_that_brings_in_a_fault_is_flagged(tmp_path: Path, check: str) -> None:
    _, before, after = DEDENT_IS_THE_FAULT[check]
    assert flags(tmp_path, check, {OLD: before}, {OLD: after}, {"NSR_GLOBS": "*.qmd"})


@pytest.mark.parametrize("check", [c for c, (_, sample) in EVERY.items() if "a.qmd#x" in sample])
def test_a_line_whose_link_alone_changed_passes(tmp_path: Path, check: str) -> None:
    sample = EVERY[check][1]
    assert not flags(tmp_path, check, {OLD: sample}, {OLD: sample.replace("a.qmd#x", "b.qmd#x")})


@pytest.mark.parametrize("before, after, flagged", [
    # One chunk's option goes, and another chunk gains the same line: that is new.
    ({OLD: CHUNK, NEW: "```{r}\nplot(z)\n```\n"},
     {OLD: CHUNK.replace("#| code-fold: false\n", ""), NEW: "```{r}\n#| code-fold: false\nplot(z)\n```\n"}, True),
    # A new chunk beside a deleted one that shares only its option and fence.
    ({OLD: CHUNK, NEW: PLAIN}, {OLD: PLAIN, NEW: "```{r}\n#| code-fold: false\nplot(z)\n```\n"}, True),
    # A moved chunk with one line changed.
    ({OLD: CHUNK, NEW: PLAIN}, {OLD: PLAIN, NEW: CHUNK.replace("y ~ x", "y ~ z")}, True),
])
def test_a_shared_option_line_does_not_make_a_chunk_moved(tmp_path: Path, before, after, flagged) -> None:
    assert flags(tmp_path, "check-code-fold", before, after) == flagged


def test_a_chunk_of_lines_deleted_in_different_places_is_new(tmp_path: Path) -> None:
    chunk = "```{r}\n#| code-fold: false\nplot(z)\n```\n"
    before = {OLD: CHUNK + "\nText.\n\n```{r}\nplot(z)\n```\n", NEW: PLAIN}
    assert flags(tmp_path, "check-code-fold", before, {OLD: PLAIN, NEW: chunk})


def test_a_bare_yes_is_not_moved_from_an_answer_that_was_expanded(tmp_path: Path) -> None:
    yes = SOLUTION.format(ask="Is it?", answer="Yes.")
    after = {OLD: yes.replace("Yes.", "Yes: it is."), NEW: yes.replace("-a}", "-b}")}
    assert flags(tmp_path, "check-bare-yes-no", {OLD: yes, NEW: PLAIN}, after)


@pytest.mark.parametrize("check, linked", [
    ("check-extracted-lemmas", "::: {#sol-a}\n\nFor any random variable $Z$, $E[Z^2] = 1$, by @lem-a and [the lemma](a.qmd#lem-x).\n\n:::\n"),
    ("check-informal-definitions", "::: {#def-a}\n\n#### Mean\n\nThe **mean** is the [average](a.qmd#def-x) value.\n\n:::\n"),
])
def test_a_line_that_lost_its_link_is_new(tmp_path: Path, check: str, linked: str) -> None:
    bare = diffscope.strip_links(linked.replace("@lem-a and ", ""))
    other = {"terms.qmd": "::: {#def-x}\n\n#### Average\n\nA sum over a [count](a.qmd#def-y).\n\n:::\n"}
    assert flags(tmp_path, check, {OLD: linked, **other}, {OLD: bare})


DEFINITION = "::: {#def-a}\nThe mean is:\n\n$$\n\\mu = a = b\n$$\n:::\n"
OTHER = "::: {#def-b}\nThe scale is:\n\n$$\n\\sd = c = d\n$$\n:::\n"
SHORT = "::: {#def-a}\nThe mean is:\n\n$$\n\\mu = a\n$$\n:::\n"
THEOREM = "::: {#thm-a}\nThe mean is one.\nSee @def-mean.\n:::\n"
LINK = "See @def-mean.\n"
COROLLARY = "::: {#cor-a}\nThe mean is one.\n:::\n"
PROOF = "\n::: proof\nBy @thm-b.\n:::\n"
OK = "<!-- def-equiv-ok: both forms are standard -->\n"
SECOND = "\n$$\n\\mu = c\n$$\n"


@pytest.mark.parametrize("check, before, after", [
    # One plot's call goes, and another plot gains the same line.
    ("check-code-messages", {OLD: SMOOTH, NEW: "```{r}\nggplot(birthweight) +\n  geom_line()\n```\n"},
     {OLD: SMOOTH.replace("  geom_smooth()", "  geom_line()"), NEW: "```{r}\nggplot(birthweight) +\n  geom_smooth()\n```\n"}),
    # A definition moves and changes, or takes in an equation that stood outside it.
    ("check-definition-equations", {OLD: DEFINITION, NEW: PLAIN}, {OLD: PLAIN, NEW: DEFINITION.replace("= b", "= c")}),
    ("check-definition-equations", {OLD: SHORT + SECOND}, {OLD: SHORT.removesuffix(":::\n") + SECOND + ":::\n"}),
    # A theorem moves and loses its last line, or a line in its middle stays behind.
    ("check-result-definition-links", {OLD: THEOREM, NEW: PLAIN}, {OLD: PLAIN, NEW: THEOREM.replace(LINK, "")}),
    ("check-result-definition-links", {OLD: "::: {#thm-a}\nSee @def-mean.\nThe mean is one.\n:::\n", NEW: PLAIN},
     {OLD: LINK, NEW: THEOREM.replace(LINK, "")}),
    # A corollary moves without the proof that names its source.
    ("check-corollary-sources", {OLD: COROLLARY + PROOF, NEW: PLAIN}, {OLD: PROOF, NEW: COROLLARY}),
    # A remark or a definition moves without its allow comment.
    ("check-definition-equations", {OLD: DEFINITION.removesuffix(":::\n") + OK + ":::\n", NEW: PLAIN}, {OLD: PLAIN, NEW: DEFINITION}),
    # One block goes, and two copies of it come.
    ("check-result-definition-links", {OLD: THEOREM.replace(LINK, ""), NEW: PLAIN},
     {OLD: PLAIN, NEW: THEOREM.replace(LINK, ""), "third.qmd": THEOREM.replace(LINK, "")}),
    ("check-code-messages", {OLD: SMOOTH, NEW: PLAIN}, {OLD: PLAIN, NEW: SMOOTH, "third.qmd": SMOOTH}),
    # A copy is new, though the original stays.
    ("check-definition-equations", {OLD: DEFINITION, NEW: PLAIN}, {OLD: DEFINITION, NEW: DEFINITION.replace("def-a", "def-b")}),
])
def test_a_move_that_brings_in_a_fault_is_flagged(tmp_path: Path, check: str, before, after) -> None:
    assert flags(tmp_path, check, before, after)


@pytest.mark.parametrize("check, sample", [("check-code-messages", SMOOTH), ("check-definition-equations", DEFINITION),
                                           ("check-results-in-remarks", SAYS["check-results-in-remarks"][1])])
def test_a_block_moved_out_of_an_ignored_page_is_flagged(tmp_path: Path, check: str, sample: str) -> None:
    (tmp_path / "drafts").mkdir()
    assert flags(tmp_path, check, {"drafts/x.qmd": sample, NEW: PLAIN}, {"drafts/x.qmd": PLAIN, NEW: sample},
                 {f"{SAYS[check][0]}_PATHS_IGNORE": "drafts/"})


@pytest.mark.parametrize("before, after", [
    # Two definitions trade places; git keeps the lines they share as context.
    ({OLD: DEFINITION + "\n" + OTHER}, {OLD: OTHER + "\n" + DEFINITION}),
    # A definition moves, and a recall of its equation stays.
    ({OLD: DEFINITION, NEW: PLAIN}, {OLD: "Recall:\n\n$$\n\\mu = a = b\n$$\n", NEW: DEFINITION}),
])
def test_a_moved_definition_passes_when_git_keeps_some_of_its_lines(tmp_path: Path, before, after) -> None:
    assert not flags(tmp_path, "check-definition-equations", before, after)


@pytest.mark.parametrize("check, linked, bare", [
    ("check-result-definition-links", "::: {#thm-a}\nThe [mean](a.qmd#def-x) is one.\n:::\n", "::: {#thm-a}\nThe mean is one.\n:::\n"),
    ("check-corollary-sources", "::: {#cor-a}\nBy [this](a.qmd#thm-x), it is one.\n:::\n", "::: {#cor-a}\nBy this, it is one.\n:::\n"),
])
@pytest.mark.parametrize("page", [OLD, NEW])
def test_a_result_that_lost_its_link_is_flagged(tmp_path: Path, check: str, linked: str, bare: str, page: str) -> None:
    assert flags(tmp_path, check, {OLD: linked, NEW: PLAIN}, {OLD: PLAIN, page: bare})


DIFF = """\
diff --git a/a.qmd b/a.qmd
--- a/a.qmd
+++ b/a.qmd
@@ -1,3 +1,5 @@
-moved
-the colour of [x](a.qmd#x)
-see [x](a.qmd#x)
+new
+
+moved
+the color of [x](a.qmd#x)
+see [x](b.qmd#x)
"""

LOST = """\
diff --git a/a.qmd b/a.qmd
--- a/a.qmd
+++ b/a.qmd
@@ -1,3 +1,3 @@
-see [x](a.qmd#x)
-a mean
-both [x](a.qmd#x)
+see x
+a [mean](b.qmd#x)
+both x
@@ -9 +9,0 @@
-both x
"""


def test_new_lines_keeps_a_line_that_lost_a_link() -> None:
    # Line 2 gained its link, and line 3's text also stood somewhere without one.
    assert diffscope.new_lines(LOST) == {"a.qmd": {1}}


def test_new_lines_and_placed_lines_differ_on_a_moved_line() -> None:
    assert diffscope.new_lines(DIFF) == {"a.qmd": {1}}
    assert diffscope.placed_lines(DIFF) == {"a.qmd": {1, 3}}
