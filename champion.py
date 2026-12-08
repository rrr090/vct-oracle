"""The Champion: LightGBM (strong.py), the network (net.py) and the Solver (solver.py), averaged.

uv run python champion.py 2026    replay one year, trained only on earlier years
"""
import argparse
import json
import warnings

import numpy as np

import bots
import history
import net
import solver
import strong


def mix(*many):
    return net.mix(many)


def replay(series, year, settings, seeds=5):
    """Every bot's chances for the top-league series of one year: (positions, {bot: chances})."""
    series = [m for m in series if m["year"] <= year]
    want = [i for i, m in enumerate(series) if m["main"] and m["year"] == year]
    d = strong.Data(series, settings)
    out = {"Average": 1 / (1 + np.exp(-d.X[want][:, d.names.index("p_average")]))}
    out["Strong"] = strong.replay(d, strong.BEST, year, year)[want]
    solved = solver.replay(series, lambda m: m["main"] and m["year"] == year)
    out["Solver"] = np.array([solved[i] for i in want])
    job = net.Job(series, start=settings)
    p = net.mix([job.chances(job.train(net.SETUP, year, s), net.SETUP) for s in range(seeds)])
    by_id = {m["id"]: x for m, x in zip(job.series, p)}
    out["Network"] = np.array([by_id.get(series[i]["id"], np.nan) for i in want])
    out["Champion"] = mix(out["Strong"], out["Network"], out["Solver"])
    return [series[i] for i in want], out


def forecast(done, upcoming, settings):
    """{bot: chances} for upcoming series whose lineups are filled in."""
    series = done + upcoming
    d = strong.Data(series, settings)
    out = {"Strong": strong.fit(d, strong.BEST, d.known, d.day.max())(d.X[len(done):])}
    s = solver.Solver(done)
    s.solve(done[-1]["date"].timestamp() / 86400 + 1)
    out["Solver"] = np.array([s.predict(m) for m in upcoming])
    if net.SAVED.exists():
        chance = net.forecast(done, upcoming)
        out["Network"] = np.array([chance[m["id"]] for m in upcoming])
    out["Champion"] = mix(*out.values())
    return out


def report(matches, out):
    y = np.array([m["a_won"] for m in matches])
    base = bots.logloss(out["Average"], y)
    pick = np.random.default_rng(0).integers(0, len(y), (4000, len(y)))
    print(f"{len(y)} series\n{'bot':10} {'log loss':>8} {'right':>6}  vs Average (95% range)")
    for name, p in out.items():
        gap = bots.logloss(p, y) - base
        lo, hi = np.quantile(gap[pick].mean(1), [.025, .975])
        print(f"{name:10} {bots.logloss(p, y).mean():8.4f} {((p > .5) == y).mean():6.1%}  {gap.mean():+.4f} ({lo:+.4f} to {hi:+.4f})")
    p = out["Champion"]
    sure = np.maximum(p, 1 - p)
    print("\nChampion, confidence and reality")
    for lo, hi in [(.5, .55), (.55, .6), (.6, .65), (.65, .7), (.7, .8), (.8, 1)]:
        k = (sure >= lo) & (sure < hi)
        if k.any():
            print(f"  said {lo:.0%}-{hi:.0%}: {k.sum()} series, said {sure[k].mean():.0%}, right {((p > .5) == y)[k].mean():.0%}")


if __name__ == "__main__":
    warnings.filterwarnings("ignore")
    ap = argparse.ArgumentParser()
    ap.add_argument("year", type=int)
    ap.add_argument("--settings", default=str(bots.SETTINGS))
    a = ap.parse_args()
    report(*replay(history.without_grid(history.load()), a.year, json.load(open(a.settings))))
