# check-one-function-per-file: allow-multiple
"""Find numbers given to a model's settings in code (gha#1428).

``LogisticRegression(C=1e6)`` switches off a penalty, and ``max_depth=4`` fixes
how flexible a tree is. Each is an analysis choice, as a bin width is.

Some names mean a model setting anywhere (``n_estimators``). Others have
everyday uses (``alpha`` is transparency in a plot, ``k`` any count), so they
count only in a call whose name says that it fits or describes a model, and not
that it draws one (``plot_knn``). A ``list()`` or ``dict()`` of settings is read
as part of the call around it. A seed and a value that the code computes or
tunes never count.
"""

import re
from typing import List

CLEAR = ("n_estimators|max_depth|n_neighbors|learning_rate|learn_rate|epochs|min_samples_leaf|min_samples_split"
         "|tree_depth|cost_complexity|num_round|nrounds|hidden_units|weight_decay"
         r"|num\.trees|n\.trees|max\.depth|interaction\.depth")
SHARED = "C|alpha|lambda|lambda_|penalty|k|eta|neighbors|trees|ntree|mtry|min_n|mixture|gamma|cost|degree"
MODEL_CALL_RE = re.compile(
    r"Regress|Classif|Ridge|Lasso|ElasticNet|SV[CR]\b|SGD|Boost|boost_tree|^NuSV|MultinomialNB|BernoulliNB"
    r"|glmnet|knn|kNN|kmeans|KMeans|nearest_neighbor|ksvm|\bsvm|svm_|xgb|lightgbm|\bgbm|rpart|ranger"
    r"|rand(?:om)?_?[Ff]orest|decision_tree|linear_reg|logistic_reg|multinom_reg|poisson_reg|\bmlp\b|PolynomialFeatures|\bpoly\b")
DRAW_CALL_RE = re.compile(r"plot|draw|scatter|geom|fig", re.I)
CONTAINERS = ("", "list", "dict", "c")
TOKEN_RE = re.compile(
    r"(?:(?<![\w.:])(?P<call>[\w.:]+)[ \t]*)?(?P<open>[(\[{])|(?P<close>[)\]}])"
    rf"|(?<![\w.$])(?P<name>{CLEAR}|{SHARED})[ \t]*=[ \t]*(?=-?\.?\d)")
CLEAR_RE = re.compile(CLEAR)
TEXT_BLOCK_RE = re.compile(r"\"{3}|'{3}")
STRING_RE = re.compile(r"\"[^\"]*\"|'[^']*'")


class Settings:
    """Reads one code chunk line by line, keeping track of the open calls."""

    def __init__(self) -> None:
        # For each open bracket, the call it belongs to; list() and dict() take the outer one.
        self.calls: List[str] = []
        self.in_text = False  # inside a triple-quoted string

    def fits_a_model(self) -> bool:
        """Whether the innermost open call is a model's."""
        call = self.calls[-1]
        return bool(MODEL_CALL_RE.search(call)) and not DRAW_CALL_RE.search(call)

    def read(self, line: str) -> List[str]:
        """The name of each model setting that the line gives a number."""
        if len(TEXT_BLOCK_RE.findall(line)) % 2:
            self.in_text = not self.in_text
            return []
        if self.in_text:
            return []
        # Emptying the strings first keeps a "#" or a bracket in one from counting.
        code = STRING_RE.sub('""', line).split("#")[0]
        found = []
        for m in TOKEN_RE.finditer(code):
            if m.group("open"):
                call = m.group("call") or ""
                self.calls.append(self.calls[-1] if call in CONTAINERS and self.calls else call)
            elif m.group("close"):
                if self.calls:
                    self.calls.pop()
            elif self.calls and (CLEAR_RE.fullmatch(m.group("name")) or self.fits_a_model()):
                found.append(m.group("name"))
        return found
