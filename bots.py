"""Run every bot through history, tune on 2025, then bet fake coins on a test year."""
import argparse
import json
import math
import random
from pathlib import Path

import lightgbm as lgb
import numpy as np
from sklearn.linear_model import LogisticRegression

import data
import history
from ratings import PlayerRatings, RoundElo, TeamElo

MODELS = {"Elo": TeamElo, "Rounds": RoundElo, "Players": PlayerRatings}
SETTINGS = Path(__file__).parent / "settings.json"
TUNE, TUNE_FROM = 2025, 2024


def is_main(m):
    """Scored and bet on: the top VCT leagues. Other matches are only learned from."""
    return m.get("main", True)


def logloss(p, y):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def run(model, series):
    out = np.empty(len(series))
    for i, m in enumerate(series):
        out[i] = model.predict(m)
        model.learn(m)
    return out


def search(cls, past, mask, tries, rng):
    """Random search: step away from the best settings so far, in smaller and smaller steps."""
    y = np.array([m["a_won"] for m in past])
    score = lambda s: logloss(run(cls(**s), past), y)[mask].mean()
    start = {k: cls().__dict__[k] for k in cls.grid}
    top = score(start), start
    for i in range(tries):
        w = 0.25 * (1 - 0.85 * i / tries)
        s = dict(top[1])
        for k in rng.sample(list(cls.grid), rng.randint(1, min(3, len(cls.grid)))):
            lo, hi = cls.grid[k]
            s[k] = round(min(hi, max(lo, s[k] + rng.gauss(0, w) * (hi - lo))), 4)
        top = min(top, (score(s), s), key=lambda t: t[0])
    return top


def tune(series, tries, first=TUNE_FROM, last=TUNE, save=True, low=None):
    """Scored on the years first to last only: 2026 is never loaded here.
    low: the series the Open bot learns from (with GRID round scores), if not the same."""
    past = [m for m in series if m["year"] <= last]
    recent, main = np.array([m["year"] >= first for m in past]), np.array([is_main(m) for m in past])
    rng, best = random.Random(0), {}
    for name, cls in MODELS.items():
        ll, best[name] = search(cls, past, recent & main, tries, rng)
        print(f"{name:8} {first}-{last} log loss {ll:.4f}  {best[name]}", flush=True)
    past = [m for m in low if m["year"] <= last] if low else past  # the Open bot is for Challengers and qualifiers
    recent, main = np.array([m["year"] >= first for m in past]), np.array([is_main(m) for m in past])
    if (recent & ~main).any():
        ll, best["Open"] = search(RoundElo, past, recent & ~main, tries, rng)
        print(f"{'Open':8} {first}-{last} log loss {ll:.4f}  {best['Open']}", flush=True)
    if save:
        SETTINGS.write_text(json.dumps(best, indent=1))
    return best


def features(series, settings):
    models = {n: c(**settings.get(n, {})) for n, c in MODELS.items()}
    form, meet, probs, X = {}, {}, {n: [] for n in models}, []
    for m in series:
        pl = models["Players"]
        for n, mod in models.items():
            probs[n].append(mod.predict(m))
        fa, fb = form.get(m["a"], [0.5]), form.get(m["b"], [0.5])
        pair = tuple(sorted((m["a"], m["b"])))
        h = meet.get(pair, 0) * (1 if pair[0] == m["a"] else -1)
        # every feature flips sign when the teams are swapped
        X.append([models["Elo"].diff(m), models["Rounds"].diff(m), pl.diff(m),
                  pl.region_of(m["a"]) - pl.region_of(m["b"]),
                  pl.experience(pl.lineup(m, "a")) - pl.experience(pl.lineup(m, "b")),
                  np.mean(fa[-8:]) - np.mean(fb[-8:]), h])
        if m["a_won"] is None:
            continue  # not played yet
        for mod in models.values():
            mod.learn(m)
        won, lost = sum(g["a"] for g in m["games"]), sum(g["b"] for g in m["games"])
        form.setdefault(m["a"], []).append(won / (won + lost))
        form.setdefault(m["b"], []).append(lost / (won + lost))
        meet[pair] = meet.get(pair, 0) + (1 if (m["a_won"] == 1) == (pair[0] == m["a"]) else -1)
    return np.array(X), {n: np.array(p) for n, p in probs.items()}


def logit(p):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p))


def stack(X, probs, y, tr, te):
    """Bots that learn from the other bots. tr: matches to learn from, te: matches to predict."""
    team = 1 / (1 + np.exp(-(logit(probs["Rounds"]) + logit(probs["Players"])) / 2))
    X = np.column_stack([logit(probs["Rounds"]), logit(probs["Players"]), X[:, 3:]])
    Xs, ys = np.vstack([X[tr], -X[tr]]), np.r_[y[tr], 1 - y[tr]]
    sd = Xs.std(0) + 1e-9
    lr = LogisticRegression(C=0.01, fit_intercept=False).fit(Xs / sd, ys)
    gb = lgb.LGBMClassifier(n_estimators=60, learning_rate=0.04, num_leaves=4, min_child_samples=100,
                            subsample=0.7, subsample_freq=1, reg_lambda=10, random_state=0, verbose=-1)
    gb.fit(Xs, ys)
    f = lambda Z: (gb.predict_proba(Z)[:, 1] + 1 - gb.predict_proba(-Z)[:, 1]) / 2
    return {"Average": team[te], "Logistic": lr.predict_proba(X[te] / sd)[:, 1], "LightGBM": f(X[te])}


def market(probs, y, coins=1000.0, stake=1.0):
    """Everyone bets `stake` of their coins, split over the two sides. With stake=1 they put all their coins on the two sides in proportion to their own probability.

    The price is the coin-weighted average, so coins only move between bots, and
    log(coins of bot 1 / coins of bot 2) is exactly their difference in total log loss.
    """
    names = list(probs)
    P = np.clip(np.array([probs[n] for n in names]), 0.01, 0.99)
    w, path = np.full(len(names), coins), []
    for i, won in enumerate(y):
        p = P[:, i] if won else 1 - P[:, i]
        w = w * (1 - stake + stake * p / (w @ p / w.sum()))
        path.append(w.copy())
    return names, np.array(path)


def report(series, test, settings=None):
    settings = settings or (json.loads(SETTINGS.read_text()) if SETTINGS.exists() else {})
    series = [m for m in series if m["year"] <= test]
    years = np.array([m["year"] for m in series])
    y = np.array([m["a_won"] for m in series])
    X, probs = features(series, settings)
    main = np.array([is_main(m) for m in series])
    te = main & (years == test)
    bots = {"Coin flip": np.full(te.sum(), 0.5)} | {n: p[te] for n, p in probs.items()} | stack(X, probs, y, main & (years >= 2023) & (years < test), te)
    yt = y[te]
    names, path = market(bots, yt, stake=0.25)
    coins = dict(zip(names, path[-1]))
    rng = np.random.default_rng(0)
    idx = rng.integers(0, len(yt), (4000, len(yt)))
    base = logloss(bots["Elo"], yt)
    print(f"\n{test}: {len(yt)} series")
    print(f"{'bot':10} {'right':>6} {'logloss':>8}  {'vs Elo (95% range)':>26} {'coins':>7}")
    for n in sorted(names, key=lambda n: -coins[n]):
        ll = logloss(bots[n], yt)
        d = (ll - base)[idx].mean(1)
        acc = "  -  " if n == "Coin flip" else f"{((bots[n] > .5) == yt).mean():.1%}"
        print(f"{n:10} {acc:>6} {ll.mean():8.4f}  {(ll-base).mean():+.4f} ({np.quantile(d,.025):+.4f},{np.quantile(d,.975):+.4f}) {coins[n]:7.0f}")
    return [m for m in series if m["year"] == test and is_main(m)], bots, names, path


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--tune", type=int, default=0, metavar="TRIES")
    ap.add_argument("--year", type=int, default=2025)
    ap.add_argument("--kaggle-only", action="store_true", help="leave out Challengers and qualifiers")
    a = ap.parse_args()
    H = None if a.kaggle_only else history.load()
    S = data.load() if a.kaggle_only else history.without_grid(H)
    if a.tune:
        tune(S, a.tune, low=H)  # live, the Open bot sees GRID's round scores
    report(S, a.year)
