"""Unit tests for check-def-wiktionary, using recorded MediaWiki responses (no network)."""

import importlib.util
import io
import json
from pathlib import Path
from unittest import mock

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("check_def_wiktionary", _DIR / "check-def-wiktionary.py")
assert _spec is not None and _spec.loader is not None
dwk = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dwk)

# Shapes of https://en.wiktionary.org/w/api.php?action=query&format=json&titles=...
FOUND = {"batchcomplete": "", "query": {"pages": {"12345": {"pageid": 12345, "ns": 0, "title": "variance"}}}}
MISSING = {"batchcomplete": "", "query": {"pages": {"-1": {"ns": 0, "title": "residual sum of squares", "missing": ""}}}}

ENTRIES = {"variance", "estimator", "residual"}


def lookup(title):
    return title in ENTRIES


def def_text(title, body):
    return f"::: {{#def-x}}\n\n## {title}\n\n{body}\n\n:::".split("\n")


def run(title, body):
    (_, _, t, b), = dwk.def_blocks(def_text(title, body))
    return dwk.check_block(t, b, lookup)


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


def test_unlinked_term_with_entry_is_flagged():
    msgs = run("Variance", "The **variance** of $X$ is 1.")
    assert len(msgs) == 1 and "en.wiktionary.org/wiki/variance" in msgs[0]


def test_linked_term_passes():
    assert not run("Variance", "The **[variance](https://en.wiktionary.org/wiki/variance)** of $X$ is 1.")
    assert not run("Variance", "The [**variance**](https://en.wiktionary.org/wiki/variance) of $X$ is 1.")


def test_word_without_entry_needs_no_entry_comment():
    msgs = run("Squarish", "A **squarish** thing.")
    assert len(msgs) == 1 and "no-entry: squarish" in msgs[0]
    assert not run("Squarish", "<!-- wiktionary-link: no-entry: squarish -->\nA **squarish** thing.")


def test_phrase_without_entry_links_its_words():
    msgs = run("Residual estimator", "The **residual estimator** is 1.")
    assert len(msgs) == 1
    assert ("**[residual](https://en.wiktionary.org/wiki/residual) "
            "[estimator](https://en.wiktionary.org/wiki/estimator)**") in msgs[0]


def test_phrase_with_linked_words_passes():
    body = ("The **[residual](https://en.wiktionary.org/wiki/residual) "
            "[estimator](https://en.wiktionary.org/wiki/estimator)** is 1.")
    assert not run("Residual estimator", body)


def test_longest_subphrase_wins_and_function_words_are_skipped():
    entries = {"strongly connected", "component", "strongly", "connected", "set"}
    segs = dwk.segments("strongly connected component of a set", lambda t: t in entries)
    text = "strongly connected component of a set"
    assert [text[s:e] for s, e, _ in segs] == ["strongly connected", "component", "set"]


def test_whole_words_only():
    segs = dwk.segments("bijective", lambda t: t == "bi")
    assert segs == [(0, 9, None)]


def test_fix_rewrites_the_bold_span():
    lines = def_text("Variance", "The **variance** of $X$ is 1.")
    (start, end, t, b), = dwk.def_blocks(lines)
    fixes = []
    dwk.check_block(t, b, lookup, fixes)
    dwk.apply_fixes("x.qmd", lines, start, end, b, fixes)
    assert "The **[variance](https://en.wiktionary.org/wiki/variance)** of $X$ is 1." in lines


def test_titles_to_look_up_lists_every_subphrase():
    (_, _, t, b), = dwk.def_blocks(def_text("Residual estimator", "The **residual estimator** is 1."))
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
    body = "The **[variance](https://en.wiktionary.org/wiki/variance)** is 1; the **variance** again."
    assert not run("Variance", body)


def test_link_to_missing_page_is_flagged():
    body = "The **[sum of squares](https://en.wiktionary.org/wiki/sum_of_squares)** is 1."
    msgs = run("Sum of squares", body)
    assert any("does not exist" in m for m in msgs)


def test_allow_comment_exempts():
    assert not run("Variance", "<!-- wiktionary-link: allow -->\nThe **variance** is 1.")


def test_unreachable_lookup_skips_with_note():
    (_, _, t, b), = dwk.def_blocks(def_text("Variance", "The **variance** is 1."))
    msgs = dwk.check_block(t, b, lambda _title: None)
    assert msgs and msgs[0].startswith("::NOTE::")


def test_unreachable_note_names_the_http_error():
    err = dwk.urllib.error.HTTPError(dwk.API, 403, "Forbidden", {}, None)
    with mock.patch.object(dwk.urllib.request, "urlopen", side_effect=err):
        (_, _, t, b), = dwk.def_blocks(def_text("Variance", "The **variance** is 1."))
        msgs = dwk.check_block(t, b, dwk.api_lookup)
    assert msgs and "HTTP 403 Forbidden" in msgs[0]


def test_request_names_a_contact_url():
    seen = []

    def capture(req, timeout):
        seen.append(req.get_header("User-agent"))
        return fake_response(FOUND)

    with mock.patch.object(dwk.urllib.request, "urlopen", side_effect=capture):
        dwk.api_lookup("variance")
    assert seen and "https://github.com/Morrison-Lab/gha" in seen[0]


def test_term_whose_words_all_have_no_entry_needs_no_lookup():
    (_, _, t, b), = dwk.def_blocks(def_text(
        "Big-O", "<!-- wiktionary-link: no-entry: big-O -->\nWe write **big-O** for it."))
    assert not dwk.check_block(t, b, lambda _title: None)


def test_synonym_title_checks_each_name():
    msgs = run("Variance, estimator", "The **variance** or **estimator** is 1.")
    assert len(msgs) == 2


def test_math_in_title_ignored():
    assert dwk.title_names("Norm $x$, length") == ["Norm", "length"]
