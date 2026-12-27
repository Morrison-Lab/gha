"""Unit tests for check-def-wiktionary, using recorded MediaWiki responses (no network)."""

import importlib.util
import io
import json
import os
import subprocess
import time
from pathlib import Path
from unittest import mock

_DIR = Path(__file__).resolve().parent.parent
_SCRIPT = _DIR / "check-def-wiktionary.py"
_spec = importlib.util.spec_from_file_location("check_def_wiktionary", _SCRIPT)
assert _spec is not None and _spec.loader is not None
dwk = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dwk)

# Shapes of https://en.wiktionary.org/w/api.php?action=query&format=json&titles=...
FOUND = {"batchcomplete": "", "query": {"pages": {"12345": {"pageid": 12345, "ns": 0, "title": "variance"}}}}
MISSING = {"batchcomplete": "", "query": {"pages": {"-1": {"ns": 0, "title": "residual sum of squares", "missing": ""}}}}

ENTRIES = {"variance", "estimator", "residual"}
WIKT = "https://en.wiktionary.org/wiki/"
BIB = {
    "wiktionary_variance": WIKT + "variance",
    "wiktionary_estimator": WIKT + "estimator",
    "wiktionary_residual": WIKT + "residual",
    "wikipedia_direct_proof": "https://en.wikipedia.org/wiki/Direct_proof",
}


def lookup(title):
    return title in ENTRIES


def def_text(title, body):
    return f"::: {{#def-x}}\n\n## {title}\n\n{body}\n\n:::".split("\n")


def block(title, body):
    (_, _, t, b), = dwk.def_blocks(def_text(title, body))
    return t, b


def run(title, body, look=lookup, bib=None):
    t, b = block(title, body)
    return dwk.check_block(t, b, look, bib=BIB if bib is None else bib)


def fixed(title, body, look=lookup, bib=None):
    """The definition's lines after the fix, and the new bibliography entries."""
    lines = def_text(title, body)
    (start, end, t, b), = dwk.def_blocks(lines)
    fixes, entries = [], {}
    dwk.check_block(t, b, look, fixes, BIB if bib is None else bib, entries)
    dwk.apply_fixes("x.qmd", lines, start, end, b, fixes)
    return lines, entries


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def fake_response(payload):
    return FakeResponse(json.dumps(payload).encode())


def test_api_lookup_parses_found_and_missing():
    with mock.patch.object(dwk.urllib.request, "urlopen", return_value=fake_response(FOUND)):
        assert dwk.api_lookup("variance") is True
    with mock.patch.object(dwk.urllib.request, "urlopen", return_value=fake_response(MISSING)):
        assert dwk.api_lookup("residual sum of squares") is False


def test_api_lookup_network_error_is_none():
    with mock.patch.object(dwk.urllib.request, "urlopen", side_effect=OSError("blocked")):
        assert dwk.api_lookup("variance") is None


def test_uncited_entry_is_flagged():
    msgs = run("Variance", "The **variance** of $X$ is 1.")
    assert len(msgs) == 1 and "[@wiktionary_variance]" in msgs[0]


def test_cited_entry_passes():
    assert not run("Variance", "The **variance** of $X$ is 1 [@wiktionary_variance].")


def test_citation_with_another_key_for_the_same_url_passes():
    bib = {"var_wikt": "https://en.wiktionary.org/wiki/variance#English"}
    assert not run("Variance", "The **variance** of $X$ is 1 [@var_wikt].", bib=bib)


def test_citation_of_an_unrelated_source_does_not_count():
    bib = dict(BIB, casella2002 = "https://example.org/book")
    msgs = run("Variance", "The **variance** of $X$ is 1 [@casella2002].", bib=bib)
    assert len(msgs) == 1 and "does not cite" in msgs[0]


def test_bold_link_is_flagged_even_when_cited():
    msgs = run("Variance", f"The **[variance]({WIKT}variance)** of $X$ is 1 [@wiktionary_variance].")
    assert len(msgs) == 1 and "links to Wiktionary or Wikipedia" in msgs[0]
    msgs = run("Variance", f"The [**variance**]({WIKT}variance) of $X$ is 1 [@wiktionary_variance].")
    assert len(msgs) == 1 and "links to Wiktionary or Wikipedia" in msgs[0]


def test_bold_link_alone_is_flagged_twice():
    msgs = run("Variance", f"The **[variance]({WIKT}variance)** of $X$ is 1.")
    assert len(msgs) == 2


def test_word_without_entry_needs_no_entry_comment():
    msgs = run("Squarish", "A **squarish** shape.")
    assert len(msgs) == 1 and "no-entry: squarish" in msgs[0]
    assert not run("Squarish", "<!-- wiktionary-link: no-entry: squarish -->\nA **squarish** shape.")


def test_phrase_without_entry_cites_its_words():
    msgs = run("Residual estimator", "The **residual estimator** is 1.")
    assert len(msgs) == 1
    assert "[@wiktionary_residual; @wiktionary_estimator]" in msgs[0]


def test_phrase_with_cited_words_passes():
    body = "The **residual estimator** is 1 [@wiktionary_residual; @wiktionary_estimator]."
    assert not run("Residual estimator", body)


def test_phrase_with_one_word_cited_is_flagged_for_the_other():
    msgs = run("Residual estimator", "The **residual estimator** is 1 [@wiktionary_residual].")
    assert len(msgs) == 1 and "'estimator'" in msgs[0] and "'residual'" not in msgs[0]


def test_longest_subphrase_wins_and_function_words_are_skipped():
    entries = {"strongly connected", "component", "strongly", "connected", "set"}
    segs = dwk.segments("strongly connected component of a set", lambda t: t in entries)
    text = "strongly connected component of a set"
    assert [text[s:e] for s, e, _ in segs] == ["strongly connected", "component", "set"]


def test_whole_words_only():
    segs = dwk.segments("bijective", lambda t: t == "bi")
    assert segs == [(0, 9, None)]


def test_fix_cites_at_the_end_of_the_sentence():
    lines, entries = fixed("Variance", "The **variance** of $X$ is 1. It is positive.")
    assert "The **variance** of $X$ is 1 [@wiktionary_variance]. It is positive." in lines
    assert not entries


def test_fix_drops_the_link_and_keeps_an_existing_citation():
    body = f"The **[variance]({WIKT}variance)** of $X$ is 1 [@wiktionary_variance]."
    lines, _ = fixed("Variance", body)
    assert "The **variance** of $X$ is 1 [@wiktionary_variance]." in lines


def test_fix_joins_an_existing_citation_bracket():
    lines, _ = fixed("Variance", "The **variance** of $X$ is 1 [@casella2002, p. 4].")
    assert "The **variance** of $X$ is 1 [@casella2002, p. 4; @wiktionary_variance]." in lines


def test_fix_skips_a_period_in_math_and_e_g():
    lines, _ = fixed("Variance", "The **variance** of $X.Y$, e.g. this, is 1.")
    assert "The **variance** of $X.Y$, e.g. this, is 1 [@wiktionary_variance]." in lines


def test_fix_adds_a_bibliography_entry_in_psw_form():
    lines, entries = fixed("Variance", "The **variance** of $X$ is 1.", bib={})
    assert "The **variance** of $X$ is 1 [@wiktionary_variance]." in lines
    entry = entries["wiktionary_variance"]
    assert entry.startswith("@misc{wiktionary_variance,")
    assert "author = {{Wiktionary contributors}}" in entry
    assert "title = {variance --- {Wiktionary}{,} The Free Dictionary}" in entry
    assert "url = {https://en.wiktionary.org/wiki/variance}" in entry
    assert dwk.parse_bib(entry) == {"wiktionary_variance": WIKT + "variance"}


def test_fix_adds_no_entry_where_it_cannot_cite():
    lines, entries = fixed("Variance", "The **variance** of $X$", bib={})
    msgs = run("Variance", "The **variance** of $X$", bib={})
    assert any("[@wiktionary_variance]" in m for m in msgs)
    assert "The **variance** of $X$" in lines
    assert not entries


def test_bib_entry_for_wikipedia():
    entry = dwk.bib_entry("wikipedia_direct_proof", "https://en.wikipedia.org/wiki/Direct_proof",
                          time.strptime("2026-12-16", "%Y-%m-%d"))
    assert "author = {{Wikipedia contributors}}" in entry
    assert "title = {Direct proof --- {Wikipedia}{,} The Free Encyclopedia}" in entry
    assert "accessed 16-December-2026" in entry


def test_proposed_key_avoids_a_taken_key():
    bib = {"wiktionary_variance": "https://example.org/other"}
    assert dwk.proposed_key(WIKT + "variance", bib) == "wiktionary_variance_2"


def test_parse_bib_reads_keys_and_urls():
    text = ('@misc{a_b,\n  title = {T},\n  url = {https://x.org/a}\n}\n'
            '@book{c, title = "B"}\n@misc{d,\n url = "https://x.org/d"}\n')
    assert dwk.parse_bib(text) == {"a_b": "https://x.org/a", "d": "https://x.org/d"}


def test_cited_keys_ignores_emails_and_reads_suppressed_author():
    assert dwk.cited_keys("x [-@a; @b_c.] me@ex.org") == ["a", "b_c"]  # phi-allow


def test_titles_to_look_up_lists_every_subphrase():
    t, b = block("Residual estimator", "The **residual estimator** is 1.")
    titles = dwk.titles_to_look_up(t, b)
    assert {"residual estimator", "residual", "estimator"} <= titles


def test_cached_lookup_offline_uses_cache():
    look = dwk.CachedLookup({"variance": True}, online=False)
    assert look("variance") is True
    assert look("other") is None


def test_name_holding_math_is_skipped():
    assert not run("$k$-combination", "A **$k$-combination** is 1.")


def test_capitalised_title_tries_lowercase_entry():
    assert run("Estimator", "An **Estimator** is a rule.")


def test_only_first_bold_instance_matters():
    body = "The **variance** is 1 [@wiktionary_variance]. The **variance** again."
    assert not run("Variance", body)


def test_citing_a_missing_page_is_flagged():
    bib = dict(BIB, wiktionary_sum_of_squares=WIKT + "sum_of_squares")
    body = "The **sum of squares** is 1 [@wiktionary_sum_of_squares]."
    msgs = run("Sum of squares", body, bib=bib)
    assert any("does not exist" in m for m in msgs)


def test_allow_comment_exempts():
    assert not run("Variance", "<!-- wiktionary-link: allow -->\nThe **variance** is 1.")


def test_unreachable_lookup_skips_with_note():
    msgs = run("Variance", "The **variance** is 1.", look=lambda _title: None)
    assert msgs and msgs[0].startswith("::NOTE::")


def test_unreachable_note_names_the_http_error():
    err = dwk.urllib.error.HTTPError(dwk.API, 403, "Forbidden", {}, None)
    with mock.patch.object(dwk.urllib.request, "urlopen", side_effect=err):
        msgs = run("Variance", "The **variance** is 1.", look=dwk.api_lookup)
    assert msgs and "HTTP 403 Forbidden" in msgs[0]


def test_rate_limit_is_retried_after_the_asked_wait():
    err = dwk.urllib.error.HTTPError(dwk.API, 429, "Too Many Requests", {"Retry-After": "2"}, None)
    waits = []
    with mock.patch.object(dwk.urllib.request, "urlopen", side_effect=[err, fake_response(FOUND)]), \
            mock.patch.object(dwk.time, "sleep", side_effect=waits.append):
        assert dwk.api_lookup("variance") is True
    assert waits == [2.0]


def test_rate_limit_gives_up_after_the_retries():
    err = dwk.urllib.error.HTTPError(dwk.API, 429, "Too Many Requests", {}, None)
    with mock.patch.object(dwk.urllib.request, "urlopen", side_effect=err), \
            mock.patch.object(dwk.time, "sleep"):
        assert dwk.api_lookup("variance") is None
    assert "429" in dwk.LAST_ERROR["reason"]


def test_request_names_a_contact_url():
    seen = []

    def capture(req, timeout):
        seen.append(req.get_header("User-agent"))
        return fake_response(FOUND)

    with mock.patch.object(dwk.urllib.request, "urlopen", side_effect=capture):
        dwk.api_lookup("variance")
    assert seen and "https://github.com/Morrison-Lab/gha" in seen[0]


def test_no_entry_comment_covers_a_word_with_neither_entry():
    body = "<!-- wiktionary-link: no-entry: big-O -->\nWe write **big-O** for it."
    assert not run("Big-O", body, look=lambda _title: False)


def wp_lookup(entries, articles):
    return lambda key: (key[len(dwk.WP_KEY):] in articles if key.startswith(dwk.WP_KEY)
                        else key in entries)


def test_phrase_with_only_a_wikipedia_article_is_one_segment():
    look = wp_lookup({"direct", "proof"}, {"Direct proof"})
    segs = dwk.segments("direct proof", look)
    assert segs == [(0, 12, "https://en.wikipedia.org/wiki/Direct_proof")]


def test_wiktionary_is_preferred_at_the_same_length():
    look = wp_lookup({"variance"}, {"Variance"})
    assert dwk.segments("variance", look)[0][2] == "https://en.wiktionary.org/wiki/variance"


def test_longer_wikipedia_phrase_beats_shorter_wiktionary_words():
    look = wp_lookup({"strongly", "connected", "component"}, {"Strongly connected component"})
    segs = dwk.segments("strongly connected component", look)
    assert [s[2] for s in segs] == ["https://en.wikipedia.org/wiki/Strongly_connected_component"]


def test_wrong_sense_comment_splits_the_phrase():
    body = ("<!-- wiktionary-link: wrong-sense: inner function -->\n"
            "$g$ is the **inner function** [@wiktionary_inner; @wiktionary_function].")
    bib = {"wiktionary_inner": WIKT + "inner", "wiktionary_function": WIKT + "function"}
    look = wp_lookup({"inner", "function"}, {"Inner function"})
    assert not run("Inner function", body, look=look, bib=bib)
    assert run("Inner function", body.split("\n", 1)[1], look=look, bib=bib)


def test_wikipedia_citation_passes_and_split_word_citations_are_flagged():
    look = wp_lookup({"direct", "proof"}, {"Direct proof"})
    assert not run("Direct proof", "A **direct proof** is one [@wikipedia_direct_proof].", look=look)
    bib = dict(BIB, wiktionary_direct=WIKT + "direct", wiktionary_proof=WIKT + "proof")
    msgs = run("Direct proof", "A **direct proof** is one [@wiktionary_direct; @wiktionary_proof].",
               look=look, bib=bib)
    assert msgs and "@wikipedia_direct_proof" in msgs[0]


def test_citing_no_wikipedia_article_is_flagged():
    bib = dict(BIB, wikipedia_direct_proofs="https://en.wikipedia.org/wiki/Direct_proofs")
    look = wp_lookup({"direct", "proof"}, {"Direct proof"})
    msgs = run("Direct proof", "A **direct proof** is one [@wikipedia_direct_proofs].", look=look, bib=bib)
    assert any("no Wikipedia article" in m for m in msgs)


def test_disambiguation_page_is_not_an_article():
    payload = {"query": {"pages": {"1": {"pageid": 1, "ns": 0, "title": "Mercury",
                                         "pageprops": {"disambiguation": ""}}}}}
    with mock.patch.object(dwk.urllib.request, "urlopen", return_value=fake_response(payload)):
        assert dwk.api_lookup(dwk.WP_KEY + "Mercury") is False


# -- Wikipedia redirects (gha#2389) --

def wp_answer(titles, **query):
    """What the API lookup says for ``titles``, given the response's query."""
    with mock.patch.object(dwk.urllib.request, "urlopen", return_value=fake_response({"query": query})):
        return dwk.api_query([dwk.WP_KEY + t for t in titles])


def test_a_redirect_gives_its_target():
    pages = {"7": {"pageid": 7, "title": "Omega function"}, "8": {"pageid": 8, "title": "Variance"}}
    got = wp_answer(["Big-Omega", "Variance", "Nothing"], pages=pages,
                    redirects=[{"from": "Big-Omega", "to": "Omega function"}])
    assert got == {"wikipedia:Big-Omega": "Omega function", "wikipedia:Variance": True,
                   "wikipedia:Nothing": False}


def test_a_normalized_title_a_chain_and_a_section():
    got = wp_answer(["big_Omega"], normalized=[{"from": "big_Omega", "to": "Big Omega"}],
                    redirects=[{"from": "Big Omega", "to": "Omega notation"},
                               {"from": "Omega notation", "to": "Big O notation", "tofragment": "Omega"}],
                    pages={"9": {"pageid": 9, "title": "Big O notation"}})
    assert got == {"wikipedia:big_Omega": "Big O notation#Omega"}


def test_a_redirect_loop_or_one_to_a_disambiguation_page_is_no_article():
    loop = [{"from": "A", "to": "B"}, {"from": "B", "to": "A"}]
    assert wp_answer(["A"], redirects=loop, pages={}) == {"wikipedia:A": False}
    page = {"pageid": 5, "title": "Mercury", "pageprops": {"disambiguation": ""}}
    assert wp_answer(["Hg"], redirects=[{"from": "Hg", "to": "Mercury"}], pages={"5": page}) \
        == {"wikipedia:Hg": False}


def test_the_wikipedia_query_follows_redirects():
    seen = []

    def capture(req, timeout):
        seen.append(req.full_url)
        return fake_response(FOUND)
    with mock.patch.object(dwk.urllib.request, "urlopen", side_effect=capture):
        dwk.api_query(["variance", dwk.WP_KEY + "Variance"])
    assert ["redirects=1" in url for url in seen] == [False, True]


OMEGA = {"wikipedia:Big-Omega": "Omega function"}


def test_a_redirect_to_another_topic_is_flagged_and_not_fixed():
    look = lambda title: OMEGA.get(title, False)  # noqa: E731
    msgs = run("Big-Omega", "The **Big-Omega** class.", look=look)
    assert len(msgs) == 1 and "redirects to 'Omega function'" in msgs[0]
    assert "wrong-sense: Big-Omega" in msgs[0]
    lines, entries = fixed("Big-Omega", "The **Big-Omega** class.", look=look)
    assert "The **Big-Omega** class." in lines and entries == {}
    # Citing the redirect itself does not settle which topic it is.
    bib = {"o": "https://en.wikipedia.org/wiki/Big-Omega"}
    assert "redirects to" in run("Big-Omega", "The **Big-Omega** class [@o].", look=look, bib=bib)[0]


def test_a_redirect_is_settled_by_the_article_itself_or_the_wrong_sense_note():
    pages = {"wikipedia:Bell curve": "Normal distribution", "wikipedia:Normal distribution": True}
    look = lambda title: pages.get(title, False)  # noqa: E731
    bib = {"n": "https://en.wikipedia.org/wiki/Normal_distribution"}
    assert run("Bell curve", "The **bell curve** [@n].", look=look, bib=bib) == []
    msgs = run("Bell curve", "The **bell curve**. <!-- wiktionary-link: wrong-sense: bell curve -->", look=look)
    assert msgs and "redirects to" not in msgs[0]


def test_names_that_redirect_to_a_cited_article_need_no_citation_of_their_own():
    # gha#2812, from lds#4268: "Validation set" and "Dev set" both redirect to
    # one article, and citing it covers both names, a section anchor included.
    pages = {"wikipedia:Validation set": "Training, validation, and test data sets#Validation data set",
             "wikipedia:Dev set": "Training, validation, and test data sets",
             "wikipedia:Training, validation, and test data sets": True}
    look = lambda title: pages.get(title, False)  # noqa: E731
    bib = {"tvt": "https://en.wikipedia.org/wiki/Training%2C_validation%2C_and_test_data_sets"}
    body = "A **validation set**, or **dev set**, is the data held out to tune a model [@tvt]."
    assert run("Validation set, dev set", body, look=look, bib=bib) == []
    # Without the citation, each name is asked for: the case is not vacuous.
    msgs = run("Validation set, dev set", body.replace(" [@tvt]", ""), look=look, bib=bib)
    assert msgs and "validation set" in msgs[0]


def test_a_redirect_that_shares_a_word_is_an_ordinary_entry():
    for text, target in (("orthogonal", "Orthogonality"), ("k-means", "K-means clustering"),
                         ("big O", "Big O notation"), ("recall", "Precision and recall#Recall"),
                         ("precision", "Accuracy#Precision"), ("Trees", "Tree (graph theory)"),
                         ("means", "Mean"), ("bias", "Biases"), ("axes", "Axis (mathematics)"),
                         ("bodies", "Body")):
        assert dwk.same_topic(text, target), (text, target)
    for text, target in (("Big-Omega", "Omega function"), ("bell curve", "Normal distribution"),
                         ("rate of the", "Law of the land")):
        assert not dwk.same_topic(text, target), (text, target)
    look = lambda title: {"wikipedia:Orthogonal": "Orthogonality"}.get(title, False)  # noqa: E731
    msgs = run("Orthogonal", "The **orthogonal** set.", look=look)
    assert len(msgs) == 1 and "does not cite the entry" in msgs[0]


def test_the_cache_keeps_a_redirects_target(tmp_path):
    cache = tmp_path / "cache.json"
    cache.write_text(json.dumps({**OMEGA, "variance": True, "x": 0}))
    assert dwk.load_cache(str(cache)) == {**OMEGA, "variance": True, "x": False}


def test_titles_to_look_up_includes_wikipedia_and_cited_keys():
    t, b = block("Direct proof", "A **direct proof** is one [@wikipedia_direct_proof].")
    titles = dwk.titles_to_look_up(t, b, BIB)
    assert {"wikipedia:Direct proof", "direct proof"} <= titles


def test_synonym_title_checks_each_name():
    msgs = run("Variance, estimator", "The **variance** or **estimator** is 1.")
    assert len(msgs) == 2


def test_math_in_title_ignored():
    assert dwk.title_names("Norm $x$, length") == ["Norm", "length"]


def test_main_fix_writes_citation_and_bibliography(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    page = tmp_path / "page.qmd"
    page.write_text("\n".join(def_text("Variance", "The **variance** of $X$ is 1.")) + "\n")
    (tmp_path / "references.bib").write_text("@book{casella2002,\n  title = {B}\n}\n")
    subprocess.run(["git", "-C", str(tmp_path), "add", "."], check=True)
    cache = tmp_path / "cache.json"
    cache.write_text(json.dumps({"variance": True}))
    env = dict(os.environ, DWK_WHOLE_TREE="true", DWK_FIX="true", DWK_CACHE=str(cache))
    out = subprocess.run(["python3", str(_SCRIPT)], cwd=tmp_path, env=env,
                         capture_output=True, text=True, check=True).stdout
    assert "adding 1 entry(ies) to references.bib" in out
    assert "The **variance** of $X$ is 1 [@wiktionary_variance]." in page.read_text()
    bib = dwk.parse_bib((tmp_path / "references.bib").read_text())
    assert bib == {"wiktionary_variance": WIKT + "variance"}
    env["DWK_FIX"] = "false"
    out = subprocess.run(["python3", str(_SCRIPT)], cwd=tmp_path, env=env,
                         capture_output=True, text=True, check=True).stdout
    assert "0 flagged" in out


def test_main_reads_the_fix_file_beside_an_explicit_bib(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    page = tmp_path / "page.qmd"
    page.write_text("\n".join(def_text("Variance",
                                       "The **variance** of $X$ is 1 [@wiktionary_variance].")) + "\n")
    (tmp_path / "a.bib").write_text("@book{casella2002,\n  title = {B}\n}\n")
    (tmp_path / "new.bib").write_text(dwk.bib_entry("wiktionary_variance", WIKT + "variance"))
    subprocess.run(["git", "-C", str(tmp_path), "add", "."], check=True)
    cache = tmp_path / "cache.json"
    cache.write_text(json.dumps({"variance": True}))
    env = dict(os.environ, DWK_WHOLE_TREE="true", DWK_CACHE=str(cache),
               DWK_BIB="a.bib", DWK_BIB_FILE="new.bib")
    out = subprocess.run(["python3", str(_SCRIPT)], cwd=tmp_path, env=env,
                         capture_output=True, text=True, check=True).stdout
    assert "0 flagged" in out
    env["DWK_BIB_FILE"] = "absent.bib"
    out = subprocess.run(["python3", str(_SCRIPT)], cwd=tmp_path, env=env,
                         capture_output=True, text=True, check=True).stdout
    assert "1 flagged" in out


def test_a_refused_submodule_listing_still_reads_the_repositorys_own_bibliography(tmp_path, monkeypatch):
    (tmp_path / "own.bib").write_text("@misc{own, url = {https://en.wiktionary.org/wiki/own}}\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(dwk.diffscope, "git_paths",
                        lambda args: None if "--recurse-submodules" in args else ["own.bib"])
    assert dwk.load_bibs("") == {"own": "https://en.wiktionary.org/wiki/own"}
