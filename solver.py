"""The Solver bot: finds the strengths of all players and teams that best explain past matches.

Elo nudges ratings after each match. This solves for everyone at once, as of a given day, and recent
matches count most: a match's weight halves every `half` days.
"""
import numpy as np
import scipy.sparse as sp
from scipy.optimize import minimize

from ratings import series_prob, sigmoid

SETUP = {"half": 280, "team": 0.5, "player": 3.0, "margin": 0.9, "low": 0.8, "spread": 1.35}
PLAYER = 5 ** -0.5  # so that five players together weigh about as much as their team


def parts(m):
    """Whose strengths decide this match: [(name, +1 for side A or -1 for side B)]."""
    out = []
    for s, sign in (("a", 1.0), ("b", -1.0)):
        out.append(("team " + m[s], sign))
        if m["pa"] and m["pb"]:
            out += [("player " + p, sign * PLAYER) for p in m["p" + s]]
    return out


class Solver:
    def __init__(self, series, c=SETUP):
        """series: all played matches, in date order."""
        self.c, self.column = c, {}
        self.series = [m for m in series if m["a_won"] is not None and m["games"]]
        row, col, val = [], [], []
        for i, m in enumerate(self.series):
            for name, sign in parts(m):
                row.append(i), col.append(self.column.setdefault(name, len(self.column))), val.append(sign)
        self.X = sp.csr_matrix((val, (row, col)), shape=(len(self.series), len(self.column)))
        self.day = np.array([m["date"].timestamp() / 86400 for m in self.series])
        self.weight = np.array([len(m["games"]) * (1 if m["top"] else c["low"]) for m in self.series])
        self.target = np.array([np.mean([(1 - c["margin"]) * (g["a"] > g["b"]) + c["margin"] * min(1, max(0, 0.5 + (g["a"] - g["b"]) / 26))
                                         for g in m["games"]]) for m in self.series])
        self.pull = np.array([c["player"] if n.startswith("player") else c["team"] for n in self.column])  # towards average
        self.strength = np.zeros(len(self.column))

    def solve(self, day):
        """Strengths as of this day (days since 1970), from earlier matches only."""
        w = self.weight * 0.5 ** ((day - self.day) / self.c["half"])
        use = (self.day < day) & (w > 0.02)
        X = self.X[use]
        who = np.unique(X.indices)
        X, w, t, pull = X[:, who], w[use], self.target[use], self.pull[who]

        def wrong(s):  # how badly strengths s explain the results, and in which direction to change them
            z = X @ s
            return (w * (np.logaddexp(0, z) - t * z)).sum() + (pull * s * s).sum() / 2, X.T @ (w * (1 / (1 + np.exp(-z)) - t)) + pull * s

        best = minimize(wrong, self.strength[who], jac=True, method="L-BFGS-B", options={"maxiter": 60, "ftol": 1e-7}).x
        self.strength = np.zeros(len(self.column))
        self.strength[who] = best

    def predict(self, m):
        gap = sum(sign * self.strength[self.column[name]] for name, sign in parts(m) if name in self.column)
        return series_prob(sigmoid(self.c["spread"] * gap), m["wins_needed"])


def replay(series, wanted, c=SETUP):
    """Chances for the series where wanted(m) is true, each from matches before that day: {position: chance}."""
    solver, out, last = Solver(series, c), {}, None
    for i, m in enumerate(series):
        if wanted(m):
            day = int(m["date"].timestamp() // 86400)
            if day != last:
                solver.solve(day)
                last = day
            out[i] = solver.predict(m)
    return out
