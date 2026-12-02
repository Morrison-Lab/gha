#!/usr/bin/env python3
"""Self-test for check-derivations/check_derivations.py (lds#3523).

Pins the checker against a vacuous pass: a correct derivation passes,
and each kind of defect it exists to catch fails, on a copy of a real proof
from Morrison-Lab/lds.
Run: python3 -m pytest check-derivations/tests -q
(or python3 check-derivations/tests/test_check_derivations.py).
"""

from __future__ import annotations

import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

TOOLS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(TOOLS))

import check_derivations as cd  # noqa: E402
import simulate_derivations as simulate  # noqa: E402

PROOF = r"""::: proof

$$
\begin{aligned}
\sqf{\bias{\estmeanf{x}}} + \Var{\estmeanf{x}}
&= \sqf{\bias{\estmeanf{x}}} + \Expfc{\trainset}{\sqf{\devn(\estmeanf{x})}} && (\href{https://example.org}{\text{variance}}) \\
&= \sqf{\bias{\estmeanf{x}}} + \Expfc{\trainset}{\sqf{\estmeanf{x} - \Expfc{\trainset}{\estmeanf{x}}}} && (\href{https://example.org}{\text{deviation from the mean}}) \\
&= \sqf{\Expfc{\trainset}{\estmeanf{x} - \truemeanf{x}}} + \Expfc{\trainset}{\sqf{\estmeanf{x} - \Expfc{\trainset}{\estmeanf{x}}}} && (\href{https://example.org}{\text{bias of an estimator}}) \\
&= \sqf{\Expfc{\trainset}{\estmeanf{x}} - \truemeanf{x}} + \Expfc{\trainset}{\sqf{\estmeanf{x} - \Expfc{\trainset}{\estmeanf{x}}}} && (\href{https://example.org}{\text{linearity of expectation}}) \\
&= \Expfc{\trainset}{\sqf{\estmeanf{x} - \truemeanf{x}}} && (\href{https://example.org}{\text{expected squared error of a constant prediction}}) \\
&= \Expfc{\trainset}{\sqf{\erf{\estmeanf{x}}}} && (\href{https://example.org}{\text{estimation error}}) \\
&= \ESEE{\estmeanf{x}} && (\href{https://example.org}{\text{expected squared estimation error}}) .
\end{aligned}
$$ {#eq-steps}

$$
\begin{aligned}
\bias{\predval}
&= \Ep_{\trainset, \Outvar}\sb{\prederr} && \text{(definition of bias)} \\
&= \Ep_{\trainset, \Outvar}\sb{\devof{\predval}{\Outvar}} && \text{(definition of prediction error)} \\
&= \Epredval - \Ep_{\Outvar}\sb{\Outvar} && \text{(linearity of expectation)} \\
&= \Epredval - \truemeanf{\predvar} && \text{(the noise has mean zero)} .
\end{aligned}
$$

:::
"""

DISPLAY_2 = "  display-2:\n    lhs: '\\bias{\\predval}'\n"
SIDECAR = "displays:\n  eq-steps:\n" + DISPLAY_2
STEP_4_RHS = (
    r"\sqf{\Expfc{\trainset}{\estmeanf{x}} - \truemeanf{x}}"
    r" + \Expfc{\trainset}{\sqf{\estmeanf{x} - \Expfc{\trainset}{\estmeanf{x}}}}"
)
EXPECT_4 = (
    "displays:\n  eq-steps:\n    expect-fail:\n      4:\n        reason: test\n"
    f"        rhs: '{STEP_4_RHS}'\n" + DISPLAY_2
)


def run(qmd_text: str, sidecar_text: str = SIDECAR, args: tuple[str, ...] = (),
        files: dict[str, str] | None = None) -> tuple[int, str]:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        sub = root / "chapters" / "_subfiles"
        sub.mkdir(parents=True)
        (sub / "_thm-x.qmd").write_text(qmd_text, encoding="utf-8")
        (sub / "_thm-x.derivations.yml").write_text(sidecar_text, encoding="utf-8")
        for name, text in (files or {}).items():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text(text, encoding="utf-8")
        out = io.StringIO()
        with redirect_stdout(out):
            code = cd.main(["--root", str(root), *args])
        return code, out.getvalue()


def mutate(old: str, new: str) -> str:
    assert old in PROOF, old
    return PROOF.replace(old, new, 1)


class CheckDerivationsTest(unittest.TestCase):
    def test_correct_proof_passes(self):
        code, out = run(PROOF)
        self.assertEqual(code, 0, out)
        self.assertIn("11 steps", out)

    def test_wrong_sign_fails(self):
        code, out = run(mutate(
            r"\sqf{\Expfc{\trainset}{\estmeanf{x}} - \truemeanf{x}}",
            r"\sqf{\Expfc{\trainset}{\estmeanf{x}} + \truemeanf{x}}",
        ))
        self.assertEqual(code, 1, out)
        self.assertIn("eq-steps, step 4", out)

    def test_step_needing_an_unnamed_rule_fails(self):
        code, out = run(mutate(r"\text{linearity of expectation}", r"\text{reorder}"))
        self.assertEqual(code, 1, out)
        self.assertIn("eq-steps, step 4: does not follow", out)

    def test_wrong_rule_fails(self):
        code, out = run(mutate(r"\text{bias of an estimator}", r"\text{variance}"))
        self.assertEqual(code, 1, out)
        self.assertIn("eq-steps, step 3", out)

    def test_unknown_rule_fails(self):
        code, out = run(mutate(r"\text{estimation error}", r"\text{by inspection}"))
        self.assertEqual(code, 1, out)
        self.assertIn("'by inspection' names no rule", out)
        self.assertIn("has no justification", run(mutate(r"&& (\href{https://example.org}{\text{estimation error}}) \\", r"\\"))[1])

    def test_dropped_conditioning_fails(self):
        # Averaging over the training set alone leaves the new outcome random.
        code, out = run(mutate(
            r"&= \Ep_{\trainset, \Outvar}\sb{\prederr} && \text{(definition of bias)}",
            r"&= \Ep_{\trainset}\sb{\prederr} && \text{(definition of bias)}",
        ))
        self.assertEqual(code, 1, out)
        self.assertIn("display-2, step 1", out)

    def test_add_and_subtract_step_fails_under_any_name(self):
        # psw "Start from the side that simplifies": the added term comes out of nowhere.
        last = r"&= \ESEE{\estmeanf{x}} && (\href{https://example.org}{\text{expected squared estimation error}}) ."
        for why, expected in [
            (r"\text{(reorder)}", r"adds and subtracts mu(x)"),
            (r"\text{(adding and subtracting)}", r"cites 'adding and subtracting'"),
        ]:
            extra = last[:-2] + r" \\" + "\n" + r"&= \ESEE{\estmeanf{x}} + \truemeanf{x} - \truemeanf{x} && " + why + " ."
            code, out = run(mutate(last, extra))
            self.assertEqual(code, 1, out)
            self.assertIn("eq-steps, step 8", out)
            self.assertIn(expected, out)
            self.assertIn("Start from the side that simplifies", out)

    def test_two_definitions_sharing_a_term_pass(self):
        # lds _thm-variance-average-fit: err - bias = (fit - mu) - (avgfit - mu) holds by the two
        # definitions, not by plain algebra, so the shared mu is not an add and subtract.
        checker = cd.Checker(cd.load_shared())
        step = cd.Step(
            1,
            r"\erf{\estmeanf{x}} - \bias{\estmeanf{x}}",
            r"\paren{\estmeanf{x} - \truemeanf{x}} - \paren{\Expfc{\trainset}{\estmeanf{x}} - \truemeanf{x}}",
            [("estimation error", None), ("bias of an estimator", None), ("linearity of expectation", None)],
        )
        self.assertEqual(str(checker.introduced_pair(step.left, step.right)), "mu(x)")
        self.assertIsNone(cd.check_step(checker, step))

    def test_introduced_pair_needs_a_new_term_in_one_sum(self):
        checker = cd.Checker(cd.load_shared())
        pair = checker.introduced_pair
        self.assertEqual(str(pair(r"\estmeanf{x}", r"\estmeanf{x} - \truemeanf{x} + \truemeanf{x}")), "mu(x)")
        # Inside a square, as the bias-variance decomposition's classic first step.
        self.assertEqual(
            str(pair(r"\sqf{\estmeanf{x} - \truemeanf{x}}",
                     r"\sqf{\estmeanf{x} - \Expfc{\trainset}{\estmeanf{x}} + \Expfc{\trainset}{\estmeanf{x}} - \truemeanf{x}}")),
            "E(muhat(x), T)")
        # Multiplying out a product shows cross terms that cancel; nothing was added and subtracted.
        self.assertIsNone(pair(
            r"(\estmeanf{x} - \truemeanf{x})(\estmeanf{x} + \truemeanf{x})",
            r"\estmeanf{x}\estmeanf{x} + \estmeanf{x}\truemeanf{x} - \truemeanf{x}\estmeanf{x} - \truemeanf{x}\truemeanf{x}"))
        # Hiding the pair in parentheses does not help.
        self.assertEqual(str(pair(r"\estmeanf{x}", r"\truemeanf{x} + (\estmeanf{x} - \truemeanf{x})")), "mu(x)")
        # The other direction passes: the left side holds the term, and the step regroups it, then cancels it.
        self.assertIsNone(pair(r"\truemeanf{x} + (\estmeanf{x} - \truemeanf{x})",
                               r"\estmeanf{x} + \truemeanf{x} - \truemeanf{x}"))
        self.assertIsNone(pair(r"\estmeanf{x} + \truemeanf{x} - \truemeanf{x}", r"\estmeanf{x}"))
        # A pair in two different sums is not one sum's pair.
        self.assertIsNone(pair(r"\estmeanf{x}", r"\truemeanf{x} + \sqf{\estmeanf{x} - \truemeanf{x}}"))

    def test_unknown_macro_fails(self):
        code, out = run(mutate(r"\ESEE{\estmeanf{x}} &&", r"\MSE{\estmeanf{x}} &&"))
        self.assertEqual(code, 1, out)
        self.assertIn("no notation for \\MSE", out)

    def test_expected_failure_is_not_an_error(self):
        broken = mutate(r"\text{linearity of expectation}", r"\text{reorder}")
        code, out = run(broken, EXPECT_4)
        self.assertEqual(code, 0, out)
        self.assertIn("1 known failures", out)

    def test_expected_failure_that_passes_is_an_error(self):
        code, out = run(PROOF, EXPECT_4)
        self.assertEqual(code, 1, out)
        self.assertIn("passes now", out)

    def test_expected_failure_cannot_move_to_another_step(self):
        broken = mutate(r"\text{linearity of expectation}", r"\text{reorder}")
        code, out = run(broken, EXPECT_4.replace("      4:", "      3:"))
        self.assertEqual(code, 1, out)
        self.assertIn("no longer the step", out)

    def test_expected_failure_key_must_be_a_step_number(self):
        self.assertIn("needs a step number", run(PROOF, EXPECT_4.replace("      4:", "      four:"))[1])
        self.assertIn("no longer the step", run(PROOF, EXPECT_4.replace("rhs: ", "rhs: [x]  # "))[1])
        self.assertIn("malformed sidecar", run(PROOF, "macros:\n  foo: {args: 1}\ndisplays:\n  eq-steps: [1]\n")[1])
        self.assertEqual(run(PROOF + "\n$$\n\\begin{aligned} a \\\\ b \\end{aligned}\n$$\n")[0], 0)  # an unnamed display

    def test_display_inserted_above_cannot_take_its_place(self):
        extra = "$$\n\\begin{aligned}\n\\varpar\n&= \\varpar && \\text{(reorder)}\n\\end{aligned}\n$$\n\n"
        second = "$$\n\\begin{aligned}\n\\bias{\\predval}"
        shifted = PROOF.replace(second, extra + second, 1)
        code, out = run(shifted, "displays:\n" + DISPLAY_2)
        self.assertEqual(code, 1, out)
        self.assertIn("no longer the display", out)

    def test_unlabeled_display_needs_its_lhs(self):
        code, out = run(PROOF, "displays:\n  display-2:\n")
        self.assertEqual(code, 1, out)
        self.assertIn("needs lhs", out)

    def test_changed_input_fails(self):
        code, out = run(mutate(
            r"&= \Epredval - \truemeanf{\predvar} && \text{(the noise has mean zero)}",
            r"&= \Epredval - \truemeanf{0} && \text{(the noise has mean zero)}",
        ))
        self.assertEqual(code, 1, out)
        self.assertIn("display-2, step 4", out)

    def test_expectation_over_nothing_fails(self):
        self.assertIn("averages over", run(mutate(r"\Ep_{\Outvar}\sb{\Outvar}", r"\Ep\sb{\Outvar}"))[1])
        self.assertIn("averages over", run(mutate(r"\Ep_{\Outvar}\sb{\Outvar}", r"\Ep_{Z}\sb{\Outvar}"))[1])

    def test_estimator_bias_rule_does_not_reach_a_prediction(self):
        # The bias of an estimator (sds) must not stand in for the bias of a prediction (lds),
        # which would skip the prediction error and the noise's mean.
        shortcut = (
            "$$\n\\begin{aligned}\n\\bias{\\predval}\n"
            "&= \\Epredval - \\truemeanf{\\predvar} && \\text{(bias of an estimator; linearity of expectation)} .\n"
            "\\end{aligned}\n$$ {#eq-shortcut}\n"
        )
        code, out = run(shortcut, "displays:\n  eq-shortcut:\n")
        self.assertEqual(code, 1, out)
        self.assertIn("eq-shortcut, step 1", out)

    def test_sympy_builtin_letters_are_not_builtins(self):  # I is not the imaginary unit here
        odd = "$$\n\\begin{aligned}\nI I\n&= -1 && \\text{(reorder)} .\n\\end{aligned}\n$$ {#eq-odd}\n"
        code, out = run(odd, "displays:\n  eq-odd:\n")
        self.assertEqual(code, 1, out)
        self.assertIn("eq-odd, step 1", out)

    def test_undeclared_symbol_fails(self):
        code, out = run(mutate(
            r"&= \Epredval - \truemeanf{\predvar} && \text{(the noise has mean zero)}",
            r"&= \Epredval - \truemeanf{z} && \text{(the noise has mean zero)}",
        ))
        self.assertIn("z is neither", out)
        self.assertIn("f is neither", run(mutate(r"\truemeanf{\predvar} &&", r"\foo{\predvar} &&"), 'macros:\n  foo: {args: 1, to: "f({1})"}\n' + SIDECAR)[1])

    def test_top_level_comma_is_a_parse_error(self):
        code, out = run(mutate(
            r"&= \Epredval - \truemeanf{\predvar} && \text{(the noise has mean zero)}",
            r"&= \Epredval, \truemeanf{\predvar} && \text{(the noise has mean zero)}",
        ))
        self.assertEqual(code, 1, out)
        self.assertIn("cannot read the step", out)

    def test_link_target_picks_the_rule(self):
        # The words say "variance", but the link is the definition of an estimator's bias.
        linked = mutate(
            r"(\href{https://example.org}{\text{bias of an estimator}})",
            r"(\href{https://morrison-lab.github.io/sds/estimation.html#def-bias}{\text{variance}})",
        )
        code, out = run(linked)
        self.assertEqual(code, 0, out)

    def test_link_to_the_wrong_result_fails(self):
        linked = mutate(
            r"(\href{https://example.org}{\text{bias of an estimator}})",
            r"(\href{https://morrison-lab.github.io/pds/variance-covariance.html#def-variance}{\text{bias of an estimator}})",
        )
        code, out = run(linked)
        self.assertEqual(code, 1, out)
        self.assertIn("eq-steps, step 3", out)

    def test_ambiguous_words_try_each_rule(self):
        # "bias" fits several rules; the bias of an estimator is the one that makes step 3 follow.
        code, out = run(mutate(r"\text{bias of an estimator}", r"\text{bias}"))
        self.assertEqual(code, 0, out)

    def test_simulated_model_is_not_degenerate(self):
        # Bias, variance and noise all nonzero, so no term of a decomposition can be dropped unnoticed.
        model = simulate.Model()
        fit = model.fitted(simulate.X0)
        self.assertGreater(abs(float(fit.mean()) - float(simulate.true_mean(simulate.X0))), 0.05)
        self.assertGreater(float(fit.var()), 0.01)
        self.assertGreater(model.noise_variance, 0.1)
        self.assertAlmostEqual(float(model.outcome.mean()), float(simulate.true_mean(simulate.X0)), places=12)
        self.assertEqual(simulate.first_disagreement([simulate.np.array(1.0), simulate.np.array(float("nan"))]), 1)
        with self.assertRaisesRegex(ValueError, "draws no Z"):  # a source a sidecar adds is reported, not a KeyError
            simulate.Evaluator(model).value(simulate.sp.Function("E")(*simulate.sp.symbols("Y Z")))

    def test_true_identity_passes_simulation(self):
        statement = (
            "$$\n\\ESE{\\predval} = \\sqf{\\bias{\\predval}} + \\Var{\\predval} + \\varpar .\n$$ {#eq-bv}\n"
        )
        code, out = run(statement, "displays:\n  eq-bv:\n    identity: true\n")
        self.assertEqual(code, 0, out)

    def test_false_identity_fails_simulation(self):
        statement = "$$\n\\ESE{\\predval} = \\sqf{\\bias{\\predval}} + \\Var{\\predval} .\n$$ {#eq-bv}\n"
        code, out = run(statement, "displays:\n  eq-bv:\n    identity: true\n")
        self.assertEqual(code, 1, out)
        self.assertIn("line 2 is false under the simulated model", out)

    def test_wrong_rule_cannot_make_a_false_step_pass(self):
        # A sidecar rule that misstates the variance lets the step pass symbolically,
        # but the simulation expands only definitions, so the false line still fails.
        false_step = (
            "$$\n\\begin{aligned}\n\\Var{\\estmeanf{x}}\n"
            "&= \\Expfc{\\trainset}{\\sqf{\\estmeanf{x}}} && \\text{(misstated variance)} .\n"
            "\\end{aligned}\n$$ {#eq-false}\n"
        )
        sidecar = (
            "rules:\n  misstated:\n    names: [misstated variance]\n"
            "    rewrites:\n      - ['Var(A)', 'E(A**2, src(A))']\n"
            "displays:\n  eq-false:\n"
        )
        code, out = run(false_step, sidecar)
        self.assertEqual(code, 1, out)
        self.assertIn("false under the simulated model", out)
        self.assertNotIn("step 1: does not follow", out)

    def test_missing_display_fails(self):
        code, out = run(PROOF, "displays:\n  eq-nope:\n")
        self.assertEqual(code, 1, out)
        self.assertIn("there is no display eq-nope", out)

    # The inputs the move to gha added.

    def test_named_path_without_a_sidecar_exits_2(self):
        # A path named on the command line that has no sidecar must not pass as "nothing to check".
        code, out = run(PROOF, args=("chapters/_subfiles/_thm-y.qmd",))
        self.assertEqual(code, 2, out)
        self.assertIn("no sidecar for chapters/_subfiles/_thm-y.qmd", out)
        code, out = run(PROOF, args=("chapters/_subfiles/_thm-x.qmd",))
        self.assertEqual(code, 0, out)
        self.assertIn("11 steps in 1 sidecars", out)

    def test_dirs_limit_the_search_and_skip_hidden_and_build_directories(self):
        hidden = {".git/x/_a.qmd": PROOF, ".git/x/_a.derivations.yml": "displays:\n  eq-nope:\n",
                  "_site/_b.qmd": PROOF, "_site/_b.derivations.yml": "displays:\n  eq-nope:\n"}
        code, out = run(PROOF, files=hidden)
        self.assertEqual(code, 0, out)
        self.assertIn("in 1 sidecars", out)
        code, out = run(PROOF, args=("--dirs", "elsewhere"), files={"elsewhere/keep.txt": ""})
        self.assertEqual(code, 0, out)
        self.assertIn("no *.derivations.yml sidecar found", out)
        self.assertIn("0 steps in 0 sidecars", out)

    def test_notation_file_adds_a_rule(self):
        renamed = mutate(r"\text{linearity of expectation}", r"\text{expectation is linear}")
        self.assertEqual(run(renamed)[0], 1)
        extra = {"notation/extra.yml": "rules:\n  linear-again:\n    names: [expectation is linear]\n    linearity: true\n"}
        code, out = run(renamed, args=("--notation", "notation/extra.yml"), files=extra)
        self.assertEqual(code, 0, out)

    def test_missing_notation_file_exits_2(self):
        code, out = run(PROOF, args=("--notation", "nope.yml"))
        self.assertEqual(code, 2, out)
        self.assertIn("no notation file", out)

    def test_no_fail_reports_warnings_and_exits_0(self):
        broken = mutate(r"\text{linearity of expectation}", r"\text{reorder}")
        code, out = run(broken, args=("--no-fail",))
        self.assertEqual(code, 0, out)
        self.assertIn("::warning file=chapters/_subfiles/_thm-x.qmd", out)
        self.assertNotIn("::error", out)


if __name__ == "__main__":
    unittest.main()
