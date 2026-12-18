"""Predict upcoming VCT matches and keep score.

uv run --env-file .env predict.py            download new results and rosters, then predict
uv run --env-file .env predict.py --offline  use what is already saved

Every prediction goes into predictions.csv with the time it was made. Only the last one made before
the match starts counts, and lines are never edited.
"""
import argparse
import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

import bots
import champion
import collect
import history
import qualifiers
import solver
from ratings import RoundElo

LOG = Path(__file__).parent / "predictions.csv"
COLS = ["made", "match", "starts", "tournament", "round", "team_a", "team_b", "bot", "p_a"]


def saved():
    return list(csv.DictReader(LOG.open(encoding="utf-8"))) if LOG.exists() else []


def wanted(m, now):
    return m["status"] == "not_started" and m["date"] > now and m["tournament"].startswith("VCT")


def pick_five(roster, last, maps):
    """Rosters also list coaches and substitutes: take last match's players first, then the most experienced."""
    known = sorted(roster, key=lambda p: (p not in last, -maps[p], p))
    return known[:5]


def lineups(done, db):
    """Each team's likely five: today's PandaScore roster. If that is nearly empty, the last lineup without
    the players who now play for another top team. Can be fewer than five while rosters are being announced."""
    last, maps, top = {}, Counter(), set()
    for m in done:
        for side in "ab":
            if m["p" + side]:
                last[m[side]] = m["p" + side]
                maps.update({p: len(m["games"]) for p in m["p" + side]})
            if m["main"] and m["year"] >= done[-1]["year"] - 1:
                top.add(m[side])
    roster = {f"ps{tid}": {history.player(p["name"]) for p in json.loads(text)["players"] if p.get("active", True)}
              for tid, text in db.execute("select id, json from team")}
    home = {p: t for t in top for p in roster.get(t, ())}
    out, sure = {}, set()
    for t in last.keys() | roster.keys():
        names = roster.get(t, set())
        if len(names) >= 5:
            sure.add(t)
        if len(names) < 3:
            names = names | {p for p in last.get(t, []) if home.get(p, t) == t}
        out[t] = pick_five(names, last.get(t, []), maps)
    return out, sure


def forecast(done, upcoming, db, fives=None):
    """Win chance of team A for each match: {match id: {bot: chance}}.
    fives: {match id: (five of A, five of B)} for matches whose real lineups are known (lineup.py); others use lineups()."""
    settings, out, fives = json.loads(bots.SETTINGS.read_text()), {}, fives or {}
    five, _ = lineups(done, db)
    top, low = [m for m in upcoming if m["top"]], [m for m in upcoming if not m["top"]]
    if low:
        opener, solved = RoundElo(**settings["Open"]), solver.Solver(done, solver.SETUP | {"spread": qualifiers.SPREAD})
        maps = qualifiers.maps_played(done)
        for m in done:
            opener.learn(m)
        solved.solve(done[-1]["date"].timestamp() / 86400 + 1)
        for m in low:
            pa, pb = fives.get(m["id"], (five.get(m["a"]), five.get(m["b"])))
            m = m | {"pa": pa, "pb": pb}
            two = {"Open": opener.predict(m), "Solver": solved.predict(m)}
            gap = qualifiers.edge(maps, m["pa"], m["pb"])
            out[m["id"]] = two | {"Champion": float(qualifiers.chance(two["Open"], two["Solver"], gap))}
    if top:
        done = history.without_grid(done)
        five, _ = lineups(done, db)  # the top-league models never saw GRID, so their lineups shouldn't come from it either
        full = lambda t: five.get(t, [])[:] + [f"?{t}-{i}" for i in range(5 - len(five.get(t, [])))]  # unknown players count as newcomers
        top = [m | dict(zip(("pa", "pb"), fives.get(m["id"], (full(m["a"]), full(m["b"]))))) for m in top]
        series = done + top
        _, probs = bots.features(series, settings)
        rounds, players = probs["Rounds"][len(done):], probs["Players"][len(done):]
        every = {"Elo": probs["Elo"][len(done):], "Average": champion.mix(rounds, players)} | champion.forecast(done, top, settings)
        for i, m in enumerate(top):
            out[m["id"]] = {n: float(p[i]) for n, p in every.items()}
    return out


def predict(done, upcoming, db, now):
    todo = sorted((m for m in upcoming if wanted(m, now)), key=lambda m: m["date"])
    chances = forecast(done, todo, db)
    played = Counter(t for m in done for t in (m["a"], m["b"]))
    last, rows = {(r["match"], r["bot"]): r for r in saved()}, []
    for m in todo:
        c = chances[m["id"]]
        p = c["Champion"]
        note = "" if min(played[m["a"]], played[m["b"]]) >= 10 else "  (few matches known)"
        print(f"{m['date']:%d %b %H:%M} UTC  {m['a_name']} {p:.0%} - {1 - p:.0%} {m['b_name']}{note}")
        for bot, p in c.items():
            row = [now.isoformat(timespec="seconds"), m["id"], m["date"].isoformat(), m["tournament"], m["type"],
                   m["a_name"], m["b_name"], bot, f"{p:.3f}"]
            old = last.get((str(m["id"]), bot))
            if not old or (old["p_a"], old["starts"], old["team_a"]) != (row[8], row[2], row[5]):
                rows.append(dict(zip(COLS, row)))
    new = not LOG.exists()
    with LOG.open("a", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, COLS)
        if new:
            w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} new predictions saved")


def counted(done, rows):
    """The predictions that count: {bot: {match id: (chance of team A, did team A win)}}."""
    results, out = {str(m["id"]): m for m in done}, {}
    for r in rows:
        m = results.get(r["match"])
        if m and datetime.fromisoformat(r["made"]) < m["date"]:  # real start time, not the planned one
            p = float(r["p_a"])
            out.setdefault(r["bot"], {})[r["match"]] = (p if r["team_a"] == m["a_name"] else 1 - p, m["a_won"])
    return out


def score(done):
    for bot, got in counted(done, saved()).items():
        p, y = np.array(list(got.values())).T
        print(f"{bot} so far: {len(y)} matches, {((p > .5) == y).mean():.0%} right, "
              f"log loss {bots.logloss(p, y).mean():.3f} (coin flip 0.693)")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # team names the Windows console can't print
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true")
    offline = ap.parse_args().offline
    db = collect.open_db()
    if not offline:
        collect.results(db)
        try:
            collect.grid_list(db)
            collect.details(db, 100)
            collect.rounds(db, 40)  # round by round, for the replays on the page
        except Exception as e:  # nice to have: predict without it
            print(f"GRID skipped: {e}")
    done, upcoming = history.load(upcoming=True)
    now = datetime.now(timezone.utc)
    if not offline:
        ids = {int(m[s][2:]) for m in upcoming if wanted(m, now) for s in "ab"}
        ids |= {int(m[s][2:]) for m in done if m["main"] and m["year"] >= now.year - 1 for s in "ab"}
        collect.teams(db, ids)
        collect.brackets(db, {m["tournament_id"] for m in upcoming if wanted(m, now)})
        try:  # the replays on the page: matches we predicted, with who killed whom
            import live  # here, as live.py imports this file
            shown = {r["match"] for r in saved()}
            collect.rounds_again(db, [sid for m in done if str(m["id"]) in shown and (sid := live.grid_id(db, m))])
        except Exception as e:
            print(f"GRID skipped: {e}")
    score(done)
    predict(done, upcoming, db, now)
