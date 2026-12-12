"""Unit tests for check-duplicate-definitions.

Covers name extraction (title, aliases, bold terms, math-bearing names),
normalization, each finding kind (same id in another file, same name in this
repository, same id or name on a blocking or warning site), the exemption
comment, results compared only with results, prefixes compared by id only, diff scoping (an untouched
duplicate is not reflagged), the skip-not-fallback guard, an unreadable site
index, and the defaults the action, the reusable workflow and the script
must agree on.

The script's name has a hyphen, so load it by path.
"""

import importlib.util
import json
import subprocess
from pathlib import Path

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_duplicate_definitions", _DIR / "check-duplicate-definitions.py"
)
assert _spec is not None and _spec.loader is not None
cdd = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cdd)

PREFIXES = set(cdd.DEFAULT_PREFIXES.split())

RISK = (
    "::: {#def-risk}\n"
    "## Risk (expected loss, true risk)\n"
    "\n"
    "The **risk** of a prediction rule is its expected loss.\n"
    ":::\n"
)


def divs_of(text: str, path: str = "a.qmd"):
    return cdd.scan_divs(path, text.split("\n"), PREFIXES)


# -- names --------------------------------------------------------------------

def test_title_aliases_and_bold_terms_are_names():
    (div,) = divs_of(RISK)
    assert div.ident == "def-risk"
    assert div.names == ("risk", "expected loss", "true risk")


def test_normalize_drops_plurals_markup_and_case():
    assert cdd.normalize("**Training Sets**") == "training set"
    assert cdd.normalize("[Folds](#def-folds)") == "fold"
    assert cdd.normalize("Cook's distance") == "cook distance"


def test_normalize_keeps_words_that_are_not_plurals():
    assert cdd.normalize("bias") == "bias"
    assert cdd.normalize("basis") == "basis"
    assert cdd.normalize("class") == "class"


def test_a_name_with_math_is_skipped():
    text = (
        "::: {#def-lasso}\n"
        "## Lasso ($\\ell_1$ regularization)\n"
        "\n"
        "The **lasso** penalizes the absolute coefficients.\n"
        ":::\n"
    )
    (div,) = divs_of(text)
    assert "regularization" not in div.names
    assert "lasso" in div.names


def test_result_title_is_kept_whole():
    text = (
        "::: {#thm-a}\n"
        "## The noise has mean zero, given the input\n"
        ":::\n"
    )
    (div,) = divs_of(text)
    assert div.names == ("the noise has mean zero given the input",)


def test_title_attribute_is_read():
    text = '::: {#def-odds title="Odds"}\nThe ratio.\n:::\n'
    (div,) = divs_of(text)
    assert div.names == ("odd",)


def test_divs_in_code_and_comments_are_ignored():
    text = "```\n::: {#def-risk}\n## Risk\n:::\n```\n<!--\n" + RISK + "-->\n"
    assert divs_of(text) == []


def test_other_prefixes_are_ignored():
    assert divs_of("::: {#exm-risk}\n## Risk\n:::\n") == []


# -- local findings -------------------------------------------------------------

def test_same_id_in_another_file_is_flagged():
    a = divs_of(RISK, "a.qmd")
    b = divs_of(RISK, "b.qmd")
    found = cdd.local_findings(a[0], a + b)
    assert len(found) == 1
    assert "b.qmd:1" in found[0].message


def test_same_name_under_another_id_is_flagged():
    a = divs_of(RISK, "a.qmd")
    other = divs_of("::: {#def-loss-risk}\n## Expected loss\n:::\n", "b.qmd")
    found = cdd.local_findings(a[0], a + other)
    assert len(found) == 1
    assert '"expected loss"' in found[0].message


def test_definition_and_result_with_one_name_are_not_compared():
    a = divs_of(RISK, "a.qmd")
    other = divs_of("::: {#thm-risk-thing}\n## Risk\n:::\n", "b.qmd")
    assert cdd.local_findings(a[0], a + other) == []


def test_exempt_div_is_marked():
    text = RISK[:-4] + "<!-- local-definition-ok: risk of a node -->\n:::\n"
    (div,) = divs_of(text)
    assert div.exempt


def test_exempt_comment_needs_a_reason():
    text = RISK[:-4] + "<!-- local-definition-ok: -->\n:::\n"
    (div,) = divs_of(text)
    assert not div.exempt


# -- site findings --------------------------------------------------------------

INDEX = {
    "version": 2,
    "ids": {"def-loss": "loss-risk.html", "def-expected-loss": "loss-risk.html",
            "fig-x": "a.html"},
    "xrefs": {
        "def-expected-loss": {"page": "loss-risk.html", "number": "3",
                              "title": "Risk (expected loss)"},
        "def-loss": {"page": "loss-risk.html", "number": "2",
                     "title": "Loss function"},
        "thm-risk": {"page": "loss-risk.html", "number": "1",
                     "title": "Risk"},
    },
}


def test_index_entries_keep_only_definitions_and_results():
    entries = cdd.parse_index("pds", INDEX, PREFIXES)
    assert {e.ident for e in entries} == {"def-loss", "def-expected-loss", "thm-risk"}


def test_site_name_match_blocks():
    (div,) = divs_of(RISK)
    entries = cdd.parse_index("pds", INDEX, PREFIXES)
    found = cdd.site_findings(div, entries, True, cdd.DEFAULT_INDEX_URL)
    assert [f.severity for f in found] == ["error"]
    assert "https://morrison-lab.github.io/pds/loss-risk.html#def-expected-loss" in found[0].message


def test_warn_site_match_warns():
    (div,) = divs_of(RISK)
    entries = cdd.parse_index("lds", INDEX, PREFIXES)
    found = cdd.site_findings(div, entries, False, cdd.DEFAULT_INDEX_URL)
    assert [f.severity for f in found] == ["warning"]


def test_site_id_match_blocks_even_with_another_title():
    text = "::: {#def-loss}\n## Cost\n:::\n"
    (div,) = divs_of(text)
    entries = cdd.parse_index("pds", INDEX, PREFIXES)
    found = cdd.site_findings(div, entries, True, cdd.DEFAULT_INDEX_URL)
    assert len(found) == 1 and "the id #def-loss" in found[0].message


# -- id-only prefixes (Morrison-Lab/mcs#235) ------------------------------------

READING = "::: {#rem-%s-further-reading}\n## Further reading\n:::\n"


def test_id_only_prefix_skips_name_matches():
    a = cdd.scan_divs("a.qmd", (READING % "sets").split("\n"), {"rem"})
    b = cdd.scan_divs("b.qmd", (READING % "logic").split("\n"), {"rem"})
    assert cdd.local_findings(a[0], a + b) != []
    assert cdd.local_findings(a[0], a + b, {"rem"}) == []


def test_id_only_prefix_still_flags_same_id():
    text = "::: {#exm-tuple}\n## A tuple\n:::\n"
    a = cdd.scan_divs("a.qmd", text.split("\n"), {"exm"})
    b = cdd.scan_divs("b.qmd", text.split("\n"), {"exm"})
    found = cdd.local_findings(a[0], a + b, {"exm"})
    assert len(found) == 1 and "b.qmd:1" in found[0].message


def test_id_only_site_entry_matches_by_id_only():
    index = {"version": 2, "ids": {}, "xrefs": {
        "exm-tuple": {"page": "sets.html", "number": "1", "title": "A tuple"},
        "exm-pair": {"page": "sets.html", "number": "2", "title": "Further reading"},
    }}
    (div,) = cdd.scan_divs("a.qmd", (READING % "sets").split("\n"), {"rem"})
    entries = cdd.parse_index("mcs", index, {"exm", "rem"})
    assert cdd.site_findings(div, entries, True, cdd.DEFAULT_INDEX_URL, {"exm", "rem"}) == []
    text = "::: {#exm-tuple}\n## Another title\n:::\n"
    (div,) = cdd.scan_divs("a.qmd", text.split("\n"), {"exm"})
    found = cdd.site_findings(div, entries, True, cdd.DEFAULT_INDEX_URL, {"exm", "rem"})
    assert len(found) == 1 and "the id #exm-tuple" in found[0].message


# -- run_check over a git repository ---------------------------------------------

def _git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def _repo(tmp_path, monkeypatch):
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "config", "user.email", "t@example.com")  # phi-allow: synthetic test address
    _git(tmp_path, "config", "user.name", "t")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _run(base, whole=False, sites=(), warn=(), files=None, id_prefixes=()):
    return cdd.run_check(base, ["*.qmd"], [], whole, PREFIXES, list(sites),
                         list(warn), cdd.DEFAULT_INDEX_URL, files or {},
                         set(id_prefixes))


def test_only_touched_duplicates_are_reported(tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    (repo / "a.qmd").write_text(RISK)
    (repo / "b.qmd").write_text(RISK)
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "base")
    (repo / "c.qmd").write_text("::: {#def-other}\n## Other\n:::\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "head")
    report = _run("HEAD^1")
    assert not report.skipped
    assert report.findings == []
    assert report.touched == 1


def test_added_duplicate_is_reported(tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    (repo / "a.qmd").write_text(RISK)
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "base")
    (repo / "b.qmd").write_text(RISK.replace("def-risk", "def-risk-2"))
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "head")
    report = _run("HEAD^1")
    assert [f.path for f in report.findings] == ["b.qmd"]


def test_site_index_from_file(tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    index = tmp_path / "index.json"
    index.write_text(json.dumps(INDEX))
    (repo / "a.qmd").write_text(RISK)
    _git(repo, "add", "a.qmd")
    _git(repo, "commit", "-qm", "base")
    report = _run("", whole=True, sites=["pds"], files={"pds": str(index)})
    assert [f.severity for f in report.findings] == ["error"]


def test_unreadable_index_warns_and_continues(tmp_path, monkeypatch, capsys):
    repo = _repo(tmp_path, monkeypatch)
    (repo / "a.qmd").write_text(RISK)
    _git(repo, "add", "a.qmd")
    _git(repo, "commit", "-qm", "base")
    report = _run("", whole=True, sites=["pds"],
                  files={"pds": str(tmp_path / "missing.json")})
    assert report.findings == []
    assert "::warning::" in capsys.readouterr().out


def test_id_prefixes_add_divs_compared_by_id(tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    (repo / "a.qmd").write_text(READING % "sets" + "\n::: {#exm-tuple}\n## T\n:::\n")
    (repo / "b.qmd").write_text(READING % "logic" + "\n::: {#exm-tuple}\n## U\n:::\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "base")
    assert _run("", whole=True).findings == []
    report = _run("", whole=True, id_prefixes=("exm", "rem"))
    assert sorted(f.path for f in report.findings) == ["a.qmd", "b.qmd"]
    assert all("#exm-tuple is also defined" in f.message for f in report.findings)


def test_no_base_ref_skips(tmp_path, monkeypatch):
    _repo(tmp_path, monkeypatch)
    assert _run("").skipped


def test_main_exit_codes(tmp_path, monkeypatch):
    repo = _repo(tmp_path, monkeypatch)
    (repo / "a.qmd").write_text(RISK)
    (repo / "b.qmd").write_text(RISK)
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "base")
    monkeypatch.setenv("CDD_WHOLE_TREE", "true")
    assert cdd.main() == 1
    monkeypatch.setenv("CDD_FAIL", "false")
    assert cdd.main() == 0


# -- defaults agree across action, workflow and script ----------------------

def test_defaults_agree():
    action = (_DIR / "action.yml").read_text()
    workflow = (_DIR.parent / ".github/workflows/check-duplicate-definitions.yml").read_text()
    assert cdd._DEFAULT_FAIL is True
    assert "CDD_FAIL: ${{ inputs.fail }}" in action
    assert "default: 'true'" in action
    assert "default: true" in workflow
    assert "Morrison-Lab/gha/check-duplicate-definitions@v3" in workflow
    assert f"default: '{cdd.DEFAULT_PREFIXES}'" in action
    assert "CDD_ID_PREFIXES: ${{ inputs.id-prefixes }}" in action
    assert "id-prefixes: ${{ inputs.id-prefixes }}" in workflow
