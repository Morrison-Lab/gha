"""Tests for check-removed-content (gha#1791)."""
import importlib.util
import os
import subprocess

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "check-removed-content.py")
_spec = importlib.util.spec_from_file_location("rco", SCRIPT)
rco = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rco)

SENT = "The estimator is unbiased when the errors have mean zero given the design."


def run(tmp_path, monkeypatch, before, after, body="", extra=None):
    """Commit ``before`` then ``after`` (dict path -> text; None deletes) and run main()."""
    def git(*args):
        subprocess.run(["git", *args], cwd=tmp_path, check=True,
                       capture_output=True, text=True)
    git("init", "-q", "-b", "main")
    git("config", "user.email", "t@example.com")  # phi-allow
    git("config", "user.name", "t")
    for path, text in before.items():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(text, encoding="utf-8")
    git("add", "-A")
    git("commit", "-qm", "base")
    for path, text in after.items():
        if text is None:
            (tmp_path / path).unlink()
        else:
            (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / path).write_text(text, encoding="utf-8")
    git("add", "-A")
    git("commit", "-qm", "change")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("RCO_BASE_REF", "HEAD~1")
    monkeypatch.setenv("RCO_PR_BODY", body)
    # With a token set, current_body() fetches the running PR's own body
    # instead of ``body`` (gha#2822), so a case must never see one.
    monkeypatch.delenv("PR_BODY_TOKEN", raising=False)
    for key, val in (extra or {}).items():
        monkeypatch.setenv(key, val)
    return rco.main()


def test_deleted_sentence_fails(tmp_path, monkeypatch):
    assert run(tmp_path, monkeypatch, {"a.qmd": SENT + "\n\nKeep this other sentence here.\n"},
               {"a.qmd": "Keep this other sentence here.\n"}) == 1


def test_moved_sentence_passes(tmp_path, monkeypatch):
    assert run(tmp_path, monkeypatch, {"a.qmd": SENT + "\n", "b.qmd": "x\n"},
               {"a.qmd": "", "b.qmd": "x\n\n" + SENT + "\n"}) == 0


def test_link_repoints_beside_inline_math_pass(tmp_path, monkeypatch):
    # Joined with spaces, the "$" ending one added line paired with the "$"
    # opening the next as one inline math span, blanking the words between.
    # Here each file's one changed line holds one "$" (R inline code), so the
    # pool of added lines read b.qmd's sentence as math.
    before = {
        "a.qmd": "The [intercept](https://x.org/p.html#def-i) is `r py$b0` here.\n",
        "b.qmd": "So the [residual](https://x.org/p.html#def-r) is left over at the origin.\n",
        "c.qmd": "The [slope](https://x.org/p.html#def-s) is `r py$b1` here.\n",
    }
    after = {k: v.replace("https://x.org/p.html", "") for k, v in before.items()}
    assert run(tmp_path, monkeypatch, before, after) == 0


def test_prose_moved_after_a_code_chunk_passes(tmp_path, monkeypatch):
    # The added pool holds code, and an R "<-" paired with the next ">" on a
    # later line, blanking the moved sentence between them (gha#2525).
    text = ("```{r}\nfit <- lm(y ~ x)\n```\n\n" + SENT
            + "\n\n> A quoted remark follows the sentence in this file.\n")
    assert run(tmp_path, monkeypatch, {"a.qmd": text},
               {"a.qmd": "{{< include b.qmd >}}\n", "b.qmd": "New first line.\n" + text}) == 0


def test_reflow_around_comparisons_and_tags_passes(tmp_path, monkeypatch):
    before = ("The rule holds when n < 5 for the first group of patients\n"
              "and when n > 10 for the second group of patients.\n\n"
              'A <span class="wide"\nid="a">marked phrase</span> sits in this other sentence.\n')
    paras = [p.replace("\n", " ").strip() for p in before.split("\n\n")]
    assert run(tmp_path, monkeypatch, {"a.qmd": before},
               {"a.qmd": "\n\n".join(paras) + "\n"}) == 0


def test_prose_moved_between_unpaired_braces_passes(tmp_path, monkeypatch):
    text = "```r\nf <- function() {\n```\n\n" + SENT + "\n\n```r\n}\n```\n"
    assert run(tmp_path, monkeypatch, {"a.qmd": text},
               {"a.qmd": "x\n", "b.qmd": "New first line.\n" + text}) == 0


def test_reflow_passes(tmp_path, monkeypatch):
    assert run(tmp_path, monkeypatch, {"a.qmd": SENT + "\n"},
               {"a.qmd": "The estimator is unbiased\nwhen the errors have mean zero\ngiven the design.\n"}) == 0


def test_light_rewording_passes(tmp_path, monkeypatch):
    assert run(tmp_path, monkeypatch, {"a.qmd": SENT + "\n"},
               {"a.qmd": "The estimator is unbiased if the errors have mean zero given the design.\n"}) == 0


def test_body_marker_exempts(tmp_path, monkeypatch):
    assert run(tmp_path, monkeypatch, {"a.qmd": SENT + "\n"}, {"a.qmd": "\n"},
               body="removed-content-ok: duplicate of the definition") == 0


def test_added_line_marker_exempts(tmp_path, monkeypatch):
    assert run(tmp_path, monkeypatch, {"a.qmd": SENT + "\n"},
               {"a.qmd": "<!-- removed-content-ok: duplicate -->\n"}) == 0


def test_deleted_file_named_in_body_exempt(tmp_path, monkeypatch):
    assert run(tmp_path, monkeypatch, {"old.qmd": SENT + "\n"}, {"old.qmd": None},
               body="Replaced old.qmd by the new page") == 0


def test_deleted_quoted_file_named_in_body_exempt(tmp_path, monkeypatch):
    # git quotes this name in the diff header; read unquoted, the body names it (gha#1923).
    assert run(tmp_path, monkeypatch, {'q"a.qmd': SENT + "\n"}, {'q"a.qmd': None},
               body='Replaced q"a.qmd by the new page') == 0


def test_quoted_file_finding_names_the_file_as_written(tmp_path, monkeypatch, capsys):
    assert run(tmp_path, monkeypatch, {'q"a.qmd': SENT + "\nKept.\n"},
               {'q"a.qmd': "Kept.\n"}) == 1
    assert 'file=q"a.qmd,line=1::' in capsys.readouterr().out


def test_deleted_file_unnamed_fails(tmp_path, monkeypatch):
    assert run(tmp_path, monkeypatch, {"old.qmd": SENT + "\n"}, {"old.qmd": None}) == 1


def test_non_prose_ignored(tmp_path, monkeypatch):
    before = "## A heading with many words in it\n\n```r\nx <- 1 + 2 + 3 + 4 + 5\n```\n\n$$a = b + c + d + e + f$$\n"
    assert run(tmp_path, monkeypatch, {"a.qmd": before}, {"a.qmd": "\n"}) == 0


def test_short_sentence_ignored(tmp_path, monkeypatch):
    assert run(tmp_path, monkeypatch, {"a.qmd": "Too short here.\n"}, {"a.qmd": "\n"}) == 0


def test_fail_false_warns(tmp_path, monkeypatch, capsys):
    code = run(tmp_path, monkeypatch, {"a.qmd": SENT + "\n"}, {"a.qmd": "\n"},
               extra={"RCO_FAIL": "false"})
    assert code == 0 and "::warning file=a.qmd,line=1" in capsys.readouterr().out


def test_no_base_ref_skips(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("RCO_BASE_REF", raising=False)
    assert rco.main() == 0


def test_normalize_drops_markup_and_math():
    assert rco.normalize("The **mean** $\\mu$ of [a link](http://x.y) is `x`.") == [
        "the", "mean", "of", "a", "link", "is", "x"]


def test_removed_code_and_front_matter_words_ignored(tmp_path, monkeypatch):
    before = ("---\ndescription: fit the model to the simulated data and plot it\n---\n\n"
              "```r\n# fit the model to the simulated data and plot the residuals\nx <- 1\n```\n")
    assert run(tmp_path, monkeypatch, {"a.qmd": before}, {"a.qmd": "\n"}) == 0


def test_removed_line_starting_with_dashes_is_content():
    diff = "--- a/a.qmd\n+++ b/a.qmd\n@@ -1,2 +1,1 @@\n-- not a header line\n-" + SENT + "\n+x\n"
    removed, _, _ = rco.parse_diff(diff)
    assert len(removed) == 2


def test_deleted_file_name_needs_whole_word():
    assert not rco.exempt_deleted("data.qmd", "Replaced a.qmd by the new page")
    assert rco.exempt_deleted("data.qmd", "Replaced data.qmd by the new page")


def test_prose_mentioning_marker_does_not_exempt(tmp_path, monkeypatch):
    assert run(tmp_path, monkeypatch, {"a.qmd": SENT + "\n"},
               {"a.qmd": "Write removed-content-ok: reason in the PR body.\n"}) == 1


LINKED = "The estimator is [unbiased](bias.qmd#def-unbiased) when the errors have mean zero, by @thm-gauss."
UNLINKED = "The estimator is unbiased when the errors have mean zero, by @thm-gauss."


def ids(before, after):
    removed = [rco.Removed("a.qmd", n, line) for n, line in enumerate(before.split("\n"), 1)]
    added = after.split("\n")
    gone = rco.targets([r.text for r in removed]) - rco.targets(added)
    return [f[3] for f in rco.dropped_crossrefs(removed, added, gone, 0.6, 5)]


def test_a_dropped_link_is_named():
    assert ids(LINKED, UNLINKED) == ["def-unbiased"]
    assert ids(LINKED, LINKED.replace("by @thm-gauss", "by a theorem")) == ["thm-gauss"]


@pytest.mark.parametrize("after", [
    LINKED.replace("when", "if"),
    LINKED.replace("bias.qmd#def-unbiased", "estimation.qmd#def-unbiased"),
    LINKED.replace("[unbiased](bias.qmd#def-unbiased)", "[unbiased](@sds:def-unbiased)"),
    UNLINKED + "\n\nSee [unbiased estimators](bias.qmd#def-unbiased).",
    LINKED.replace("#def-unbiased", "#def-unbiased-estimator"),
    LINKED.replace("@thm-gauss", "@thm-gauss-markov"),
])
def test_a_kept_or_retargeted_link_passes(after):
    assert ids(LINKED, after) == []


@pytest.mark.parametrize("setter", [
    "::: {#def-unbiased}", "#| label: def-unbiased", "```{r def-unbiased}",
    '```{r, label="def-unbiased"}', '<span id="def-unbiased"></span>',
])
def test_a_link_to_an_id_the_change_removes_passes(setter):
    assert ids(LINKED + "\n\n" + setter, UNLINKED) == []


T = "The estimator is unbiased when the errors have mean zero"


@pytest.mark.parametrize("before,after,lost", [
    (f"{T}, by @thm-gauss.", f"{T}.\n<!-- was: by @thm-gauss -->", ["thm-gauss"]),
    (f"{T}, by @thm-gauss.", T.replace("estimator", "[estimator](e.qmd#def-est)") + ".", ["thm-gauss"]),
    (f"- {T} by @thm-gauss", f"- {T} here\n- the variance follows from @thm-var", ["thm-gauss"]),
    (f"{T} given the design, and is [normal on [0,1]](b_(c).qmd#def-u) in large samples.",
     f"{T} given the design, and is normal on [0,1] in large samples.", ["def-u"]),
    (f"{T}, by @eq-cv.", f"{T}, by [the per-pair form](r.html#eq-cv-pair).", []),
    (f"{T}, as in @fig-res.", f"{T}, as in @Fig-res.", []),
    (T.replace("unbiased", "[unbiased](#bias)") + ".", f"{T}.", []),
    (T.replace("unbiased", "[unbiased](https://x.org/Bias#History)") + ".", f"{T}.", []),
    ("Let each entry be a [random](n.qmd#def-random) matrix with full rank.",
     "Let each entry be a [random matrix](v.qmd#def-random-matrix) with full rank.", []),
    (T.replace("unbiased", "[unbiased](a.qmd#def-u)") + " across all of the draws.",
     f"{T}.\nThat holds across all of the draws, so it is [unbiased](b.qmd#def-unbiased).", []),
])
def test_what_counts_as_a_dropped_link(before, after, lost):
    assert ids(before, after) == lost


def test_a_deleted_sentence_is_not_a_dropped_link():
    assert ids(LINKED, "Something else entirely is written on this line now.") == []


@pytest.mark.parametrize("body,extra,code", [
    ("", {}, 1),
    ("dropped-crossref-ok: defined on this page", {}, 0),
    ("dropped-crossref-ok:", {}, 1),
    ("dropped-crossref-ok:\n\n## Summary", {}, 1),
    ("removed-content-ok: old text", {}, 1),
    ("", {"RCO_CROSSREFS": "false"}, 0),
])
def test_main_reports_a_dropped_link(tmp_path, monkeypatch, body, extra, code):
    assert run(tmp_path, monkeypatch, {"a.qmd": LINKED + "\n"}, {"a.qmd": UNLINKED + "\n"},
               body=body, extra=extra) == code


def test_an_added_comment_allows_a_dropped_link(tmp_path, monkeypatch):
    after = "<!-- dropped-crossref-ok: linked in the heading -->\n" + UNLINKED + "\n"
    assert run(tmp_path, monkeypatch, {"a.qmd": LINKED + "\n"}, {"a.qmd": after}) == 0


def test_the_crossrefs_input_reaches_the_script():
    root = os.path.join(HERE, "..")
    action = open(os.path.join(root, "action.yml"), encoding="utf-8").read()
    workflow = open(os.path.join(root, "..", ".github/workflows/check-removed-content.yml"),
                    encoding="utf-8").read()
    assert "RCO_CROSSREFS: ${{ inputs.crossrefs }}" in action
    assert "default: 'true'" in action.split("  crossrefs:")[1]
    assert "crossrefs: ${{ inputs.crossrefs }}" in workflow
    assert "default: true" in workflow.split("  crossrefs:")[1]


LAB = "https://morrison-lab.github.io"
WIKT = "https://en.wiktionary.org/wiki"
# The line of sds's covariate definition before sds#877 and sds#878.
COVARIATE = (f"A **[covariate]({WIKT}/covariate)** $x$ is a variable whose value is used to "
             f"[predict]({LAB}/lds/chapters/course-overview.html#def-predicted-value) "
             f"the [outcome]({LAB}/pds/loss-risk.html#def-outcome) $y$.")
PREDICT = f"{LAB}/lds/chapters/course-overview.html#def-predicted-value"


@pytest.mark.parametrize("body", ["", "dropped-crossref-ok: it broke a loop",
                                  "removed-content-ok: x\n\ndropped-crossref-ok: x\n\ndropped-formula-ok: x"])
def test_a_definition_link_sent_outside_the_lab_fails(tmp_path, monkeypatch, capsys, body):
    # sds#877 pointed "predict" at Wiktionary to end a loop, and its body excused that.
    after = COVARIATE.replace(PREDICT, f"{WIKT}/predict")
    assert run(tmp_path, monkeypatch, {"a.qmd": COVARIATE + "\n"}, {"a.qmd": after + "\n"},
               body=body) == 1
    out = capsys.readouterr().out
    assert out.count("::error") == 1  # not also reported as a dropped link
    assert "'def-predicted-value' now goes outside the lab's sites, to https://en.wiktionary.org/wiki/predict" in out


def test_a_definition_link_to_another_lab_site_passes(tmp_path, monkeypatch):
    # sds#878 linked the definition on the earlier site.
    after = COVARIATE.replace(PREDICT, "@pds:def-prediction")
    assert run(tmp_path, monkeypatch, {"a.qmd": COVARIATE + "\n"}, {"a.qmd": after + "\n"}) == 0


T_LINKED = T.replace("unbiased", "[unbiased](b.qmd#def-unbiased)") + "."


@pytest.mark.parametrize("after,found", [
    (T.replace("unbiased", "[unbiased](https://en.wikipedia.org/wiki/Bias_(statistics))") + ".", 1),
    # The words are part of a longer link.
    (T.replace("is unbiased", "[is unbiased](https://x.org/bias)") + ".", 1),
    # A definition's own name, in bold, links a dictionary.
    (T.replace("unbiased", "**[unbiased](https://x.org/bias)**") + ".", 0),
    # The outside link is on other words, or on a lab page without an id.
    (T.replace("unbiased", "[unbiased](#def-u)").replace("errors", "[errors](https://x.org/e)") + ".", 0),
    (T.replace("unbiased", f"[unbiased]({LAB}/sds/bias.html)") + ".", 0),
    # The outside link is in a sentence of its own, and in a comment.
    (T_LINKED + "\n\nBooks say more on being [unbiased](https://x.org/bias).", 0),
    (T_LINKED.replace("when", "if") + "\n<!-- " + T.replace("unbiased", "[unbiased](https://x.org/b)") + ". -->", 0),
])
def test_what_counts_as_sent_outside(after, found):
    removed = [rco.Removed("a.qmd", 1, T_LINKED)]
    assert len(rco.sent_outside(removed, after.split("\n"), set(), 0.6, 5)) == found


def test_a_definition_that_the_change_removes_may_go_outside():
    removed = [rco.Removed("a.qmd", 1, T_LINKED)]
    after = [T.replace("unbiased", "[unbiased](https://x.org/b)") + "."]
    assert rco.sent_outside(removed, after, {"def-unbiased"}, 0.6, 5) == []


HAZARD = "# plot the cumulative hazard H(t) = -log(S(t)) against time on log-spaced axes,"


def chunk(*lines):
    """A page with one R chunk that holds ``lines``."""
    return "\n".join(["```{r}", *lines, "plot(x)", "```", ""])


@pytest.mark.parametrize("line,wanted", [
    (HAZARD, ["H(t) = -log(S(t))"]),
    ("# (before the first event) and where S(t) = 0 (so that it ends)", ["S(t) = 0"]),
    ('  ylab("Survival probability, S(t) = P(T>=t)") +', ["S(t) = P(T>=t)"]),
    ("  // f(x) = 2 * x^2 + 1, a parabola", ["f(x) = 2 * x^2 + 1"]),
    ("#| fig-cap: The curve \u039b(t) \u2265 0.5 of the model", ["\u039b(t) \u2265 0.5"]),
    # Code, not a formula in words.
    ("fit <- glm(y ~ x)", []),
    ("f(t) = 3", []),
    ("# mean(x) = 3", []),
    ("# if f(x) == 2, stop", []),
    ("# see https://x.org/f(x)", []),
])
def test_what_counts_as_a_formula(line, wanted):
    assert [f for _, f in rco.dropped_formulas.formulas(chunk(line))] == wanted


def test_a_formula_outside_code_is_not_read():
    assert rco.dropped_formulas.formulas("# H(t) = -log(S(t))\n") == []


@pytest.mark.parametrize("after,lost", [
    # Reworded around, with other letters, in another function, or corrected.
    ("H(t) = -log(S(t))", False),
    ("\u039b(t) = -ln(S(t))", False),
    ("H(t) = -log(S(t)) + 1", False),
    ("S(t) = 1 - F(t)", True),
    ("H(t) = 0", True),
])
def test_what_counts_as_a_dropped_formula(after, lost):
    before = "H(t) = -log(S(t))"
    assert rco.dropped_formulas.dropped([before], [after]) == ([before] if lost else [])


def test_a_corrected_inequality_is_not_dropped():
    assert rco.dropped_formulas.dropped(["S(t) = P(T>=t)"], ["S(t) = P(T > t)"]) == []


WORDS = "# plot the cumulative hazard (minus the log of the survival probability)"


@pytest.mark.parametrize("body,extra,code", [
    ("", {}, 1),
    ("", {"RCO_FAIL": "false"}, 0),
    ("dropped-formula-ok: the plot no longer shows it", {}, 0),
    ("dropped-formula-ok:", {}, 1),
    ("removed-content-ok: old text", {}, 1),
    ("removed-content-ok: old text", {"RCO_CROSSREFS": "false"}, 1),
    ("", {"RCO_FORMULAS": "false"}, 0),
])
def test_main_reports_a_dropped_formula(tmp_path, monkeypatch, capsys, body, extra, code):
    assert run(tmp_path, monkeypatch, {"a.qmd": chunk(HAZARD)}, {"a.qmd": chunk(WORDS)},
               body=body, extra=extra) == code
    if code:
        assert ("::error file=a.qmd,line=2::The formula 'H(t) = -log(S(t))' was dropped"
                in capsys.readouterr().out)


def test_a_formula_moved_to_another_file_passes(tmp_path, monkeypatch):
    assert run(tmp_path, monkeypatch, {"a.qmd": chunk(HAZARD), "b.qmd": "x\n"},
               {"a.qmd": chunk(WORDS), "b.qmd": chunk('labs(y = "Hazard H(t) = -log(S(t))")')}) == 0


def test_a_formula_of_an_ignored_file_is_not_asked_for(tmp_path, monkeypatch):
    assert run(tmp_path, monkeypatch, {"a.qmd": chunk(HAZARD)}, {"a.qmd": chunk(WORDS)},
               extra={"RCO_PATHS_IGNORE": "a.qmd"}) == 0


def test_a_kept_formula_on_an_untouched_line_is_not_examined(tmp_path, monkeypatch):
    assert run(tmp_path, monkeypatch, {"a.qmd": chunk(HAZARD, "x <- 1")},
               {"a.qmd": chunk(HAZARD, "x <- 2")}) == 0


def test_long_lines_scan_quickly():
    line = "# " + "f(t) = " * 4000 + "f(" * 4000 + "x = 1" * 4000
    rco.dropped_formulas.formulas(chunk(line))


def test_the_formulas_input_reaches_the_script():
    root = os.path.join(HERE, "..")
    action = open(os.path.join(root, "action.yml"), encoding="utf-8").read()
    workflow = open(os.path.join(root, "..", ".github/workflows/check-removed-content.yml"),
                    encoding="utf-8").read()
    assert "RCO_FORMULAS: ${{ inputs.formulas }}" in action
    assert "default: 'true'" in action.split("  formulas:")[1]
    assert "formulas: ${{ inputs.formulas }}" in workflow
    assert "default: true" in workflow.split("  formulas:")[1]
