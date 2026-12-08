"""The strong model: learns from the inputs in features.py. Compare versions with: uv run python strong.py

Like in real use, it is retrained before each quarter on everything played so far. Settings are chosen
on 2023-2024 and then tested on 2025.
"""
import json
import random
import sys
import warnings

import lightgbm as lgb
import numpy as np
from sklearn.linear_model import LogisticRegression

import bots
import features
import history

BLEND = ["p_average", "p_rounds", "p_players", "p_elo", "p_open", "p_quick", "long"]  # the rating bots' opinions
BEST = {"kind": "trees", "extra": False, "old": 1, "low": 0.1, "half": 3, "leaves": 15, "leaf": 150, "trees": 15}  # won on 2023-24


def sigmoid(z):
    return 1 / (1 + np.exp(-z))


class Data:
    def __init__(self, series, settings):
        self.X, self.names = features.build(series, settings)
        self.y = np.array([m["a_won"] or 0 for m in series])
        self.year = np.array([m["year"] for m in series])
        self.day = np.array([m["date"].timestamp() / 86400 for m in series])
        self.quarter = np.array([m["date"].year * 4 + (m["date"].month - 1) // 3 for m in series])
        self.modern = np.array([m["main"] and m["year"] >= 2023 for m in series])  # today's partnered leagues
        self.top = np.array([m["top"] for m in series])
        self.known = np.isfinite(self.X[:, 0]) & np.array([m["a_won"] is not None for m in series])

    def columns(self, c):
        return [i for i, n in enumerate(self.names) if n in BLEND or c["extra"] is True or (c["extra"] == "stats" and n.endswith(("_fast", "_slow")))]


def fit(d, c, train, start):
    """Returns a function: rows of X -> chance that team A wins."""
    cols, A, y = d.columns(c), d.X[train], d.y[train]
    w = np.where(d.modern[train], 1, np.where(d.top[train], c["old"], c["low"])) * 0.5 ** ((start - d.day[train]) / 365 / c["half"])
    A, y, w = np.vstack([A, -A])[:, cols], np.r_[y, 1 - y], np.r_[w, w]  # every match seen from both sides
    if c["kind"] == "logistic":
        sd = A.std(0) + 1e-9
        model = LogisticRegression(C=c["C"], fit_intercept=False, max_iter=1000).fit(A / sd, y, sample_weight=w)
        return lambda X: sigmoid((X[:, cols] / sd) @ model.coef_[0])
    first = d.names.index("p_average")  # start from the Average bot, learn only corrections
    sign = np.r_[np.ones(train.sum()), -np.ones(train.sum())]
    params = {"objective": "binary", "learning_rate": 0.03, "num_leaves": c["leaves"], "min_data_in_leaf": c["leaf"], "lambda_l2": 10,
              "feature_fraction": 0.5, "bagging_fraction": 0.7, "bagging_freq": 1, "verbose": -1, "seed": 0, "num_threads": 6}
    model = lgb.train(params, lgb.Dataset(A, y, weight=w, init_score=np.tile(d.X[train][:, first], 2) * sign), c["trees"])
    return lambda X: sigmoid(X[:, first] + (model.predict(X[:, cols], raw_score=True) - model.predict(-X[:, cols], raw_score=True)) / 2)


def replay(d, c, first, last):
    """Predictions for the modern top leagues, each made with a model that had only seen earlier quarters."""
    p = np.full(len(d.y), np.nan)
    for q in range(first * 4, (last + 1) * 4):
        test = d.known & d.modern & (d.quarter == q)
        if test.any():
            p[test] = fit(d, c, d.known & (d.quarter < q), d.day[test].min())(d.X[test])
    return p


def options(tries, rng):
    for _ in range(tries):
        c = {"extra": rng.choice([False, "stats", True]), "old": rng.choice([0.03, 0.1, 0.3, 1]), "low": rng.choice([0, 0.03, 0.1, 0.3]),
             "half": rng.choice([1, 3, 9])}
        yield c | {"kind": "logistic", "C": rng.choice([1e-4, 3e-4, 1e-3, 3e-3, 1e-2])}
        yield c | {"kind": "trees", "leaves": rng.choice([3, 8, 15]), "leaf": rng.choice([50, 150, 400]), "trees": rng.choice([15, 30, 80])}


def compare(d, tries=60):
    pick, test = [d.known & d.modern & np.isin(d.year, y) for y in ([2023, 2024], [2025])]
    score = lambda p, mask: bots.logloss(p[mask], d.y[mask])
    average = sigmoid(d.X[:, d.names.index("p_average")])
    print(f"Average bot: 2023-24 {score(average, pick).mean():.4f}, 2025 {score(average, test).mean():.4f}")
    tried = sorted(((score(replay(d, c, 2023, 2024), pick).mean(), i, c) for i, c in enumerate(options(tries, random.Random(2)))))
    for kind in ("logistic", "trees"):
        for extra in (False, "stats", True):
            got = [t for t in tried if t[2]["kind"] == kind and t[2]["extra"] == extra]
            print(f"{kind:8} extra={extra!s:6} best {got[0][0]:.4f} median {np.median([t[0] for t in got]):.4f}  {got[0][2]}")
    for kind in ("logistic", "trees"):
        c = next(t[2] for t in tried if t[2]["kind"] == kind)
        p = replay(d, c, 2025, 2025)
        gap = score(p, test) - score(average, test)
        spread = gap[np.random.default_rng(0).integers(0, len(gap), (4000, len(gap)))].mean(1)
        print(f"2025 test, best {kind}: log loss {score(p, test).mean():.4f}, {((p > .5) == d.y)[test].mean():.1%} right, "
              f"vs Average {gap.mean():+.4f} ({np.quantile(spread, .025):+.4f} to {np.quantile(spread, .975):+.4f})  {c}")


if __name__ == "__main__":
    warnings.filterwarnings("ignore")
    settings = json.load(open(sys.argv[1])) if len(sys.argv) > 1 else json.loads(bots.SETTINGS.read_text())
    compare(Data(history.without_grid(history.load()), settings))
