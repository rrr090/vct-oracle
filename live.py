"""Live win chance: while a match is on, update the bot's chance after every round.

uv run --env-file .env python live.py        follow every VCT match that is on right now (Ctrl+C to stop)
uv run python live.py --replay GRID_ID --chance 0.6   replay a finished match round by round (collect.py rounds first)

Before the match the Champion gives team A a chance for the whole series. We turn it into a chance to win
one round, then count what is left: rounds in this map, then the maps after it. Rounds already played
also teach us a little about how strong the teams are today.
"""
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from functools import lru_cache

import collect
import history
import lineup
import predict
from ratings import series_prob

PRIOR = 40  # how many rounds the pre-match chance is worth when rounds of this match come in
STATE = """query($id: ID!) { seriesState(id: $id) { finished games { sequenceNumber finished map { name }
  teams { name score won players { name } } } } }"""


@lru_cache(maxsize=None)
def map_from(a, b, r):
    """Chance that team A wins the map from a score of a:b, if it wins each round with chance r."""
    if a >= 13 and a - b >= 2:
        return 1.0
    if b >= 13 and b - a >= 2:
        return 0.0
    if a >= 12 and b >= 12 and a == b:  # overtime: win two in a row before the other team does
        return r * r / (r * r + (1 - r) * (1 - r))
    return r * map_from(a + 1, b, r) + (1 - r) * map_from(a, b + 1, r)


def solve(f, target, lo=0.001, hi=0.999):
    """The x in (lo, hi) where the rising function f(x) equals target."""
    for _ in range(50):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if f(mid) < target else (lo, mid)
    return (lo + hi) / 2


def round_chance(p_series, need):
    """Chance to win one round that gives this chance to win the series."""
    q = solve(lambda q: series_prob(q, need), p_series)
    return solve(lambda r: map_from(0, 0, round(r, 4)), q)


def series_from(maps_a, maps_b, a, b, need, r):
    """Chance that A wins the series: maps won so far, round score of the map being played."""
    if maps_a == need:
        return 1.0
    if maps_b == need:
        return 0.0
    q, now = map_from(0, 0, round(r, 4)), map_from(a, b, round(r, 4))
    return now * rest_after(maps_a + 1, maps_b, need, q) + (1 - now) * rest_after(maps_a, maps_b + 1, need, q)


def rest_after(x, y, need, q):
    """Chance that A wins the series from maps x:y, every later map won with chance q."""
    if x == need:
        return 1.0
    if y == need:
        return 0.0
    return q * rest_after(x + 1, y, need, q) + (1 - q) * rest_after(x, y + 1, need, q)


def live_chance(p_series, need, done_maps, a, b):
    """done_maps: [(rounds A, rounds B)] of finished maps; a, b: the map being played."""
    r0 = round_chance(p_series, need)
    won = sum(x for x, _ in done_maps) + a
    played = sum(x + y for x, y in done_maps) + a + b
    r = (r0 * PRIOR + won) / (PRIOR + played)  # today's form counts a little
    maps_a = sum(x > y for x, y in done_maps)
    return series_from(maps_a, len(done_maps) - maps_a, a, b, need, r)


def grid_id(db, m):
    """The GRID series for a PandaScore match: both teams, or one team at almost the same time (names differ,
    like "M&M" and "MnM"), within 12 hours."""
    want = {history.key(m["a_name"]), history.key(m["b_name"])}
    lo, hi = [(m["date"] + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ") for h in (-12, 12)]
    best = None
    for sid, start, text in db.execute("select id, start, json from grid_series where start between ? and ?", (lo, hi)):
        same = len(want & {history.key(t["baseInfo"]["name"]) for t in json.loads(text)["teams"]})
        hours = abs((datetime.fromisoformat(start.replace("Z", "+00:00")) - m["date"]).total_seconds()) / 3600
        if same == 2 or (same == 1 and hours <= 1):
            best = min(best or (9, 99, sid), (2 - same, hours, sid))
    return best and best[2]


def follow(every=30):
    db = collect.open_db()
    done, upcoming = history.load(upcoming=True)
    now = datetime.now(timezone.utc)
    on = [m for m in upcoming if m["status"] == "running" and m["tournament"].startswith("VCT")]
    if not on:
        print("No VCT match is on right now.")
        return
    last = {}
    for r in predict.saved():
        last[r["match"], r["bot"]] = r
    collect.grid_list(db)
    watch = []
    for m in on:
        row = last.get((str(m["id"]), "Champion"))
        sid = grid_id(db, m)
        if not row or not sid:
            print(f"{m['a_name']} vs {m['b_name']}: {'no prediction' if not row else 'not on GRID'}, skipped")
            continue
        p = float(row["p_a"]) if row["team_a"] == m["a_name"] else 1 - float(row["p_a"])
        known = str(m["id"]) in lineup.saved()
        watch.append({"m": m, "sid": sid, "before": p, "p": lineup.chance(m, p), "checked": known})
    while watch:
        for w in list(watch):
            m, sid = w["m"], w["sid"]
            s = (collect.grid("live-data-feed/series-state/graphql", STATE, {"id": sid}).get("data") or {}).get("seriesState")
            if not s:
                continue
            if not w["checked"] and lineup.from_state(s, m["a_name"], m["b_name"]):
                w["checked"] = True
                w["p"], row = lineup.update(done, m, db, s, w["before"])
                if row:
                    lineup.save(row)
                    print(f"{m['a_name']} vs {m['b_name']}: lineup change ({lineup_text(row)}). "
                          f"With the real fives {m['a_name']} {w['p']:.0%} (before {w['before']:.0%})", flush=True)
            p = w["p"]
            if s["finished"]:
                watch.remove(w)
            maps, cur, name = [], (0, 0), ""
            for g in sorted(s["games"], key=lambda g: g["sequenceNumber"]):
                t = {history.key(x["name"]): x["score"] for x in g["teams"]}
                score = (t.get(history.key(m["a_name"]), 0), t.get(history.key(m["b_name"]), 0))
                if g["finished"]:
                    maps.append(score)
                else:
                    cur, name = score, (g["map"] or {}).get("name", "")
            chance = live_chance(p, m["wins_needed"], maps, *cur)
            wa = sum(x > y for x, y in maps)
            print(f"{datetime.now():%H:%M}  {m['a_name']} {wa}-{len(maps) - wa} {m['b_name']}"
                  f"{f'  map {len(maps) + 1} {name.title()} {cur[0]}-{cur[1]}' if not s['finished'] else '  finished'}"
                  f"  ->  {m['a_name']} {chance:.0%}  (before the match {w['before']:.0%})", flush=True)
        if watch:
            time.sleep(every)


def lineup_text(row):
    """'tenz in for zellsis' style, for both teams."""
    out = []
    for s in "ab":
        if row["in_" + s] or row["out_" + s]:
            i, o = row["in_" + s], row["out_" + s]
            out.append(f"{row['team_' + s]}: " + (f"{i} in for {o}" if i and o else f"{i} not on the bot's list" if i else f"{o} not playing"))
    return "; ".join(out)


def replay(sid, p):
    """The live chance after every round of a finished match whose rounds are saved. p: chance before the match."""
    row = collect.open_db().execute("select json from grid_rounds where id = ?", (sid,)).fetchone()
    if not row:
        print("No rounds saved for this match: run collect.py rounds first.")
        return []
    games = sorted(json.loads(row[0])["games"], key=lambda g: g["sequenceNumber"])
    one, two = (t["id"] for t in games[0]["teams"])
    names = {t["id"]: t["name"] for t in games[0]["teams"]}
    score = lambda g, x: next(t["score"] for t in g["teams"] if t["id"] == x)
    need = max(sum(score(g, x) > score(g, y) for g in games) for x, y in ((one, two), (two, one)))  # the winner's maps
    print(f"{names[one]} vs {names[two]}, best of {2 * need - 1}. Before the match: {names[one]} {p:.0%}")
    maps, out = [], []
    for g in games:
        a = b = 0
        for seg in sorted(g["segments"] or [], key=lambda x: x["sequenceNumber"]):
            won = {t["id"]: t["won"] for t in seg["teams"]}
            a, b = a + bool(won.get(one)), b + bool(won.get(two))
            chance = live_chance(p, need, maps, a, b)
            out.append(chance)
            print(f"  map {len(maps) + 1} {(g['map'] or {}).get('name', '').title():8} {a:2}-{b:<2}  {names[one]} {chance:4.0%}")
        maps.append((a, b))
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if "--replay" in sys.argv:
        i = sys.argv.index("--replay")
        chance = float(sys.argv[sys.argv.index("--chance") + 1]) if "--chance" in sys.argv else 0.5
        replay(sys.argv[i + 1], chance)
    else:
        try:
            follow()
        except KeyboardInterrupt:
            pass
