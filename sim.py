"""Tournament odds: play the rest of each bracket 10,000 times, every match with the Champion's chance.

Brackets come from PandaScore: each match says which earlier match its teams come from (the winner or the
loser). Finished matches keep their real result. page.py calls odds(); to try it alone:
uv run --env-file .env python sim.py
"""
import json
import random
from collections import Counter

import collect
import history
import predict

RUNS = 10_000


def plan(bracket):
    """Match ids in playing order (everything a match needs comes first), or None if this isn't a bracket."""
    by = {m["id"]: m for m in bracket}
    if not any(p["match_id"] in by for m in bracket for p in m["previous_matches"]):
        return None  # a group stage or a single match
    order, seen = [], set()

    def visit(i):
        if i not in seen:
            seen.add(i)
            for p in by[i]["previous_matches"]:
                if p["match_id"] in by:
                    visit(p["match_id"])
            order.append(i)

    for i in sorted(by, key=lambda i: by[i]["scheduled_at"] or ""):
        visit(i)
    return order


def depth(bracket, order):
    """How far into the bracket each match is: losing a deeper match means a better place."""
    by, d = {m["id"]: m for m in bracket}, {}
    for i in order:
        d[i] = 1 + max((d[p["match_id"]] for p in by[i]["previous_matches"] if p["match_id"] in by), default=0)
    return d


def ids(m):
    return [o["opponent"]["id"] for o in m["opponents"] if o.get("opponent")]


def play(bracket, order, chance, rng):
    """One run: {team id: place}. chance(a, b, maps to win) -> chance that a wins. None if a match can't be filled."""
    by = {m["id"]: m for m in bracket}
    fed = {(p["match_id"], p["type"]) for m in bracket for p in m["previous_matches"]}
    d, result, out = depth(bracket, order), {}, []
    for i in order:
        m = by[i]
        if m["status"] == "finished" and m["winner_id"] and len(ids(m)) == 2:
            w = m["winner_id"]
            result[i] = (w, next(t for t in ids(m) if t != w))
        else:
            teams = [result[p["match_id"]][p["type"] == "loser"] for p in m["previous_matches"] if p["match_id"] in result]
            teams += [t for t in ids(m) if t not in teams][:2 - len(teams)]  # seeded teams, or ones from another stage
            if len(teams) != 2:
                return None
            a, b = teams
            w = a if rng.random() < chance(a, b, m["number_of_games"] // 2 + 1) else b
            result[i] = (w, b if w == a else a)
        if (i, "loser") not in fed:
            out.append((d[i], result[i][1]))  # knocked out here
        if (i, "winner") not in fed:
            out.append((d[i] + 0.5, result[i][0]))  # won the last match
    places = {}
    for k, (depth_, team) in enumerate(sorted(out, reverse=True)):
        places[team] = 1 + sum(x > depth_ for x, _ in out)  # teams knocked out in the same round share a place
    return places


def simulate(bracket, chance, runs=RUNS, seed=0):
    """{team id: Counter of places} over many runs, or None if the bracket can't be played out yet."""
    order = plan(bracket)
    if not order:
        return None
    rng, count = random.Random(seed), {}
    for _ in range(runs):
        places = play(bracket, order, chance, rng)
        if places is None:
            return None
        for t, p in places.items():
            count.setdefault(t, Counter())[p] += 1
    return count


def odds(done, upcoming, db, wanted=lambda m: m["tournament"].startswith("VCT")):
    """For each bracket still being played: the chance of every team to win it and to finish top 2 or top 3."""
    events = {}
    for m in upcoming:
        if m["status"] == "not_started" and m.get("tournament_id") and wanted(m):
            events.setdefault(m["tournament_id"], m)
    brackets, games = {}, []
    for tid, template in events.items():
        row = db.execute("select json from bracket where tournament_id = ?", (tid,)).fetchone()
        if not row or not plan(json.loads(row[0])):
            continue
        brackets[tid] = b = json.loads(row[0])
        names = {o["opponent"]["id"]: o["opponent"]["name"] for m in b for o in m["opponents"] if o.get("opponent")}
        formats = {m["number_of_games"] // 2 + 1 for m in b}
        for x in sorted(names):
            for y in sorted(names):
                if x < y:
                    games += [template | {"id": f"sim {tid} {x} {y} {n}", "a": f"ps{x}", "b": f"ps{y}", "a_name": names[x],
                                          "b_name": names[y], "wins_needed": n, "pa": None, "pb": None} for n in formats]
    if not games:
        return []
    got = predict.forecast(done, games, db)
    out = []
    for tid, b in brackets.items():
        def chance(a, c, n):
            x, y = sorted((a, c))
            p = got[f"sim {tid} {x} {y} {n}"]["Champion"]
            return p if a == x else 1 - p
        count = simulate(b, chance)
        if not count:
            continue
        names = {o["opponent"]["id"]: o["opponent"]["name"] for m in b for o in m["opponents"] if o.get("opponent")}
        top = lambda c, k: sum(v for p, v in c.items() if p <= k) / RUNS
        teams = [{"team": names[t], "win": top(c, 1), "top2": top(c, 2), "top3": top(c, 3)} for t, c in count.items()]
        m = events[tid]
        out.append({"event": f"{m['tournament']} {m['stage']}", "left": sum(x["status"] != "finished" for x in b),
                    "teams": sorted(teams, key=lambda t: (-t["win"], -t["top2"], -t["top3"]))})
    return out


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    db = collect.open_db()
    done, upcoming = history.load(upcoming=True)
    collect.brackets(db, {m["tournament_id"] for m in upcoming if m["status"] == "not_started" and m.get("tournament_id")})
    for e in odds(done, upcoming, db):
        print(f"\n{e['event']} ({e['left']} matches left)")
        for t in e["teams"]:
            print(f"  {t['team']:28} win {t['win']:6.1%}   top 2 {t['top2']:6.1%}   top 3 {t['top3']:6.1%}")
