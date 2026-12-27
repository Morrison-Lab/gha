"""Tests for check-source-credits (gha#2359)."""
import importlib.util
import os
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "check-source-credits.py")
_spec = importlib.util.spec_from_file_location("csrc", SCRIPT)
csrc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(csrc)

CS103 = "https://web.stanford.edu/class/archive/cs/cs103/cs103.1272/syllabus"
BODY_64 = (f"Stanford CS103's [Fall 2026 syllabus]({CS103}) tells students what "
           "its graders check in a proof.\nThis adds a short list of the same kind.")
PAGE = "## What I Look for in a Proof\n\nEach step is annotated.\n"
CREDIT = ("\n::: {.callout-note collapse=\"true\"}\n#### Source\n\n"
          "Adapted from Stanford CS103's [How We Grade](https://web.stanford.edu/class/cs103/).\n:::\n")


def run(tmp_path, monkeypatch, after, body="", message="change", extra=None,
        before=None):
    """Commit ``before`` then ``after`` (dict path -> text) and run main()."""
    def git(*args):
        subprocess.run(["git", *args], cwd=tmp_path, check=True,
                       capture_output=True, text=True)
    git("init", "-q", "-b", "main")
    git("config", "user.email", "t@example.com")  # phi-allow
    git("config", "user.name", "t")
    for path, text in (before or {"index.qmd": "# Home\n"}).items():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(text, encoding="utf-8")
    git("add", "-A")
    git("commit", "-qm", "base")
    for path, text in after.items():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(text, encoding="utf-8")
    git("add", "-A")
    git("commit", "-qm", message)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CSRC_BASE_REF", "HEAD~1")
    monkeypatch.setenv("CSRC_PR_BODY", body)
    monkeypatch.setenv("CSRC_REPOSITORY", "Morrison-Lab/csci201")
    for key, val in (extra or {}).items():
        monkeypatch.setenv(key, val)
    return csrc.main()


# -- The trigger case (csci201#64) ---------------------------------------------

def test_url_in_body_with_uncredited_page_fails(tmp_path, monkeypatch):
    assert run(tmp_path, monkeypatch, {"syllabus.qmd": PAGE}, body=BODY_64) == 1


def test_url_in_body_with_credited_page_passes(tmp_path, monkeypatch):
    assert run(tmp_path, monkeypatch, {"syllabus.qmd": PAGE + CREDIT},
               body=BODY_64) == 0


def test_course_code_in_url_path_credits(tmp_path, monkeypatch):
    page = PAGE + "\nThe idea follows CS103 at Stanford.\n"
    assert run(tmp_path, monkeypatch, {"syllabus.qmd": page}, body=BODY_64) == 0


def test_warn_only(tmp_path, monkeypatch):
    assert run(tmp_path, monkeypatch, {"syllabus.qmd": PAGE}, body=BODY_64,
               extra={"CSRC_FAIL": "false"}) == 0


def test_marker_opts_out(tmp_path, monkeypatch):
    body = BODY_64 + "\n\nsource-credit-ok: the link is background reading"
    assert run(tmp_path, monkeypatch, {"syllabus.qmd": PAGE}, body=body) == 0


# -- Credit phrases ------------------------------------------------------------

def test_credit_phrase_in_commit_message_fails(tmp_path, monkeypatch):
    msg = "Add proof standards\n\nAdapted from John Martin's syllabus."
    assert run(tmp_path, monkeypatch, {"syllabus.qmd": PAGE}, message=msg) == 1


def test_credit_phrase_with_name_on_page_passes(tmp_path, monkeypatch):
    msg = "Add proof standards\n\nAdapted from John Martin's syllabus."
    page = PAGE + "\nSource: adapted from John Martin's syllabus.\n"
    assert run(tmp_path, monkeypatch, {"syllabus.qmd": page}, message=msg) == 0


def test_commit_messages_can_be_skipped(tmp_path, monkeypatch):
    msg = "Adapted from John Martin's syllabus."
    assert run(tmp_path, monkeypatch, {"syllabus.qmd": PAGE}, message=msg,
               extra={"CSRC_COMMITS": "false"}) == 0


def test_phrase_without_a_name_is_no_source(tmp_path, monkeypatch):
    body = "Reworded based on the review. Inspired by a question in class."
    assert run(tmp_path, monkeypatch, {"syllabus.qmd": PAGE}, body=body) == 0


def test_group_names_are_never_sources(tmp_path, monkeypatch):
    body = "Based on Ezra's request, adapted from Morrison-Lab/mcs."
    assert run(tmp_path, monkeypatch, {"syllabus.qmd": PAGE}, body=body) == 0


def test_bib_entry_with_doi_credits(tmp_path, monkeypatch):
    body = "The pages follow [the book](https://doi.org/10.1007/978-1-4842-9487-1)."
    bib = "@book{mailund2023,\n  doi = {10.1007/978-1-4842-9487-1}\n}\n"
    assert run(tmp_path, monkeypatch, {"a.qmd": "See @mailund2023.\n"}, body=body,
               before={"index.qmd": "# Home\n", "references.bib": bib}) == 0


def test_link_to_a_part_of_a_page_is_credited_by_the_page(tmp_path, monkeypatch):
    # From mds#1020: the body links a section, the bibliography holds the page.
    article = "https://en.wikipedia.org/wiki/Convex_function"
    bib = f"@misc{{wikipedia_convex_function,\n  url = {{{article}}}\n}}\n"
    page = PAGE + "\nSome texts say convex down [@wikipedia_convex_function].\n"
    before = {"index.qmd": "# Home\n", "references.bib": bib}
    body = f"Other texts say convex down ([Wikipedia]({article}#Definition))."
    assert run(tmp_path, monkeypatch, {"p.qmd": page}, body=body, before=before) == 0


def test_link_to_a_part_of_an_uncredited_page_fails(tmp_path, monkeypatch):
    body = "See [Wikipedia](https://en.wikipedia.org/wiki/Convex_function#Definition)."
    assert run(tmp_path, monkeypatch, {"p.qmd": PAGE}, body=body) == 1


# -- What is not a source ------------------------------------------------------

def test_commit_ids_after_a_credit_phrase_are_not_sources(tmp_path, monkeypatch):
    # From lds#4301.
    body = "This PR is now based on main (88f837b merged in)."
    assert run(tmp_path, monkeypatch, {"p.qmd": PAGE}, body=body) == 0


def test_a_course_code_is_not_a_commit_id():
    assert csrc.distinctive("CS103", set())
    assert csrc.distinctive("cs229", set())
    assert not csrc.distinctive("e74732b", set())


def test_own_and_tool_hosts_are_ignored(tmp_path, monkeypatch):
    body = ("[PR 12](https://github.com/Morrison-Lab/csci201/pull/12) and "
            "[preview](https://morrison-lab.github.io/csci201/pr-preview/pr-12/)\n"
            "https://claude.ai/code/session_01ABC")
    assert run(tmp_path, monkeypatch, {"a.qmd": PAGE}, body=body) == 0


def test_own_works_config_urls_are_ignored(tmp_path, monkeypatch):
    body = "See https://ucd-serg.github.io/lab-manual/ for the rule."
    cfg = "urls:\n  - ucd-serg.github.io/lab-manual\n"
    assert run(tmp_path, monkeypatch, {"a.qmd": PAGE}, body=body,
               before={"index.qmd": "x\n", ".github/own-works.yml": cfg}) == 0


def test_urls_in_comments_and_code_are_ignored(tmp_path, monkeypatch):
    body = ("<!-- https://example.org/hidden -->\n"
            "Run `curl https://example.org/api` first.\n"
            "```\nhttps://example.org/fenced\n```\n")
    assert run(tmp_path, monkeypatch, {"a.qmd": PAGE}, body=body) == 0


def test_no_content_change_passes(tmp_path, monkeypatch):
    assert run(tmp_path, monkeypatch, {"tools/x.py": "print(1)\n"},
               body=BODY_64) == 0


def test_agent_docs_are_not_pages(tmp_path, monkeypatch):
    assert run(tmp_path, monkeypatch, {"CLAUDE.md": "New rule.\n"},
               body=BODY_64) == 0


def test_no_base_ref_skips(tmp_path, monkeypatch):
    assert run(tmp_path, monkeypatch, {"a.qmd": PAGE}, body=BODY_64,
               extra={"CSRC_BASE_REF": ""}) == 0


# -- Units ---------------------------------------------------------------------

def test_url_source_keys():
    src = csrc.url_source(CS103 + ").", [], "body", "")
    assert {"stanford.edu"} <= set(src.phrases)
    assert src.words == ("cs103",)


def test_two_part_suffix_domain():
    src = csrc.url_source("https://www.cs.ox.ac.uk/notes", [], "body", "")
    assert {"ox.ac.uk"} <= set(src.phrases)


def test_ignore_prefix_needs_a_path_boundary():
    ignore = csrc._prefixes(["github.com/Morrison-Lab"])
    assert csrc.url_source("https://github.com/Morrison-Lab/mcs", ignore, "b", "") is None
    assert csrc.url_source("https://github.com/Morrison-Labs/x", ignore, "b", "") is not None


def test_shared_host_domain_alone_does_not_credit():
    src = csrc.url_source("https://github.com/foo/bar/blob/main/x.md", [], "b", "")
    assert not csrc.credited(src, "see https://github.com/other/thing")
    assert csrc.credited(src, "adapted from https://github.com/foo/bar.")


def test_subdomain_host_needs_the_full_host():
    src = csrc.url_source("https://someone.github.io/notes/ch1", [], "b", "")
    assert not csrc.credited(src, "see https://other.github.io/")
    assert csrc.credited(src, "from someone.github.io/notes")


def test_host_match_needs_a_boundary():
    src = csrc.url_source("https://stanford.edu/x", [], "b", "")
    assert not csrc.credited(src, "notstanford.edu")
    assert csrc.credited(src, "web.stanford.edu")


def test_ip_host_is_no_source():
    assert csrc.url_source("https://10.0.0.1/a", [], "b", "") is None


def test_balanced_parentheses_stay_in_the_url():
    found = csrc.sources_in(
        "From [Foo](https://en.wikipedia.org/wiki/Foo_(bar)).", "b", [], set())
    assert found[0].label == "https://en.wikipedia.org/wiki/Foo_(bar)"


def test_credit_phrase_ending_its_line_reads_the_next():
    found = csrc.sources_in("Adapted from:\n- Stanford CS103\n", "b", [], set())
    assert [s.label for s in found] == ["Stanford CS103"]


def test_document_parts_are_not_sources():
    assert csrc.sources_in("Based on Section 2 of the Canvas export.", "b",
                           [], set()) == []


def test_marker_inside_code_does_not_opt_out(tmp_path, monkeypatch):
    body = BODY_64 + "\n\nAdd `source-credit-ok: reason` when needed."
    assert run(tmp_path, monkeypatch, {"syllabus.qmd": PAGE}, body=body) == 1


def test_marker_in_a_comment_opts_out(tmp_path, monkeypatch):
    body = BODY_64 + "\n\n<!-- source-credit-ok: background reading -->"
    assert run(tmp_path, monkeypatch, {"syllabus.qmd": PAGE}, body=body) == 0


def test_named_words_drop_possessives_and_common_words():
    assert csrc.named_words("the CS103 course's How We Grade", set()) == [
        "CS103", "Grade"]
    assert csrc.named_words("Martin's syllabus", set()) == ["Martin"]
