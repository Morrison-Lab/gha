"""Unit tests for check-outtakes-duplicates.

Covers both directions (restored to a live page, sent to the outtakes without
being removed), what is ignored (short paragraphs, disabled includes, code,
the opt-out comment), moves between files on one side, paths-ignore leaving the
outtakes readable, diff scoping, the whole-tree count, the skip-not-fallback
guard, and the defaults the action, the reusable workflow and the script
share.

The script's name has a hyphen, so load it by path.
"""

import importlib.util
import subprocess
from pathlib import Path

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_outtakes_duplicates", _DIR / "check-outtakes-duplicates.py"
)
assert _spec is not None and _spec.loader is not None
otd = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(otd)

BLOCK = (
    "Setting aside a tenth of the data for validation and a tenth for testing\n"
    "leaves the model fitting on the remaining eighty percent,\n"
    "and on a small dataset that costs twice over.\n"
)
OTHER = (
    "A decision tree splits the feature space into rectangles\n"
    "and predicts a constant in each one of them, which is easy to read.\n"
)
OUT = "chapters/outtakes/_cv.qmd"
LIVE = "chapters/cv.qmd"


def _git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def _repo(tmp_path, monkeypatch):
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "config", "user.email", "t@example.com")  # phi-allow: synthetic test address
    _git(tmp_path, "config", "user.name", "t")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _write(repo, files):
    for rel, text in files.items():
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def _commit(repo, files, message):
    _write(repo, files)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", message)


def _run(base_ref="", whole_tree=False, ignores=(), globs=("*.qmd",)):
    outtakes = otd.diffscope.compile_ignores([otd.DEFAULT_OUTTAKES])
    patterns = otd.diffscope.compile_ignores(list(ignores))
    return otd.run_check(base_ref, list(globs), patterns, outtakes, whole_tree,
                         15, 15, 0.6)


def _flagged(report):
    return sorted((f.path, f.outtakes_side) for f in report.findings)


# -- the two directions -------------------------------------------------------

def test_restored_without_trimming_the_outtakes_is_flagged(tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    _commit(repo, {OUT: BLOCK, LIVE: OTHER}, "base")
    _commit(repo, {LIVE: OTHER + "\n" + BLOCK}, "restore")
    report = _run("HEAD~1")
    assert _flagged(report) == [(LIVE, False)]
    assert report.findings[0].other == OUT


def test_restored_and_trimmed_passes(tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    _commit(repo, {OUT: BLOCK, LIVE: OTHER}, "base")
    (repo / OUT).unlink()
    _commit(repo, {LIVE: OTHER + "\n" + BLOCK}, "restore and trim")
    assert _flagged(_run("HEAD~1")) == []


def test_sent_to_outtakes_without_removal_is_flagged(tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    _commit(repo, {LIVE: OTHER + "\n" + BLOCK}, "base")
    _commit(repo, {OUT: BLOCK}, "copy to outtakes")
    report = _run("HEAD~1")
    assert _flagged(report) == [(OUT, True)]
    assert report.findings[0].other == LIVE


def test_sent_to_outtakes_and_removed_passes(tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    _commit(repo, {LIVE: OTHER + "\n" + BLOCK}, "base")
    _commit(repo, {OUT: BLOCK, LIVE: OTHER}, "move to outtakes")
    assert _flagged(_run("HEAD~1")) == []


def test_reflowed_copy_is_still_flagged(tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    _commit(repo, {OUT: BLOCK, LIVE: OTHER}, "base")
    reflowed = " ".join(BLOCK.split()) + "\n"
    _commit(repo, {LIVE: OTHER + "\n" + reflowed}, "restore reflowed")
    assert _flagged(_run("HEAD~1")) == [(LIVE, False)]


# -- what is not compared -----------------------------------------------------

def test_short_paragraph_is_not_examined(tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    short = "See the solution below for the details.\n"
    _commit(repo, {OUT: short, LIVE: OTHER}, "base")
    _commit(repo, {LIVE: OTHER + "\n" + short}, "restore")
    assert _flagged(_run("HEAD~1")) == []


def test_disabled_include_is_not_text(tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    disabled = "<!--\n" + BLOCK + "{{</* include outtakes/_cv.qmd */>}}\n-->\n"
    _commit(repo, {OUT: BLOCK, LIVE: OTHER}, "base")
    _commit(repo, {LIVE: OTHER + "\n" + disabled}, "disable")
    assert _flagged(_run("HEAD~1")) == []


def test_code_is_not_compared(tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    code = "```{r}\n" + BLOCK + "```\n"
    _commit(repo, {OUT: code, LIVE: OTHER}, "base")
    _commit(repo, {LIVE: OTHER + "\n" + code}, "restore code")
    assert _flagged(_run("HEAD~1")) == []


def test_opt_out_comment_exempts_the_paragraph(tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    _commit(repo, {OUT: BLOCK, LIVE: OTHER}, "base")
    kept = "<!-- outtakes-duplicate-ok: kept as the old wording -->\n" + BLOCK
    _commit(repo, {LIVE: OTHER + "\n" + kept}, "restore on purpose")
    assert _flagged(_run("HEAD~1")) == []


def test_opt_out_without_a_reason_does_not_exempt(tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    _commit(repo, {OUT: BLOCK, LIVE: OTHER}, "base")
    kept = "<!-- outtakes-duplicate-ok: -->\n" + BLOCK
    _commit(repo, {LIVE: OTHER + "\n" + kept}, "restore")
    assert _flagged(_run("HEAD~1")) == [(LIVE, False)]


def test_moving_a_paragraph_between_pages_passes(tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    page_b = "chapters/other.qmd"
    _commit(repo, {OUT: BLOCK, LIVE: OTHER + "\n" + BLOCK, page_b: OTHER}, "base")
    _commit(repo, {LIVE: OTHER, page_b: OTHER + "\n" + BLOCK}, "move between pages")
    assert _flagged(_run("HEAD~1")) == []


def test_untouched_duplicate_is_not_reflagged(tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    _commit(repo, {OUT: BLOCK, LIVE: OTHER + "\n" + BLOCK}, "base")
    _commit(repo, {"chapters/new.qmd": OTHER}, "unrelated")
    assert _flagged(_run("HEAD~1")) == []


def test_paths_ignore_never_hides_the_outtakes(tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    _commit(repo, {OUT: BLOCK, LIVE: OTHER}, "base")
    _commit(repo, {LIVE: OTHER + "\n" + BLOCK}, "restore")
    report = _run("HEAD~1", ignores=["_extensions/**", "**/outtakes/**"])
    assert _flagged(report) == [(LIVE, False)]


def test_paths_ignore_skips_a_live_page(tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    _commit(repo, {OUT: BLOCK, LIVE: OTHER}, "base")
    _commit(repo, {LIVE: OTHER + "\n" + BLOCK}, "restore")
    assert _flagged(_run("HEAD~1", ignores=["chapters/cv.qmd"])) == []


# -- whole tree and skip ------------------------------------------------------

def test_whole_tree_counts_existing_duplicates(tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    _commit(repo, {OUT: BLOCK, LIVE: OTHER + "\n" + BLOCK}, "base")
    report = _run(whole_tree=True)
    assert _flagged(report) == [(LIVE, False)]
    assert report.examined == 2


def test_no_base_ref_skips(tmp_path, monkeypatch):
    _repo(tmp_path, monkeypatch)
    assert _run("").status == "skipped"


def test_unresolvable_base_ref_skips(tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    _commit(repo, {LIVE: OTHER}, "base")
    assert _run("no-such-ref").status == "skipped"


LONG = (
    "Cross-validation splits the training data into several folds and fits "
    "the model once for each fold that is held out.\n"
    "The average error over the held-out folds then estimates how well the "
    "model will predict data it has never seen.\n"
)


def test_one_word_edit_of_an_existing_duplicate_passes(tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    _commit(repo, {OUT: LONG, LIVE: OTHER + "\n" + LONG}, "base")
    edited = LONG.replace("several folds", "several equal folds")
    first_line = edited.splitlines()[0]
    assert len(first_line.split()) >= 15  # the edited line alone is long enough
    _commit(repo, {LIVE: OTHER + "\n" + edited}, "one-word edit")
    report = _run("HEAD~1")
    assert report.examined == 1  # the edited line was compared
    assert _flagged(report) == []


def test_reflowing_an_existing_duplicate_passes(tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    _commit(repo, {OUT: LONG, LIVE: OTHER + "\n" + LONG}, "base")
    reflowed = " ".join(LONG.split()) + "\n"
    _commit(repo, {LIVE: OTHER + "\n" + reflowed}, "reflow")
    report = _run("HEAD~1")
    assert report.examined == 1
    assert _flagged(report) == []


def test_added_run_continues_across_an_unchanged_comment(tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    second, third = BLOCK.splitlines()[1:]
    note = "<!-- a note kept from before -->\n"
    _commit(repo, {OUT: BLOCK, LIVE: OTHER + "\n" + note}, "base")
    _commit(repo, {LIVE: OTHER + "\n" + second + "\n" + note + third + "\n"},
            "restore around the comment")
    assert _flagged(_run("HEAD~1")) == [(LIVE, False)]


def test_unrelated_edit_of_another_holder_does_not_hide_a_new_copy(
        tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    page_b = "chapters/other.qmd"
    _commit(repo, {OUT: BLOCK, LIVE: OTHER, page_b: BLOCK + "\nA typoo.\n"},
            "base")
    _commit(repo, {LIVE: OTHER + "\n" + BLOCK, page_b: BLOCK + "\nA typo.\n"},
            "copy into a third page, fix a typo elsewhere")
    assert _flagged(_run("HEAD~1")) == [(LIVE, False)]


def test_moving_a_reflowed_paragraph_between_pages_passes(tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    page_b = "chapters/other.qmd"
    _commit(repo, {OUT: BLOCK, LIVE: OTHER + "\n" + BLOCK, page_b: OTHER},
            "base")
    reflowed = " ".join(BLOCK.split()) + "\n"
    _commit(repo, {LIVE: OTHER, page_b: OTHER + "\n" + reflowed},
            "move and reflow")
    report = _run("HEAD~1")
    assert report.examined == 1
    assert _flagged(report) == []


def test_reflowing_one_holder_does_not_hide_a_new_copy(tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    page_b = "chapters/other.qmd"
    _commit(repo, {OUT: BLOCK, LIVE: OTHER + "\n" + BLOCK, page_b: OTHER},
            "base")
    reflowed = " ".join(BLOCK.split()) + "\n"
    _commit(repo, {LIVE: OTHER + "\n" + reflowed, page_b: OTHER + "\n" + BLOCK},
            "reflow in place, copy to another page")
    assert _flagged(_run("HEAD~1")) == [(page_b, False)]


def test_deleting_commented_text_does_not_hide_a_new_copy(tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    page_b = "chapters/other.qmd"
    commented = "<!--\n" + BLOCK + "-->\n"
    _commit(repo, {OUT: BLOCK, LIVE: OTHER + "\n" + commented, page_b: OTHER},
            "base")
    reflowed = " ".join(BLOCK.split()) + "\n"
    _commit(repo, {LIVE: OTHER + "\n<!--\n-->\n",
                   page_b: OTHER + "\n" + reflowed},
            "drop the commented copy, add a live one")
    assert _flagged(_run("HEAD~1")) == [(page_b, False)]


def test_short_line_deleted_elsewhere_does_not_split_a_restore(
        tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    page_b = "chapters/other.qmd"
    second, third = BLOCK.splitlines()[1:]
    split = second + "\nFor example,\n" + third + "\n"
    _commit(repo, {OUT: split, LIVE: OTHER, page_b: "For example,\n"}, "base")
    _commit(repo, {LIVE: OTHER + "\n" + split, page_b: "Otherwise.\n"},
            "restore, and delete the short line elsewhere")
    assert _flagged(_run("HEAD~1")) == [(LIVE, False)]


def test_long_line_moved_elsewhere_does_not_split_a_restore(
        tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    page_b = "chapters/other.qmd"
    first, second, third = BLOCK.splitlines()
    middle = "which the reviewers asked about twice in the spring term,"
    restored = first + "\n" + middle + "\n" + third + "\n"
    _commit(repo, {OUT: restored, LIVE: OTHER, page_b: OTHER + "\n" + middle + "\n"},
            "base")
    _commit(repo, {LIVE: OTHER + "\n" + restored, page_b: OTHER},
            "restore, and move the middle line off another page")
    assert _flagged(_run("HEAD~1")) == [(LIVE, False)]


def test_one_deletion_does_not_cover_two_new_copies(tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    page_b = "chapters/other.qmd"
    page_c = "chapters/third.qmd"
    _commit(repo, {OUT: BLOCK, LIVE: OTHER + "\n" + BLOCK, page_b: OTHER,
                   page_c: OTHER}, "base")
    _commit(repo, {LIVE: OTHER, page_b: OTHER + "\n" + BLOCK,
                   page_c: OTHER + "\n" + BLOCK}, "move one copy into two pages")
    assert _flagged(_run("HEAD~1")) == [(page_b, False), (page_c, False)]


def test_opted_out_paragraph_does_not_cover_a_new_copy_in_its_file(
        tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    kept = "<!-- outtakes-duplicate-ok: kept as the old wording -->\n" + BLOCK
    _commit(repo, {OUT: BLOCK, LIVE: OTHER + "\n" + kept}, "base")
    _commit(repo, {LIVE: OTHER + "\n" + kept + "\n" + BLOCK},
            "add an un-opted copy beside the opted-out one")
    assert _flagged(_run("HEAD~1")) == [(LIVE, False)]


def test_moving_an_opted_out_paragraph_without_its_opt_out_is_flagged(
        tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    page_b = "chapters/other.qmd"
    kept = "<!-- outtakes-duplicate-ok: kept as the old wording -->\n" + BLOCK
    _commit(repo, {OUT: BLOCK, LIVE: OTHER + "\n" + kept, page_b: OTHER},
            "base")
    _commit(repo, {LIVE: OTHER, page_b: OTHER + "\n" + BLOCK},
            "move it and drop the opt-out")
    assert _flagged(_run("HEAD~1")) == [(page_b, False)]


def test_deleting_an_opted_out_copy_does_not_cover_a_new_copy(
        tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    page_b = "chapters/other.qmd"
    page_c = "chapters/third.qmd"
    kept = "<!-- outtakes-duplicate-ok: kept as the old wording -->\n" + BLOCK
    _commit(repo, {OUT: BLOCK, LIVE: OTHER + "\n" + BLOCK,
                   page_b: OTHER + "\n" + kept, page_c: OTHER}, "base")
    _commit(repo, {page_b: OTHER, page_c: OTHER + "\n" + BLOCK},
            "delete the opted-out copy, add an un-opted one")
    assert _flagged(_run("HEAD~1")) == [(page_c, False)]


def test_opted_out_copy_does_not_hide_a_new_copy_from_the_gain_count(
        tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    page_b = "chapters/other.qmd"
    page_c = "chapters/third.qmd"
    kept = "<!-- outtakes-duplicate-ok: kept as the old wording -->\n" + BLOCK
    _commit(repo, {OUT: BLOCK, LIVE: OTHER + "\n" + BLOCK,
                   page_b: OTHER + "\n" + kept, page_c: OTHER}, "base")
    _commit(repo, {LIVE: OTHER, page_b: OTHER + "\n" + kept + "\n" + BLOCK,
                   page_c: OTHER + "\n" + BLOCK},
            "one deletion, two new un-opted copies")
    assert sorted(_flagged(_run("HEAD~1"))) == [(page_b, False),
                                                (page_c, False)]


def test_opt_out_reason_in_backticks_exempts(tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    _commit(repo, {OUT: BLOCK, LIVE: OTHER}, "base")
    kept = "<!-- outtakes-duplicate-ok: kept as `cv-summary` -->\n" + BLOCK
    _commit(repo, {LIVE: OTHER + "\n" + kept}, "restore, kept on purpose")
    assert _flagged(_run("HEAD~1")) == []


def test_backtick_in_an_earlier_comment_does_not_hide_the_opt_out(
        tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    _commit(repo, {OUT: BLOCK, LIVE: OTHER}, "base")
    kept = ("<!-- a stray ` backtick -->\n"
            "<!-- outtakes-duplicate-ok: kept as the old wording -->\n"
            + BLOCK.rstrip("\n") + " `x`\n")
    _commit(repo, {LIVE: OTHER + "\n" + kept}, "restore, kept on purpose")
    assert _flagged(_run("HEAD~1")) == []


def test_opt_out_comment_holding_a_blank_line_exempts(tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    _commit(repo, {OUT: BLOCK, LIVE: OTHER}, "base")
    kept = ("<!--\nouttakes-duplicate-ok: kept as the old wording\n\n"
            "more detail\n-->\n" + BLOCK)
    _commit(repo, {LIVE: OTHER + "\n" + kept}, "restore, kept on purpose")
    assert _flagged(_run("HEAD~1")) == []


def test_backtick_in_an_earlier_comment_with_a_blank_line(
        tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    _commit(repo, {OUT: BLOCK, LIVE: OTHER}, "base")
    kept = ("<!--\nold note\n\nwith a stray ` backtick\n-->\n"
            "<!-- outtakes-duplicate-ok: kept as the old wording -->\n"
            + BLOCK.rstrip("\n") + " `x`\n")
    _commit(repo, {LIVE: OTHER + "\n" + kept}, "restore, kept on purpose")
    assert _flagged(_run("HEAD~1")) == []


def test_opt_out_inside_a_comment_does_not_exempt_live_text(
        tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    _commit(repo, {OUT: BLOCK, LIVE: OTHER}, "base")
    leaked = ("<!--\nOld draft note.\n\n"
              "<!-- outtakes-duplicate-ok: old note -->\n"
              + BLOCK + "-->\n")
    _commit(repo, {LIVE: OTHER + "\n" + leaked}, "restore by copying")
    assert _flagged(_run("HEAD~1")) == [(LIVE, False)]


def test_wrapped_code_span_does_not_split_a_duplicate(tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    words = BLOCK.split()
    half = len(words) // 2
    wrapped = (" ".join(words[:half]) + " `a\nb\nc` "
               + " ".join(words[half:]) + "\n")
    _commit(repo, {OUT: wrapped, LIVE: OTHER}, "base")
    _commit(repo, {LIVE: OTHER + "\n" + wrapped}, "restore by copying")
    assert _flagged(_run("HEAD~1")) == [(LIVE, False)]


def test_opt_out_comment_across_lines_exempts(tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    _commit(repo, {OUT: BLOCK, LIVE: OTHER}, "base")
    kept = "<!--\nouttakes-duplicate-ok: kept as the old wording\n-->\n" + BLOCK
    _commit(repo, {LIVE: OTHER + "\n" + kept}, "restore on purpose")
    assert _flagged(_run("HEAD~1")) == []


def test_unclosed_opt_out_does_not_exempt(tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    _commit(repo, {OUT: BLOCK, LIVE: OTHER}, "base")
    kept = "<!-- outtakes-duplicate-ok: kept as the old wording\n" + BLOCK
    _commit(repo, {LIVE: OTHER + "\n" + kept}, "restore")
    assert _flagged(_run("HEAD~1")) == [(LIVE, False)]


def test_opt_out_in_a_wrapped_code_span_does_not_exempt(tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    _commit(repo, {OUT: BLOCK, LIVE: OTHER}, "base")
    named = ("See `the marker\n<!-- outtakes-duplicate-ok: why -->` for details.\n"
             + BLOCK)
    _commit(repo, {LIVE: OTHER + "\n" + named}, "restore")
    assert _flagged(_run("HEAD~1")) == [(LIVE, False)]


def test_opting_out_one_holder_does_not_hide_a_new_copy(tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    page_b = "chapters/other.qmd"
    _commit(repo, {OUT: BLOCK, LIVE: OTHER + "\n" + BLOCK, page_b: OTHER},
            "base")
    opted = BLOCK + "<!-- outtakes-duplicate-ok: kept as a summary -->\n"
    _commit(repo, {LIVE: OTHER + "\n" + opted, page_b: OTHER + "\n" + BLOCK},
            "opt out the old copy, add a new one")
    assert _flagged(_run("HEAD~1")) == [(page_b, False)]


def test_added_run_continues_across_an_overlap_ok_comment(tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    second, third = BLOCK.splitlines()[1:]
    note = "<!-- overlap-ok: quoted from the source -->\n"
    _commit(repo, {OUT: BLOCK, LIVE: OTHER + "\n" + note}, "base")
    _commit(repo, {LIVE: OTHER + "\n" + second + "\n" + note + third + "\n"},
            "restore around the comment")
    assert _flagged(_run("HEAD~1")) == [(LIVE, False)]


def test_min_run_below_the_gram_length_is_an_error(tmp_path, monkeypatch, capsys):
    _repo(tmp_path, monkeypatch)
    monkeypatch.setenv("OTD_MIN_RUN", "5")
    assert otd.main() == 2
    assert "::error::OTD_MIN_RUN=5" in capsys.readouterr().out


def test_restore_appended_to_a_paragraph_reports_the_added_line(tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    _commit(repo, {OUT: BLOCK, LIVE: OTHER}, "base")
    _commit(repo, {LIVE: OTHER + BLOCK}, "restore without a blank line")
    report = _run("HEAD~1")
    assert [(f.path, f.line) for f in report.findings] == [(LIVE, 3)]


def test_opt_out_inside_a_code_span_does_not_exempt(tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    _commit(repo, {OUT: BLOCK, LIVE: OTHER}, "base")
    named = "Use `<!-- outtakes-duplicate-ok: why -->` to opt out.\n" + BLOCK
    _commit(repo, {LIVE: OTHER + "\n" + named}, "restore")
    assert _flagged(_run("HEAD~1")) == [(LIVE, False)]


def test_deletion_in_an_ignored_path_does_not_hide_a_restore(tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    _commit(repo, {OUT: BLOCK, LIVE: OTHER, "README.md": BLOCK}, "base")
    _commit(repo, {LIVE: OTHER + "\n" + BLOCK, "README.md": "x\n"}, "restore")
    report = _run("HEAD~1", ignores=["README.md"], globs=("*.qmd", "*.md"))
    assert _flagged(report) == [(LIVE, False)]


def test_move_from_a_live_page_to_the_outtakes_is_flagged_when_another_page_holds_it(
        tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    page_b = "chapters/other.qmd"
    _commit(repo, {LIVE: OTHER + "\n" + BLOCK, page_b: BLOCK}, "base")
    _commit(repo, {LIVE: OTHER, OUT: BLOCK}, "send to outtakes")
    report = _run("HEAD~1")
    assert _flagged(report) == [(OUT, True)]
    assert report.findings[0].other == page_b


def test_whole_tree_reports_an_error_when_git_fails(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # not a repository
    assert _run(whole_tree=True).status == "error"


def test_main_exit_status(tmp_path, monkeypatch, capsys):
    repo = _repo(tmp_path, monkeypatch)
    _commit(repo, {OUT: BLOCK, LIVE: OTHER}, "base")
    _commit(repo, {LIVE: OTHER + "\n" + BLOCK}, "restore")
    monkeypatch.setenv("OTD_BASE_REF", "HEAD~1")
    assert otd.main() == 1
    assert "::error file=chapters/cv.qmd" in capsys.readouterr().out
    monkeypatch.setenv("OTD_FAIL", "false")
    assert otd.main() == 0
    assert "::warning file=chapters/cv.qmd" in capsys.readouterr().out


# -- defaults agree across action, workflow and script ------------------------

def test_defaults_agree():
    action = (_DIR / "action.yml").read_text(encoding="utf-8")
    workflow = (_DIR.parent / ".github/workflows/check-outtakes-duplicates.yml"
                ).read_text(encoding="utf-8")
    for var, name in [("OTD_FAIL", "fail"), ("OTD_OUTTAKES", "outtakes"),
                      ("OTD_MIN_WORDS", "min-words"), ("OTD_MIN_RUN", "min-run"),
                      ("OTD_DENSITY", "density")]:
        assert f"{var}: ${{{{ inputs.{name} }}}}" in action
    assert "default: '**/outtakes/**'" in action
    assert "default: '**/outtakes/**'" in workflow
    assert otd.DEFAULT_OUTTAKES == "**/outtakes/**"
    assert action.count("default: '15'") == 2
    assert otd.DEFAULT_MIN_WORDS == 15 and otd.DEFAULT_MIN_RUN == 15
    assert "default: '0.6'" in action
    assert "Morrison-Lab/gha/check-outtakes-duplicates@v3" in workflow
