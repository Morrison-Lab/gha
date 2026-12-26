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

# Each step that applies a definition cites it as "definition of X", linked to the definition,
# and writes it in the form the notes give it (lds#3581): step 3 writes the bias with the
# estimation error glyph, and step 4 expands that glyph.
PDS = "https://morrison-lab.github.io/pds/"
SDS = "https://morrison-lab.github.io/sds/"
LDS = "https://morrison-lab.github.io/lds/chapters/"
PROOF = r"""::: proof

$$
\begin{aligned}
\sqf{\bias{\estmeanf{x}}} + \Var{\estmeanf{x}}
&= \sqf{\bias{\estmeanf{x}}} + \Expfc{\trainset}{\sqf{\devn(\estmeanf{x})}} && (\href{PDS:variance-covariance.html#def-variance}{\text{definition of variance}}) \\
&= \sqf{\bias{\estmeanf{x}}} + \Expfc{\trainset}{\sqf{\estmeanf{x} - \Expfc{\trainset}{\estmeanf{x}}}} && (\href{PDS:variance-covariance.html#def-deviation-pop-mean}{\text{definition of deviation from the mean}}) \\
&= \sqf{\Expfc{\trainset}{\erf{\estmeanf{x}}}} + \Expfc{\trainset}{\sqf{\estmeanf{x} - \Expfc{\trainset}{\estmeanf{x}}}} && (\href{SDS:estimation.html#def-bias}{\text{definition of bias of an estimator}}) \\
&= \sqf{\Expfc{\trainset}{\estmeanf{x} - \truemeanf{x}}} + \Expfc{\trainset}{\sqf{\estmeanf{x} - \Expfc{\trainset}{\estmeanf{x}}}} && (\href{SDS:estimation.html#def-estimation-error}{\text{definition of estimation error}}) \\
&= \sqf{\Expfc{\trainset}{\estmeanf{x}} - \truemeanf{x}} + \Expfc{\trainset}{\sqf{\estmeanf{x} - \Expfc{\trainset}{\estmeanf{x}}}} && (\href{https://example.org}{\text{linearity of expectation}}) \\
&= \Expfc{\trainset}{\sqf{\estmeanf{x} - \truemeanf{x}}} && (\href{https://example.org}{\text{expected squared error of a constant prediction}}) \\
&= \Expfc{\trainset}{\sqf{\erf{\estmeanf{x}}}} && (\href{SDS:estimation.html#def-estimation-error}{\text{definition of estimation error}}) \\
&= \ESEE{\estmeanf{x}} && (\href{SDS:estimation.html#def-mse}{\text{definition of expected squared estimation error}}) .
\end{aligned}
$$ {#eq-steps}

$$
\begin{aligned}
\bias{\predval}
&= \Ep_{\trainset, \Outvar}\sb{\prederr} && (\href{LDS:bias-variance.html#def-bias}{\text{definition of bias}}) \\
&= \Ep_{\trainset, \Outvar}\sb{\devof{\predval}{\Outvar}} && (\href{SDS:prediction.html#def-prediction-error}{\text{definition of prediction error}}) \\
&= \Epredval - \Ep_{\Outvar}\sb{\Outvar} && \text{(linearity of expectation)} \\
&= \Epredval - \truemeanf{\predvar} && \text{(the noise has mean zero)} .
\end{aligned}
$$

:::
""".replace("PDS:", PDS).replace("SDS:", SDS).replace("LDS:", LDS)

DISPLAY_2 = "  display-2:\n    lhs: '\\bias{\\predval}'\n"
SIDECAR = "displays:\n  eq-steps:\n" + DISPLAY_2
STEP_5_RHS = (
    r"\sqf{\Expfc{\trainset}{\estmeanf{x}} - \truemeanf{x}}"
    r" + \Expfc{\trainset}{\sqf{\estmeanf{x} - \Expfc{\trainset}{\estmeanf{x}}}}"
)
EXPECT_5 = (
    "displays:\n  eq-steps:\n    expect-fail:\n      5:\n        reason: test\n"
    f"        rhs: '{STEP_5_RHS}'\n" + DISPLAY_2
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
        self.assertIn("12 steps", out)

    def test_wrong_sign_fails(self):
        code, out = run(mutate(
            r"\sqf{\Expfc{\trainset}{\estmeanf{x}} - \truemeanf{x}}",
            r"\sqf{\Expfc{\trainset}{\estmeanf{x}} + \truemeanf{x}}",
        ))
        self.assertEqual(code, 1, out)
        self.assertIn("eq-steps, step 5", out)

    def test_step_needing_an_unnamed_rule_fails(self):
        code, out = run(mutate(r"\text{linearity of expectation}", r"\text{reorder}"))
        self.assertEqual(code, 1, out)
        self.assertIn("eq-steps, step 5: does not follow", out)

    def test_wrong_rule_fails(self):
        code, out = run(mutate(rf"(\href{{{SDS}estimation.html#def-bias}}{{\text{{definition of bias of an estimator}}}})",
                               r"\text{(definition of variance)}"))
        self.assertEqual(code, 1, out)
        self.assertIn("eq-steps, step 3", out)

    def test_unknown_rule_fails(self):
        code, out = run(mutate(r"\text{linearity of expectation}", r"\text{by inspection}"))
        self.assertEqual(code, 1, out)
        self.assertIn("'by inspection' names no rule", out)
        self.assertIn("has no justification", run(mutate(r"&& (\href{https://example.org}{\text{linearity of expectation}}) \\", r"\\"))[1])

    def test_dropped_conditioning_fails(self):
        # Averaging over the training set alone leaves the new outcome random.
        code, out = run(mutate(r"&= \Ep_{\trainset, \Outvar}\sb{\prederr}", r"&= \Ep_{\trainset}\sb{\prederr}"))
        self.assertEqual(code, 1, out)
        self.assertIn("display-2, step 1", out)

    def test_add_and_subtract_step_fails_under_any_name(self):
        # psw "Start from the side that simplifies": the added term comes out of nowhere.
        last = (r"&= \ESEE{\estmeanf{x}} && (\href{SDS:estimation.html#def-mse}"
                r"{\text{definition of expected squared estimation error}}) .").replace("SDS:", SDS)
        for why, expected in [
            (r"\text{(reorder)}", r"adds and subtracts mu(x)"),
            (r"\text{(adding and subtracting)}", r"cites 'adding and subtracting'"),
        ]:
            extra = last[:-2] + r" \\" + "\n" + r"&= \ESEE{\estmeanf{x}} + \truemeanf{x} - \truemeanf{x} && " + why + " ."
            code, out = run(mutate(last, extra))
            self.assertEqual(code, 1, out)
            self.assertIn("eq-steps, step 9", out)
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
        code, out = run(broken, EXPECT_5)
        self.assertEqual(code, 0, out)
        self.assertIn("1 known failures", out)

    def test_expected_failure_that_passes_is_an_error(self):
        code, out = run(PROOF, EXPECT_5)
        self.assertEqual(code, 1, out)
        self.assertIn("passes now", out)

    def test_expected_failure_cannot_move_to_another_step(self):
        broken = mutate(r"\text{linearity of expectation}", r"\text{reorder}")
        code, out = run(broken, EXPECT_5.replace("      5:", "      4:"))
        self.assertEqual(code, 1, out)
        self.assertIn("no longer the step", out)

    def test_expected_failure_key_must_be_a_step_number(self):
        self.assertIn("needs a step number", run(PROOF, EXPECT_5.replace("      5:", "      five:"))[1])
        self.assertIn("no longer the step", run(PROOF, EXPECT_5.replace("rhs: ", "rhs: [x]  # "))[1])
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
        linked = mutate(r"\text{definition of bias of an estimator}", r"\text{definition of variance}")
        code, out = run(linked)
        self.assertEqual(code, 0, out)

    def test_link_to_the_wrong_result_fails(self):
        linked = mutate(rf"\href{{{SDS}estimation.html#def-bias}}", rf"\href{{{PDS}variance-covariance.html#def-variance}}")
        code, out = run(linked)
        self.assertEqual(code, 1, out)
        self.assertIn("eq-steps, step 3", out)

    def test_ambiguous_words_try_each_rule(self):
        # "definition of bias", unlinked, fits several rules; the bias of an estimator is the one
        # that makes step 3 follow, and only its missing link is reported.
        code, out = run(mutate(rf"(\href{{{SDS}estimation.html#def-bias}}{{\text{{definition of bias of an estimator}}}})",
                               r"\text{(definition of bias)}"))
        self.assertEqual(code, 1, out)
        self.assertNotIn("does not follow", out)
        self.assertIn("step 3: applies the definition of bias of an estimator, so link", out)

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

    # Definition steps (lds#3581): a step that applies a definition cites it as one, links it,
    # and writes it in the form the notes give it.

    def test_definition_without_its_label_fails(self):
        code, out = run(mutate(r"\text{definition of variance}", r"\text{variance}"))
        self.assertEqual(code, 1, out)
        self.assertIn("eq-steps, step 1: applies the definition of variance, so its justification should say "
                      "(definition of variance) linked to pds/variance-covariance.html#def-variance", out)

    def test_definition_without_its_link_fails(self):
        code, out = run(mutate(rf"(\href{{{LDS}bias-variance.html#def-bias}}{{\text{{definition of bias}}}})",
                               r"\text{(definition of bias)}"))
        self.assertEqual(code, 1, out)
        self.assertIn("display-2, step 1: applies the definition of bias, so link (definition of bias) to bias-variance.html#def-bias", out)
        code, out = run(mutate(rf"\href{{{PDS}variance-covariance.html#def-variance}}", r"\href{https://example.org}"))
        self.assertIn("eq-steps, step 1: applies the definition of variance, so link", out)

    def skip_display(self, lhs: str, rhs: str, label: str, url: str) -> tuple[int, str]:
        display = (f"$$\n\\begin{{aligned}}\n{lhs}\n&= {rhs} && (\\href{{{url}}}{{\\text{{{label}}}}}) .\n"
                   "\\end{aligned}\n$$ {#eq-skip}\n")
        return run(display, "displays:\n  eq-skip:\n")

    def test_variance_as_a_squared_difference_fails(self):
        # Ezra's example: the variance goes through the squared deviation glyph first.
        code, out = self.skip_display(r"\Var{\estmeanf{x}}",
                                      r"\Expfc{\trainset}{\sqf{\estmeanf{x} - \Expfc{\trainset}{\estmeanf{x}}}}",
                                      "definition of variance", f"{PDS}variance-covariance.html#def-variance")
        self.assertEqual(code, 1, out)
        self.assertNotIn("does not follow", out)
        self.assertIn("eq-skip, step 1: applies the definition of variance without the form its definition gives: "
                      "write it with \\devn", out)

    def test_two_definitions_in_one_step_skip_the_form(self):
        # Citing the deviation's definition too does not excuse writing the variance without its glyph.
        display = (
            "$$\n\\begin{aligned}\n\\Var{\\estmeanf{x}}\n"
            "&= \\Expfc{\\trainset}{\\sqf{\\estmeanf{x} - \\Expfc{\\trainset}{\\estmeanf{x}}}} && "
            f"(\\href{{{PDS}variance-covariance.html#def-variance}}{{\\text{{definition of variance}}}}; "
            f"\\href{{{PDS}variance-covariance.html#def-deviation-pop-mean}}{{\\text{{definition of deviation from the mean}}}}) .\n"
            "\\end{aligned}\n$$ {#eq-skip}\n"
        )
        code, out = run(display, "displays:\n  eq-skip:\n")
        self.assertEqual(code, 1, out)
        self.assertIn("eq-skip, step 1: applies the definition of variance without the form", out)

    def test_bias_without_the_estimation_error_fails(self):
        code, out = self.skip_display(r"\bias{\estmeanf{x}}", r"\Expfc{\trainset}{\estmeanf{x} - \truemeanf{x}}",
                                      "definition of bias of an estimator", f"{SDS}estimation.html#def-bias")
        self.assertEqual(code, 1, out)
        self.assertIn("eq-skip, step 1: applies the definition of bias of an estimator without the form", out)
        code, out = self.skip_display(r"\bias{\estmeanf{x}}", r"\Expfc{\trainset}{\erf{\estmeanf{x}}}",
                                      "definition of bias of an estimator", f"{SDS}estimation.html#def-bias")
        self.assertEqual(code, 0, out)

    def test_folding_a_definition_needs_its_form_too(self):
        # Read right to left, the line before the defined notation must show the glyph.
        code, out = self.skip_display(r"\Expfc{\trainset}{\sqf{\estmeanf{x} - \truemeanf{x}}}", r"\ESEE{\estmeanf{x}}",
                                      "definition of expected squared estimation error", f"{SDS}estimation.html#def-mse")
        self.assertEqual(code, 1, out)
        self.assertIn("applies the definition of expected squared estimation error without the form", out)

    def test_a_restated_definition_fails(self):
        # lds's eq-variance states the variance as a squared difference, which pds's definition does not.
        code, out = self.skip_display(r"\Var{\estmeanf{x}}",
                                      r"\Expfc{\trainset}{\sqf{\estmeanf{x} - \Expfc{\trainset}{\estmeanf{x}}}}",
                                      "variance", f"{LDS}bias-variance.html#eq-variance")
        self.assertEqual(code, 1, out)
        self.assertIn("applies the definition of variance in a form other than the one its definition gives; "
                      "cite (definition of variance) linked to pds/variance-covariance.html#def-variance", out)

    def test_definition_exempt_is_a_ratchet(self):
        unlabeled = mutate(r"\text{definition of variance}", r"\text{variance}")
        rhs = r"\sqf{\bias{\estmeanf{x}}} + \Expfc{\trainset}{\sqf{\devn(\estmeanf{x})}}"
        exempt = f"displays:\n  eq-steps:\n    definition-exempt:\n      1:\n        reason: test\n        rhs: '{rhs}'\n" + DISPLAY_2
        code, out = run(unlabeled, exempt)
        self.assertEqual(code, 0, out)
        self.assertIn("1 known failures", out)
        code, out = run(PROOF, exempt)
        self.assertEqual(code, 1, out)
        self.assertIn("eq-steps, step 1 applies its definitions as given now; remove it from definition-exempt", out)
        code, out = run(unlabeled, exempt.replace("      1:", "      2:"))
        self.assertIn("step 2 is no longer the step its definition-exempt entry names", out)

    def test_a_definition_another_rule_uses_is_still_checked(self):
        # The squared estimation error uses the estimation error, so citing both must not hide
        # an unlabeled, unlinked expansion of the estimation error (review of gha#2282).
        display = (
            "$$\n\\begin{aligned}\n\\Expfc{\\trainset}{\\sqf{\\erf{\\estmeanf{x}}}}\n"
            "&= \\Expfc{\\trainset}{\\sqf{\\estmeanf{x} - \\truemeanf{x}}} && "
            "\\text{(expected squared estimation error; estimation error)} .\n"
            "\\end{aligned}\n$$ {#eq-two}\n"
        )
        code, out = run(display, "displays:\n  eq-two:\n")
        self.assertEqual(code, 1, out)
        self.assertIn("eq-two, step 1: applies the definition of estimation error, so its justification should say", out)
        # And the variance cited alone cannot expand the deviation it uses.
        code, out = self.skip_display(r"\Var{\estmeanf{x}}",
                                      r"\Expfc{\trainset}{\sqf{\estmeanf{x} - \Expfc{\trainset}{\estmeanf{x}}}}",
                                      "definition of variance", f"{PDS}variance-covariance.html#def-variance")
        self.assertIn("applies the definition of deviation from the mean, so its justification should say", out)

    def test_a_link_must_end_in_a_whole_anchor(self):
        code, out = run(mutate(rf"\href{{{PDS}variance-covariance.html#def-variance}}",
                               r"\href{https://example.org/xpds/variance-covariance.html#def-variance}"))
        self.assertIn("eq-steps, step 1: applies the definition of variance, so link", out)

    def test_a_cited_definition_the_step_does_not_need_is_not_checked(self):
        # Only a definition the step needs (it no longer follows without it) is held to the rule.
        code, out = run(mutate(r"\text{(linearity of expectation)}", r"\text{(linearity of expectation; prediction error)}"))
        self.assertEqual(code, 0, out)

    def test_glyphs_are_inferred_from_the_definitions(self):
        notation = cd.load_shared()
        glyphs = {rule_id: cd.definition_glyphs(notation, notation.rules[rule_id]) for rule_id in
                  ("variance", "bias-of-estimator", "expected-squared-estimation-error", "bias-of-prediction",
                   "expected-squared-error", "deviation-from-mean", "average-fit")}
        self.assertEqual(glyphs, {"variance": ["dev"], "bias-of-estimator": ["err"],
                                  "expected-squared-estimation-error": ["err"], "bias-of-prediction": ["prederr"],
                                  "expected-squared-error": ["prederr"], "deviation-from-mean": [], "average-fit": []})
        # A definition uses the definitions of its glyphs, so a step that skips the form follows and is reported as a skip.
        for rule_id, names in glyphs.items():
            for glyph in names:
                defines = [r.rule_id for r in notation.rules.values() if r.definition and cd.rule_head(r) == glyph]
                self.assertTrue(set(defines) & set(notation.rules[rule_id].uses), (rule_id, glyph))
        notation.merge({"rules": {"variance": {"definition": True, "glyphs": [],
                                               "rewrites": [["Var(A)", "E(dev(A)**2, src(A))"]]}}})
        self.assertEqual(cd.definition_glyphs(notation, notation.rules["variance"]), [])

    def test_definition_label_matches_a_definition_by_its_term(self):
        notation = cd.load_shared()
        ids = {r.rule_id for r in notation.rules_for("the definition of deviation from the mean", None)}
        self.assertEqual(ids, {"deviation-from-mean"})
        # The prefix reaches definitions only: no theorem is a "definition of" anything.
        self.assertNotIn("bias-average-fit", {r.rule_id for r in notation.rules_for("definition of bias", None)})
        self.assertEqual(notation.rules_for("the noise has mean zero", None)[0].rule_id, "noise-mean-zero")

    # The inputs the move to gha added.

    def test_a_command_in_a_sidecar_name_is_refused(self):
        """gha#2918: GitHub Actions could run such a name from the log."""
        for stem in ("::warning::x", "a\n::warning::x", "a##[warning]x"):
            with self.subTest(stem), self.assertRaisesRegex(SystemExit, "Rename this file"):
                run(PROOF, files={f"{stem}.derivations.yml": SIDECAR})

    def test_named_path_without_a_sidecar_exits_2(self):
        # A path named on the command line that has no sidecar must not pass as "nothing to check".
        code, out = run(PROOF, args=("chapters/_subfiles/_thm-y.qmd",))
        self.assertEqual(code, 2, out)
        self.assertIn("no sidecar for chapters/_subfiles/_thm-y.qmd", out)
        code, out = run(PROOF, args=("chapters/_subfiles/_thm-x.qmd",))
        self.assertEqual(code, 0, out)
        self.assertIn("12 steps in 1 sidecars", out)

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

    def test_variance_shift_drops_a_constant_only(self):
        # The proof of lds thm-variance-average-fit cites pds thm-variance-shift.
        # Citing the theorem excuses the definitions its proof uses (variance, deviation from the mean).
        shift = r"""$$
\begin{aligned}
\Var{\erf{\predvalf{\predvar}}}
&= \Var{\devof{\predvalf{\predvar}}{\truemeanf{\predvar}}} && (\href{""" + SDS + r"""estimation.html#def-estimation-error}{\text{definition of estimation error}}) \\
&= \Var{\predvalf{\predvar}} && (\href{https://morrison-lab.github.io/pds/variance-covariance.html#thm-variance-shift}{\text{variance of a random variable plus a constant}}) .
\end{aligned}
$$ {#eq-shift}
"""
        sidecar = "displays:\n  eq-shift:\n    lhs: '\\Var{\\erf{\\predvalf{\\predvar}}}'\n"
        code, out = run(shift, sidecar)
        self.assertEqual(code, 0, out)
        self.assertIn("2 steps", out)
        scaled = shift.replace(r"&= \Var{\predvalf{\predvar}} &&", r"&= \Var{2 \predvalf{\predvar}} &&", 1)
        self.assertNotEqual(scaled, shift)
        code, out = run(scaled, sidecar)
        self.assertEqual(code, 1, out)
        self.assertIn("eq-shift, step 2", out)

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
