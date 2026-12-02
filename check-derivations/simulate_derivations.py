# check-one-function-per-file: allow-multiple
"""Check derivations and identities by simulation, for check_derivations.py (lds#3523, step 2).

The step check asks whether each line follows from the one before by the rules it names.
This module asks a different question: is each line true?
It expands only the definitions (the rules marked `definition: true` in
derivations/rules.yml), then evaluates every line under one concrete model,
with simulated training sets and new outcomes, and requires them all to agree.
The results the rules cite (the bias and the average fit, the noise has mean zero,
the decompositions) are never used here, so a wrong rule, or a line that a rule
lets through but is false, fails this check.

The model is regression at one input value x0:
the true mean function is mu(z) = sin(2 pi z) + z,
each training set holds N_TRAIN points with x ~ Uniform(0, 1) and Gaussian noise,
and the fitted model is a straight line by least squares, so its prediction is biased.
Each of N_SETS training sets is crossed with each of N_OUTCOMES new outcomes Y = mu(x0) + noise,
so the training set and the new outcome are independent by construction.

Expectations are averages over these simulated draws, which makes every identity
of expectations (linearity, independence, the decompositions) hold exactly for the
averages, not merely within Monte Carlo error: the averages are themselves the
expectations of the empirical distribution. The new outcomes' noise comes in
plus and minus pairs, so its average is exactly zero and its variance is the
noise variance sigma2. Two lines that agree to 1e-9 of their size are taken as equal.
"""

from __future__ import annotations

import math

import numpy as np
import sympy as sp

X0 = 0.3
N_TRAIN = 8
N_SETS = 300
N_OUTCOMES = 200  # an even number: half are the negatives of the other half
NOISE_SD = 0.5
SEED = 3523
RELATIVE_TOLERANCE = 1e-9

AXES = {"T": 0, "Y": 1}


def true_mean(z):
    return np.sin(2 * math.pi * z) + z


class Model:
    """Simulated training sets (axis 0) crossed with new outcomes (axis 1)."""

    def __init__(self, seed: int = SEED):
        rng = np.random.default_rng(seed)
        x = rng.uniform(0, 1, size=(N_SETS, N_TRAIN))
        y = true_mean(x) + rng.normal(0, NOISE_SD, size=x.shape)
        x_mean = x.mean(axis=1, keepdims=True)
        y_mean = y.mean(axis=1, keepdims=True)
        slope = ((x - x_mean) * (y - y_mean)).sum(axis=1, keepdims=True) / ((x - x_mean) ** 2).sum(axis=1, keepdims=True)
        self.intercept = (y_mean - slope * x_mean).reshape(N_SETS, 1)
        self.slope = slope.reshape(N_SETS, 1)
        half = rng.normal(0, NOISE_SD, size=N_OUTCOMES // 2)
        noise = np.concatenate([half, -half]).reshape(1, N_OUTCOMES)
        self.outcome = true_mean(X0) + noise
        self.noise_variance = float((noise ** 2).mean())

    def fitted(self, z):
        return self.intercept + self.slope * z


class Evaluator:
    """Evaluate a SymPy expression, after its definitions are expanded, on the model's draws."""

    def __init__(self, model: Model):
        self.model = model
        self.symbols = {"x": X0, "sigma2": model.noise_variance, "Y": model.outcome}
        self.functions = {"mu": true_mean, "muhat": model.fitted, "Yhat": model.fitted}

    def value(self, expr: sp.Basic):
        if isinstance(expr, sp.Number):
            return float(expr)
        if isinstance(expr, sp.Symbol):
            if expr.name not in self.symbols:
                raise ValueError(f"the model has no value for {expr.name}")
            return self.symbols[expr.name]
        if isinstance(expr, sp.Add):
            return sum(self.value(a) for a in expr.args)
        if isinstance(expr, sp.Mul):
            return math.prod((self.value(a) for a in expr.args), start=1.0)
        if isinstance(expr, sp.Pow):
            return self.value(expr.args[0]) ** self.value(expr.args[1])
        if isinstance(expr, sp.Function):
            return self.call(expr)
        raise ValueError(f"the model cannot evaluate {expr}")

    def call(self, expr: sp.Function):
        name = type(expr).__name__
        if name == "E":
            body = np.asarray(self.value(expr.args[0]), dtype=float)
            unknown = sorted(str(s) for s in expr.args[1:] if str(s) not in AXES)
            if unknown:
                raise ValueError(f"the simulated model draws no {', '.join(unknown)} to average over")
            axes = tuple(AXES[str(s)] for s in expr.args[1:])
            body = np.broadcast_to(body, np.broadcast_shapes(body.shape, (1, 1)))
            return body.mean(axis=axes, keepdims=True)
        if name in self.functions:
            return self.functions[name](*[self.value(a) for a in expr.args])
        raise ValueError(f"{name} is neither defined in rules.yml nor part of the simulated model")


def definitions(notation) -> list:
    return [r for r in notation.rules.values() if getattr(r, "definition", False)]


def line_values(checker, lines: list[str], evaluator: Evaluator) -> list[np.ndarray]:
    """Each line's value on every simulated draw: a number, or an array over the draws
    for a line that is still random, such as an estimation error."""
    rules = definitions(checker.notation)
    return [np.asarray(evaluator.value(checker.canon(checker.parse(line), rules)), dtype=float) for line in lines]


def first_disagreement(values: list[np.ndarray]) -> int | None:
    """The index of the first line that differs from the one before it on some draw, or None."""
    for i in range(1, len(values)):
        before, after = np.broadcast_arrays(values[i - 1], values[i])
        if not (np.isfinite(before).all() and np.isfinite(after).all()):  # NaN compares false, so it would pass
            return i
        scale = max(1.0, float(np.abs(before).max()), float(np.abs(after).max()))
        if float(np.abs(after - before).max()) > RELATIVE_TOLERANCE * scale:
            return i
    return None


def describe(value: np.ndarray) -> str:
    """A short description of a line's value, for a failure message."""
    if value.size == 1:
        return f"{float(value.reshape(-1)[0]):.6g}"
    return f"a random quantity with mean {float(value.mean()):.6g}"


def split_equation(latex: str) -> list[str]:
    """Split a display on its top-level = signs (outside braces and brackets)."""
    parts, depth, start = [], 0, 0
    for i, char in enumerate(latex):
        if char in "{([":
            depth += 1
        elif char in "})]":
            depth -= 1
        elif char == "=" and depth == 0:
            parts.append(latex[start:i])
            start = i + 1
    parts.append(latex[start:])
    return [p.strip().rstrip(".,").strip() for p in parts]
