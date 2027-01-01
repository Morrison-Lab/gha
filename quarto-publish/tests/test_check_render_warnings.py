"""check-render-warnings.py: find each warning in a Quarto render log.

The forms come from a real log (Morrison-Lab/mcs run 48005029436), where R's
`Warning message:` and Pandoc's `[WARNING]` passed the old grep unseen.
"""

import importlib.util
import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "quarto-publish" / "check-render-warnings.py"
spec = importlib.util.spec_from_file_location("check_render_warnings", SCRIPT)
crw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(crw)

ESC = "\x1b"
R_WARNING = (
    f"{ESC}[31mWarning message:\n"
    "The downlit and xml2 packages are required for code linking \n"
    f"{ESC}[39m{ESC}[1m{ESC}[34m\n"
    f"[ 2/31] chapters/calendar.qmd{ESC}[39m{ESC}[22m\n"
)
PANDOC_WARNING = (
    "[WARNING] Could not convert TeX math \\vx, rendering as TeX:\n"
    "  \\vx\n"
    "  ^\n"
    "  unexpected control sequence \\smash\n"
    "[ 3/31] chapters/sets.qmd\n"
)


def run(tmp_path, log, **env):
    path = tmp_path / "render.log"
    path.write_text(log, encoding="utf-8")
    full_env = {k: v for k, v in os.environ.items() if k != "GITHUB_STEP_SUMMARY"}
    full_env.update(env)
    return subprocess.run([sys.executable, str(SCRIPT), str(path)], env=full_env,
                          capture_output=True, text=True)


def test_r_warning_takes_its_text_from_the_next_line():
    assert crw.find_warnings(R_WARNING.splitlines(True)) == [
        "Warning message:\nThe downlit and xml2 packages are required for code linking"
    ]


def test_pandoc_warning_keeps_its_indented_detail_and_stops_at_progress():
    (record,) = crw.find_warnings(PANDOC_WARNING.splitlines(True))
    assert record.startswith("[WARNING] Could not convert TeX math")
    assert "unexpected control sequence" in record
    assert "chapters/sets.qmd" not in record


def test_quarto_and_r_inline_forms_are_records():
    log = ("WARN (filters) Unable to resolve crossref @fig-x\n"
           "WARNING: something\n"
           "Warning in f(x) : NAs introduced\n"
           "Warning: deprecated\n")
    assert len(crw.find_warnings(log.splitlines(True))) == 4


def test_ordinary_lines_are_not_warnings():
    log = ("[ 1/3] warnings.qmd\n"
           "Output created: _site/index.html\n"
           "::warning::Cached Quarto install failed\n"
           "a page about warnings: none here\n"
           "WARNINGS.md copied\n"
           "WARNING.md copied\n"
           "WARN-ish\n")
    assert crw.find_warnings(log.splitlines(True)) == []


def test_a_warning_fails_by_default_and_annotates(tmp_path):
    result = run(tmp_path, R_WARNING, FAIL_ON_WARN="", ALLOW_PATTERNS="")
    assert result.returncode == 1, result.stdout
    assert "::error title=Quarto render warning::Warning message:%0AThe downlit" in result.stdout


def test_off_still_annotates_but_passes(tmp_path):
    result = run(tmp_path, R_WARNING, FAIL_ON_WARN="false")
    assert result.returncode == 0
    assert "::warning title=Quarto render warning::" in result.stdout


def test_allowlist_matches_the_continuation_text(tmp_path):
    allow = "# benign on this runner\ndownlit and xml2 packages\n"
    result = run(tmp_path, R_WARNING + PANDOC_WARNING, FAIL_ON_WARN="true", ALLOW_PATTERNS=allow)
    assert result.returncode == 1
    assert "downlit" not in result.stdout.split("not covered")[1]
    allow += r"Could not convert TeX math"
    result = run(tmp_path, R_WARNING + PANDOC_WARNING, FAIL_ON_WARN="true", ALLOW_PATTERNS=allow)
    assert result.returncode == 0, result.stdout
    assert "were allowed" in result.stdout
    assert "::" not in result.stdout


def test_repeats_are_one_annotation_with_a_count(tmp_path):
    result = run(tmp_path, R_WARNING * 3, FAIL_ON_WARN="true")
    assert result.stdout.count("::error title=Quarto render warning") == 1
    assert "(3x)" in result.stdout


def test_an_invalid_pattern_is_an_error(tmp_path):
    result = run(tmp_path, R_WARNING, ALLOW_PATTERNS="(")
    assert result.returncode == 2


def test_a_missing_log_passes(tmp_path):
    result = subprocess.run([sys.executable, str(SCRIPT), str(tmp_path / "none.log")],
                            capture_output=True, text=True)
    assert result.returncode == 0


def test_summary_lists_each_warning(tmp_path):
    summary = tmp_path / "summary.md"
    run(tmp_path, R_WARNING, FAIL_ON_WARN="true", GITHUB_STEP_SUMMARY=str(summary))
    assert "downlit and xml2" in summary.read_text(encoding="utf-8")


OJS_WARNING = "WARN: OJS block count mismatch. Line number reporting is likely to be wrong\n"


def test_the_ojs_line_number_warning_is_allowed_on_every_site(tmp_path):
    """gha#3409: no site can remove it, and the chunk still renders."""
    result = run(tmp_path, OJS_WARNING * 2)
    assert result.returncode == 0
    assert "::" not in result.stdout
    assert "(2x) WARN: OJS block count mismatch" in result.stdout


def test_the_site_patterns_still_apply_beside_the_shared_ones(tmp_path):
    result = run(tmp_path, OJS_WARNING + "WARN: known here\n", ALLOW_PATTERNS="known here")
    assert result.returncode == 0


def test_another_ojs_warning_still_fails(tmp_path):
    result = run(tmp_path, OJS_WARNING + "WARN: OJS cell could not be parsed\n")
    assert result.returncode == 1
    assert "::error title=Quarto render warning::WARN: OJS cell could not be parsed" in result.stdout
    assert "::WARN: OJS block count" not in result.stdout
