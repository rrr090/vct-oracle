"""Tournament odds: play the rest of each bracket or group stage 10,000 times, every match with the Champion's chance.

Brackets come from PandaScore: each match says which earlier match its teams come from (the winner or the
loser). Group stages have no such links. A round robin has all its matches set from the start. A Swiss stage
only gets its next round once a round is over, so the sim pairs teams with the same record itself. GSL groups
(four teams, a winners match, an elimination match and a decider) are small linked brackets. Finished matches
keep their real result. page.py calls odds(); to try it alone:
uv run --env-file .env python sim.py
"""
import functools
import json
import math
import random
import re
from collections import Counter

import collect
import history
import predict

RUNS = 10_000


def ids(m):
    return [o["opponent"]["id"] for o in m["opponents"] if o.get("opponent")]


def fed(bracket):
    """(match id, 'winner' or 'loser') of every result that sends a team on to another match."""
    return {(p["match_id"], p["type"]) for m in bracket for p in m["previous_matches"]}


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


def play(bracket, order, chance, rng, seen=None):
    """One run: {team id: place}. chance(a, b, maps to win) -> chance that a wins. None if a match can't be filled.
    seen: a dict that gets {match id: (winner, loser)} of this run, for the bracket drawing.

    Some brackets let several teams through by winning (triple elimination, GSL groups): the one that got there
    in the fewest rounds places first. Teams knocked out come after them, a later round placing better."""
    by, sent = {m["id"]: m for m in bracket}, fed(bracket)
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
        last = (i, "winner") not in sent and (i, "loser") not in sent
        if last and m["previous_matches"] and all(p["type"] == "loser" for p in m["previous_matches"]):
            out += [((0, d[i] - 0.25), result[i][0]), ((0, d[i] - 0.5), result[i][1])]  # a match for third place
            continue
        if (i, "loser") not in sent:
            out.append(((0, d[i]), result[i][1]))  # knocked out here
        if (i, "winner") not in sent:
            out.append(((1, -d[i]), result[i][0]))  # won its way out of the bracket
    if seen is not None:
        seen.update(result)
    return {team: 1 + sum(x > score for x, _ in out) for score, team in out}  # same round, same place


def playable(bracket):
    """The matches of a group stage that count: not canceled, both teams known."""
    return [m for m in bracket if m["status"] != "canceled" and len(ids(m)) == 2]


def parts(matches):
    """The matches split into groups: matches that share a team or feed one another are in the same group."""
    by = {m["id"]: m for m in matches}
    near, first = {i: set() for i in by}, {}
    for m in matches:
        others = [first.setdefault(t, m["id"]) for t in ids(m)] + [p["match_id"] for p in m["previous_matches"] if p["match_id"] in by]
        for j in others:
            near[m["id"]].add(j)
            near[j].add(m["id"])
    out, seen = [], set()
    for i in sorted(by, key=lambda i: (by[i]["scheduled_at"] or "", i)):
        if i not in seen:
            seen.add(i)
            stack, part = [i], []
            while stack:
                j = stack.pop()
                part.append(by[j])
                stack += near[j] - seen
                seen |= near[j]
            out.append(part)
    return out


def kind(bracket):
    """'bracket', 'gsl', 'round robin' or 'swiss'. None for single matches, or a group stage with unknown teams."""
    if plan(bracket):
        sent = fed(bracket)
        gsl = all(len(p) == 5 and sum((m["id"], "winner") not in sent for m in p) == 2 for p in parts(bracket))
        return "gsl" if gsl else "bracket"
    matches = playable(bracket)
    if not matches or any(m["status"] not in ("finished", "canceled") and len(ids(m)) < 2 for m in bracket):
        return None
    pairs = {frozenset(ids(m)) for m in matches}
    groups = [{t for m in p for t in ids(m)} for p in parts(matches)]
    if max(map(len, groups)) >= 3 and all(sum(x <= g for x in pairs) == len(g) * (len(g) - 1) // 2 for g in groups):
        return "round robin"  # every team meets every other team of its group
    if sum(bool(re.match(r"round \d", m.get("name") or "", re.I)) for m in matches) * 2 > len(matches):
        return "swiss"  # PandaScore names Swiss matches "Round 1: A vs B"
    return None


def sections(bracket, k):
    """What is played and ranked on its own: each group, or the whole bracket or Swiss stage."""
    if k == "bracket":
        return [bracket]
    if k == "gsl":
        return parts(bracket)
    return [playable(bracket)] if k == "swiss" else parts(playable(bracket))


@functools.lru_cache(maxsize=None)
def map_chance(p, n):
    """The chance to win one map that gives chance p to win a series played to n maps."""
    lo, hi = 0.0, 1.0
    for _ in range(40):
        q = (lo + hi) / 2
        if sum(math.comb(n - 1 + k, k) * q**n * (1 - q)**k for k in range(n)) < p:
            lo = q
        else:
            hi = q
    return (lo + hi) / 2


def series(a, b, n, chance, rng):
    """Play one series map by map: (winner, loser, maps of the winner, maps of the loser)."""
    p, x, y = map_chance(chance(a, b, n), n), 0, 0
    while x < n and y < n:
        if rng.random() < p:
            x += 1
        else:
            y += 1
    return (a, b, x, y) if x == n else (b, a, y, x)


def score(m):
    """(winner, loser, maps of the winner, maps of the loser) of a finished match."""
    w = m["winner_id"]
    got = {r["team_id"]: r["score"] for r in m.get("results") or []}
    loser = next(t for t in ids(m) if t != w)
    return w, loser, got.get(w, m["number_of_games"] // 2 + 1), got.get(loser, 0)


def swiss_target(matches):
    """Wins to go through (= losses to go out) of a Swiss stage: 2 with 8 teams, 3 with 16, unless a team that is
    already through or out shows it (it played fewer matches than the others, all won or all lost)."""
    played, won = Counter(), Counter()
    for m in matches:
        played.update(ids(m))
        if m["status"] == "finished" and m["winner_id"]:
            won[m["winner_id"]] += 1
    done = {t: n for t, n in played.items() if n < max(played.values())
            and all(x["status"] == "finished" for x in matches if t in ids(x))}
    shown = [n for t, n in done.items() if won[t] in (0, n)]
    return min(shown, default=max(1, round(math.log2(len(played))) - 1))


def pair(order, met):
    """Pair the teams in order, each with the nearest one it hasn't met yet, so that nobody meets a team twice.
    An odd team out sits the round out. None if it can't be done."""
    if len(order) < 2:
        return []
    a, rest = order[0], order[1:]
    for b in rest:
        if frozenset((a, b)) not in met:
            got = pair([t for t in rest if t != b], met)
            if got is not None:
                return [(a, b)] + got
    return None


def table(matches, chance, rng, swiss=0):
    """One run of a group stage: {team id: place in the group}, by series wins, then map difference, then luck.

    Unplayed matches use chance. In a Swiss stage (swiss = wins to go through = losses to go out) teams with the
    same record then meet, avoiding rematches, until every team is through or out."""
    wins, losses, maps, met = Counter(), Counter(), Counter(), set()

    def record(w, l, x, y):
        wins[w], losses[l], maps[w], maps[l] = wins[w] + 1, losses[l] + 1, maps[w] + x - y, maps[l] + y - x
        met.add(frozenset((w, l)))

    n = 2
    for m in matches:
        n = m["number_of_games"] // 2 + 1
        record(*(score(m) if m["status"] == "finished" and m["winner_id"] else series(*ids(m), n, chance, rng)))
    teams = sorted({t for m in matches for t in ids(m)})
    while swiss:
        left = [t for t in teams if wins[t] < swiss and losses[t] < swiss]
        if len(left) < 2:
            break
        rng.shuffle(left)
        left.sort(key=lambda t: (-wins[t], losses[t]))  # same record next to each other, in random order
        for a, b in pair(left, met) or zip(left[::2], left[1::2]):  # a rematch only if nothing else works
            record(*series(a, b, n, chance, rng))
    luck = {t: rng.random() for t in teams}
    return {t: k + 1 for k, t in enumerate(sorted(teams, key=lambda t: (-wins[t], -maps[t], luck[t])))}


def simulate(bracket, chance, runs=RUNS, seed=0, slots=None):
    """{team id: Counter of places} over many runs, or None if it can't be played out yet.
    In a group stage the place is within the team's group.
    slots: a dict that gets, for each bracket match, {"in": Counter of the teams that played it, "won": Counter of
    the teams that won it}, counted over the runs (brackets and GSL groups only)."""
    k = kind(bracket)
    if not k:
        return None
    rng, count, pieces = random.Random(seed), {}, sections(bracket, k)
    if k in ("bracket", "gsl"):
        orders = [plan(s) for s in pieces]

        def run():
            seen = {} if slots is not None else None
            out = [play(s, o, chance, rng, seen) for s, o in zip(pieces, orders)]
            for i, (w, l) in (seen or {}).items():
                c = slots.setdefault(i, {"in": Counter(), "won": Counter()})
                c["in"].update((w, l))
                c["won"][w] += 1
            return out
    else:
        need = swiss_target(pieces[0]) if k == "swiss" else 0
        run = lambda: [table(s, chance, rng, need) for s in pieces]
    for _ in range(runs):
        for places in run():
            if places is None:
                return None
            for t, p in places.items():
                count.setdefault(t, Counter())[p] += 1
    return count


def label(name):
    """The round of a bracket match, from its name: 'Upper Bracket Semifinal 2: A vs B' -> 'Semifinal'.
    Empty if the name has no round in it."""
    if ":" not in name:
        return ""
    head = re.sub(r"\s+(match\s*)?\d+$", "", name.split(":")[0].strip(), flags=re.I)
    head = re.sub(r"^(upper|lower|winners?'?|losers?'?)\s+bracket\s*", "", head, flags=re.I)
    return head[:1].upper() + head[1:]


def layout(bracket):
    """Where each match of a bracket goes in a drawing: {match id: (side, column)}, in playing order.

    side is 'upper', 'lower' (a team gets there by losing a match, or through another lower match) or 'final'
    (the last match, joining the upper and the lower bracket). Columns count from 1 within each side;
    the final comes after all of them."""
    order = plan(bracket)
    by, sent, side, col = {m["id"]: m for m in bracket}, fed(bracket), {}, {}
    prev = {i: [p for p in by[i]["previous_matches"] if p["match_id"] in by] for i in order}
    for i in order:
        side[i] = "lower" if any(p["type"] == "loser" or side[p["match_id"]] == "lower" for p in prev[i]) else "upper"
        col[i] = 1 + max((col[p["match_id"]] for p in prev[i] if side[p["match_id"]] == side[i]), default=0)
    final = [i for i in order if (i, "winner") not in sent and (i, "loser") not in sent
             and {side[p["match_id"]] for p in prev[i]} == {"upper", "lower"}]
    for i in final:
        side[i], col[i] = "final", 1 + max(col[j] for j in order if j not in final)
    return {i: (side[i], col[i]) for i in order}


def drawing(bracket, slots, names, runs=RUNS):
    """The matches of a bracket for the page's drawing, in playing order: round, side and column, which matches
    the teams come from, the teams known so far, the result once finished, and for each team how often it played
    this match (reach) and won it in the runs. slots: from simulate()."""
    by, out = {m["id"]: m for m in bracket}, []
    for i, (side, col) in layout(bracket).items():
        m, c = by[i], slots.get(i) or {"in": Counter(), "won": Counter()}
        row = {"id": i, "round": label(m.get("name") or ""), "side": side, "col": col, "best_of": m["number_of_games"],
               "starts": m["scheduled_at"], "status": m["status"], "known": [names[t] for t in ids(m)],
               "from": [[p["match_id"], p["type"]] for p in m["previous_matches"] if p["match_id"] in by],
               "teams": [[names[t], round(n / runs, 3), round(c["won"][t] / runs, 3)]
                         for t, n in c["in"].most_common() if n / runs >= 0.005]}  # [team, reach, won]
        if m["status"] == "finished" and m["winner_id"] and len(ids(m)) == 2:
            w, _, x, y = score(m)
            row |= {"winner": names[w], "score": [x, y]}  # the winner's maps first
        out.append(row)
    return out


def odds(done, upcoming, db, wanted=lambda m: m["tournament"].startswith("VCT")):
    """For each bracket or group stage still being played: every team's chances.

    A bracket ("kind": "bracket") gives win / top2 / top3, and slots: its matches for a drawing (see drawing()).
    A group stage ("kind": "groups", "format": "round robin",
    "swiss" or "gsl") gives each team its group number, first and top2 in the group, places (the chance of each
    place in the group) and, in a Swiss stage, through (the chance to reach the wins that go through). Group stages
    also fill win / top2 / top3 (within the group), so a page made for brackets still works."""
    events = {}
    for m in upcoming:
        if m["status"] == "not_started" and m.get("tournament_id") and wanted(m):
            events.setdefault(m["tournament_id"], m)
    brackets, games = {}, []
    for tid, template in events.items():
        row = db.execute("select json from bracket where tournament_id = ?", (tid,)).fetchone()
        if not row or not kind(json.loads(row[0])):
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
        slots = {}
        count = simulate(b, chance, slots=slots)
        if not count:
            continue
        names = {o["opponent"]["id"]: o["opponent"]["name"] for m in b for o in m["opponents"] if o.get("opponent")}
        top = lambda c, k: sum(v for p, v in c.items() if p <= k) / RUNS
        m, k = events[tid], kind(b)
        event = {"event": f"{m['tournament']} {m['stage']}", "left": sum(x["status"] not in ("finished", "canceled") for x in b)}
        if k == "bracket":
            teams = [{"team": names[t], "win": top(c, 1), "top2": top(c, 2), "top3": top(c, 3)} for t, c in count.items()]
            out.append({"kind": "bracket"} | event | {"teams": sorted(teams, key=lambda t: (-t["win"], -t["top2"], -t["top3"])),
                                                      "slots": drawing(b, slots, names)})
            continue
        teams = []
        for g, s in enumerate(sections(b, k), 1):
            group = sorted({t for x in s for t in ids(x)})
            for t in group:
                c = count[t]
                row = {"team": names[t], "group": g, "first": top(c, 1), "top2": top(c, 2),
                       "places": [c[p] / RUNS for p in range(1, len(group) + 1)], "win": top(c, 1), "top3": top(c, 3)}
                if k == "swiss":
                    row["through"] = top(c, len(group) // 2)  # with as many wins to go through as losses to go out, half go through
                teams.append(row)
        out.append({"kind": "groups", "format": k} | event | {"groups": g,
                   "teams": sorted(teams, key=lambda t: (t["group"], -t["first"], -t["top2"]))})
    return out


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    db = collect.open_db()
    done, upcoming = history.load(upcoming=True)
    collect.brackets(db, {m["tournament_id"] for m in upcoming if m["status"] == "not_started" and m.get("tournament_id")})
    for e in odds(done, upcoming, db):
        print(f"\n{e['event']} ({e['kind']} {e.get('format', '')}, {e['left']} matches left)")
        for t in e["teams"]:
            if e["kind"] == "bracket":
                print(f"  {t['team']:28} win {t['win']:6.1%}   top 2 {t['top2']:6.1%}   top 3 {t['top3']:6.1%}")
            else:
                through = f"   through {t['through']:6.1%}" if "through" in t else ""
                print(f"  group {t['group']} {t['team']:28} first {t['first']:6.1%}   top 2 {t['top2']:6.1%}{through}")
