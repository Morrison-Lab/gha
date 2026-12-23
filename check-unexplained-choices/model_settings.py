# check-one-function-per-file: allow-multiple
"""Find numbers given to a model's settings in code (gha#1428).

``LogisticRegression(C=1e6)`` switches off a penalty, and ``max_depth=4`` fixes
how flexible a tree is. Each is an analysis choice, as a bin width is.

Some names mean a model setting anywhere (``n_estimators``). Others have
everyday uses (``alpha`` is transparency in a plot, ``k`` any count), so they
count only in a call whose name says that it fits or describes a model. A seed
and a value that the code computes or tunes never count.
"""

import re
from typing import List, Tuple

CLEAR = ("n_estimators|max_depth|n_neighbors|learning_rate|learn_rate|epochs|min_samples_leaf|min_samples_split"
         "|tree_depth|cost_complexity|num_round|nrounds|hidden_units|weight_decay")
SHARED = "C|alpha|lambda|lambda_|penalty|k|eta|neighbors|trees|ntree|mtry|min_n|mixture|gamma|cost|degree"
MODEL_CALL_RE = re.compile(
    r"Regress|Classif|Ridge|Lasso|ElasticNet|SV[CR]\b|SGD|Boost|boost_tree|^NuSV|MultinomialNB|BernoulliNB"
    r"|glmnet|knn|kNN|kmeans|KMeans|nearest_neighbor|ksvm|\bsvm|svm_|xgb|lightgbm|\bgbm|rpart|ranger"
    r"|rand(?:om)?_?[Ff]orest|decision_tree|linear_reg|logistic_reg|multinom_reg|poisson_reg|\bmlp\b")
TOKEN_RE = re.compile(
    r"(?<![\w.:])(?P<call>[\w.:]+)?[ \t]*(?P<open>[(\[{])|(?P<close>[)\]}])"
    rf"|(?<![\w.$])(?P<name>{CLEAR}|{SHARED})[ \t]*=[ \t]*(?=-?\.?\d)")
CLEAR_RE = re.compile(CLEAR)
STRING_RE = re.compile(r"\"[^\"]*\"|'[^']*'")


class Settings:
    """Reads one code chunk line by line, keeping track of the open calls."""

    def __init__(self) -> None:
        self.calls: List[str] = []

    def read(self, line: str) -> List[Tuple[int, str]]:
        """``(offset, name)`` of each model setting that the line gives a number."""
        # Emptying the strings first keeps a "#" or a bracket in one from counting.
        code = STRING_RE.sub(lambda m: '"' + " " * (len(m.group()) - 2) + '"', line).split("#")[0]
        found = []
        for m in TOKEN_RE.finditer(code):
            if m.group("open"):
                self.calls.append(m.group("call") or "")
            elif m.group("close"):
                if self.calls:
                    self.calls.pop()
            elif self.calls and (CLEAR_RE.fullmatch(m.group("name")) or MODEL_CALL_RE.search(self.calls[-1])):
                found.append((m.start(), m.group("name")))
        return found
