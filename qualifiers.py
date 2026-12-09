"""Challengers and qualifier matches: the Open bot and the Solver averaged, plus an edge for experienced players.

Ratings treat a newcomer as average, but in smaller leagues a player with few pro maps is usually weaker.
Tested on 2025, refitted each quarter on earlier matches only: log loss 0.6133 -> 0.6084 (95%: -0.0077 to -0.0021).
2024 had too little player history to tell. The edge is capped: a bigger gap than about 20 maps against none told us nothing more.

uv run python qualifiers.py    refit the two numbers in FIT on every match since 2025 (a few minutes)
"""
import json
import math
from collections import Counter

import numpy as np
from sklearn.linear_model import LogisticRegression

import bots
import history
import solver
from ratings import RoundElo

FIT = {"scale": 0.7711, "experience": 0.2062}  # fitted on 2025-2026, see fit()
CAP = 3.0  # about 20 maps against none
SPREAD = 1.7  # the Solver's spread for these matches


def maps_played(done):
    """How many maps each player has played in everything we know."""
    n = Counter()
    for m in done:
        for s in "ab":
            n.update({p: len(m["games"]) for p in m["p" + s] or []})
    return n


def edge(maps, pa, pb):
    """Team A's experience minus team B's: the average of log(1 + maps) over each five."""
    side = lambda five: sum(math.log1p(maps[p]) for p in five) / len(five) if five else 0.0
    return max(-CAP, min(CAP, side(pa or []) - side(pb or [])))  # past this, more experience told us nothing more


def chance(p_open, p_solver, gap, fit=FIT):
    z = (bots.logit(p_open) + bots.logit(p_solver)) / 2
    return 1 / (1 + np.exp(-(fit["scale"] * z + fit["experience"] * gap)))


def replay(series, first_year):
    """(Open, Solver, experience edge, result) for every smaller-league match from first_year on, each from
    earlier matches only. Lineups are each team's last known five, like before a real match."""
    st = json.loads(bots.SETTINGS.read_text())
    p_open = bots.run(RoundElo(**st["Open"]), series)
    s, five, maps, last, rows = solver.Solver(series, solver.SETUP | {"spread": SPREAD}), {}, Counter(), None, []
    for i, m in enumerate(series):
        if not m["top"] and m["year"] >= first_year:
            day = int(m["date"].timestamp() // 86400)
            if day != last:
                s.solve(day)
                last = day
            pa, pb = five.get(m["a"]), five.get(m["b"])
            rows.append((p_open[i], s.predict(m | {"pa": pa, "pb": pb}), edge(maps, pa, pb), m["a_won"]))
        for x in "ab":
            if m["p" + x]:
                five[m[x]] = m["p" + x]
                maps.update({p: len(m["games"]) for p in m["p" + x]})
    return np.array(rows, float)


def fit(rows):
    o, q, g, y = rows.T
    z = (bots.logit(o) + bots.logit(q)) / 2
    X = np.c_[z, g]
    lr = LogisticRegression(C=0.05, fit_intercept=False).fit(np.r_[X, -X], np.r_[y, 1 - y])  # both sides: no home team
    return {"scale": round(float(lr.coef_[0][0]), 4), "experience": round(float(lr.coef_[0][1]), 4)}


if __name__ == "__main__":
    rows = replay(history.load(), 2025)
    new = fit(rows)
    o, q, g, y = rows.T
    for name, f in (("old", FIT), ("new", new)):
        p = chance(o, q, g, f)
        print(f"{name} {f}: log loss {bots.logloss(p, y).mean():.4f} on {len(y)} matches (fitted on them, so a bit flattering)")
    print("plain Open + Solver:", f"{bots.logloss(chance(o, q, g, {'scale': 1, 'experience': 0}), y).mean():.4f}")
