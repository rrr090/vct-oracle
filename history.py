"""Merge Kaggle, PandaScore and GRID into one list of series, ordered by real dates.

PandaScore gives every match a date, GRID and Kaggle add round scores and lineups.
"""
import json
import re
import sqlite3
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timedelta

import data
from collect import DB

ALIAS = {"megaminors": "nrg", "xilai": "xlg", "titan": "tec", "koi": "movistarkoi"}
NICK = {"cryocells": "cryo", "whzy": "whz", "spike": "spikezin", "chubizin": "chbzn", "xenom": "xenon", "endoist": "endoistzin"}
FILLER = {"team", "esports", "esport", "gaming", "club", "the"}
GUESS = (13, 8)  # a usual map score, for maps where only the winner is known


def plain(name):
    """Lower case, no accents."""
    return "".join(c for c in unicodedata.normalize("NFKD", name).lower() if not unicodedata.combining(c))


def player(name):
    k = re.sub(r"\s", "", plain(name))
    return NICK.get(k, k)


def key(name):
    """Team name without accents, case, brackets and words like 'Esports'."""
    words = re.findall(r"\w+", plain(re.sub(r"\([^)]*\)", "", name)))
    k = "".join([w for w in words if w not in FILLER] or words)
    return ALIAS.get(k, k)


def alike(x, y):
    """How many words two event names share, from 0 to 1."""
    x, y = [set(re.findall(r"\w+", t.lower())) for t in (x, y)]
    return len(x & y) / len(x | y)


def when(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def from_pandascore(m):
    """One PandaScore match as a series. Upcoming matches have a_won None."""
    (ta, tb), start = [o["opponent"] for o in m["opponents"]], m["begin_at"] or m["scheduled_at"]
    games = []
    for g in sorted(m["games"], key=lambda g: g["position"]):
        if g["status"] == "finished" and not g["forfeit"] and (g["winner"] or {}).get("id"):
            x, y = GUESS if g["winner"]["id"] == ta["id"] else GUESS[::-1]
            games.append({"map": None, "a": x, "b": y, "acs_a": [None] * 5, "acs_b": [None] * 5})
    return {"id": m["id"], "date": when(start), "year": int(start[:4]), "a": f"ps{ta['id']}", "b": f"ps{tb['id']}",
            "a_name": ta["name"], "b_name": tb["name"], "a_won": None if not m["winner_id"] else int(m["winner_id"] == ta["id"]),
            "tournament": f"{m['league']['name']} {m['serie']['full_name']}", "stage": m["tournament"]["name"], "type": m["name"],
            "tournament_id": m["tournament_id"],
            "wins_needed": m["number_of_games"] // 2 + 1, "games": games, "pa": None, "pb": None,
            "event": f"{m['league']['name']} {m['serie']['full_name']}", "top": m["tournament"]["tier"] in ("s", "a", "b"), "main": False, "status": m["status"]}


def pandascore(db):
    for (text,) in db.execute("select json from pandascore where status != 'canceled' order by begin_at"):
        m = json.loads(text)
        if len(m["opponents"]) == 2 and "game changers" not in m["serie"]["full_name"].lower() and (m["begin_at"] or m["scheduled_at"]):
            yield from_pandascore(m)


def swap(games):
    flip = lambda k: {"a": "b", "b": "a"}.get(k) or (k[:-1] + {"a": "b", "b": "a"}[k[-1]] if k[-2:] in ("_a", "_b") else k)
    return [{flip(k): v for k, v in g.items()} for g in games]


def put(s, m):
    """Copy the scores and lineups of Kaggle series m into the matching series s."""
    same = key(m["a"]) == key(s["a_name"])
    s["games"] = m["games"] if same else swap(m["games"])
    s["pa"], s["pb"] = [[player(p) for p in m[side]] for side in (("pa", "pb") if same else ("pb", "pa"))]
    s.update(main=True, top=True, wins_needed=m["wins_needed"], tournament=m["tournament"], stage=m["stage"], type=m["type"])


def add_kaggle(series, kaggle):
    """Find each Kaggle series in PandaScore. The ones that aren't there borrow a date from their neighbours."""
    pool = defaultdict(list)
    for s in series:
        if s["a_won"] is not None:
            win, lose = (s["a_name"], s["b_name"]) if s["a_won"] else (s["b_name"], s["a_name"])
            pool[s["year"], key(win), key(lose)].append(s)

    def options(m):
        win, lose = (m["a"], m["b"]) if m["a_won"] else (m["b"], m["a"])
        return pool[m["year"], key(win), key(lose)]

    days = defaultdict(list)  # when each tournament was played, from the series with only one candidate
    for m in kaggle:
        if len(options(m)) == 1:
            days[m["tournament"], m["year"]].append(options(m)[0]["date"])
    left, used, last, seen = [], set(), {}, None
    for m in kaggle:
        t = m["tournament"], m["year"]
        known = sorted(days[t])
        free = [s for s in options(m) if s["id"] not in used]
        if known:
            mid, reach = known[len(known) // 2], timedelta(days=50)
            free = [s for s in free if abs(s["date"] - mid) < reach]
        if free:
            s = max(free, key=lambda s: (alike(m["tournament"], s["event"]), -s["date"].timestamp()))  # teams often meet at several events
            used.add(s["id"])
            put(s, m)
            last[t] = seen = s["date"]
        else:
            date = last.get(t) or (known[0] if known else seen if seen and seen.year == m["year"] else None)
            date = date or when(f"{m['year']}-01-01T00:00:00Z")
            last[t] = date
            left.append((m, date))
    ids = Counter((key(n), i) for s in series for n, i in ((s["a_name"], s["a"]), (s["b_name"], s["b"])))
    best = {}
    for (k, i), n in ids.most_common():
        best.setdefault(k, i)
    for m, date in left:
        series.append(m | {"date": date, "a_name": m["a"], "b_name": m["b"], "a": best.get(key(m["a"]), key(m["a"])),
                           "b": best.get(key(m["b"]), key(m["b"])), "pa": [player(p) for p in m["pa"]],
                           "pb": [player(p) for p in m["pb"]], "top": True, "main": False, "status": "finished"})
    return len(used), left


def grid_stats(p):
    """GRID only has kills, deaths and assists: the rest stays empty."""
    have = p and {"kills": p["kills"], "deaths": p["deaths"], "assists": p["killAssistsGiven"]}
    return have and [float(have.get(k, "nan")) if have.get(k) is not None else float("nan") for k in data.STATS]


def learn_names(series, grid):
    """GRID's name for a team -> PandaScore's: if two teams keep playing the same known opponent at the same time, they are one team."""
    by_team, pairs = defaultdict(list), Counter()
    for s in series:
        for side, other in (("a", "b"), ("b", "a")):
            by_team[key(s[side + "_name"])].append((s["date"], key(s[other + "_name"])))
    for g in grid:
        teams = [key(t["name"]) for t in g["teams"]]
        for known, name in (teams, teams[::-1]):
            rivals = {r for d, r in by_team[known] if abs(d - when(g["startedAt"])) < timedelta(hours=1)}
            if len(rivals) == 1:
                pairs[name, rivals.pop()] += 1
    total = Counter()
    for (name, _), n in pairs.items():
        total[name] += n
    return {name: real for (name, real), n in pairs.items() if name != real and n >= 3 and n > 0.7 * total[name]}


def add_grid(series, db):
    """Round scores and lineups for matches Kaggle doesn't have."""
    grid = [json.loads(text) | {"grid_id": i} for i, text in db.execute("select id, json from grid_state where finished = 1")]
    grid = [g for g in grid if len(g["teams"]) == 2 and g.get("startedAt")]  # forfeits were never started
    real = learn_names(series, grid)
    pool = defaultdict(list)
    for s in series:
        if not s["pa"] and s["a_won"] is not None:
            pool[frozenset((key(s["a_name"]), key(s["b_name"])))].append(s)
    found = 0
    for g in grid:
        one, two = [{key(t["name"]), real.get(key(t["name"]), key(t["name"]))} for t in g["teams"]]
        near = [s for x in one for y in two for s in pool[frozenset((x, y))] if abs(s["date"] - when(g["startedAt"])) < timedelta(hours=12)]
        near = [s for s in near if not s["pa"]]
        if not near:
            continue
        s = min(near, key=lambda s: abs(s["date"] - when(g["startedAt"])))
        ours = {key(s["a_name"]), key(s["b_name"])}
        games, five = [], None
        for x in sorted(g["games"], key=lambda x: x["sequenceNumber"]):
            by = {k if k in ours else real.get(k, k): t for t in x["teams"] for k in [key(t["name"])]}
            a, b = by.get(key(s["a_name"])), by.get(key(s["b_name"]))
            if not a or not b or len(by) < 2:  # two GRID names that mean the same team: can't tell them apart
                continue
            names = [sorted({player(p["name"]) for p in t["players"]}) for t in (a, b)]
            if five is None and all(len(n) == 5 for n in names):
                five = names
            if five and max(a["score"], b["score"]) >= 13 and a["score"] != b["score"]:
                game = {"map": ((x["map"] or {}).get("name") or "").title() or None, "a": a["score"], "b": b["score"],
                        "grid_team": a["id"], "number": x["sequenceNumber"]}  # to find its rounds later
                for side, t, names in (("a", a, five[0]), ("b", b, five[1])):
                    here = {player(p["name"]): p for p in t["players"]}
                    game["acs_" + side] = [None] * 5
                    game["stats_" + side] = [grid_stats(here.get(n)) for n in names]
                    game["agents_" + side] = [((here.get(n) or {}).get("character") or {}).get("name") for n in names]
                games.append(game)
        wins = sum(x["a"] > x["b"] for x in games), sum(x["a"] < x["b"] for x in games)
        if len(games) == len(s["games"]) and (wins[0] > wins[1]) == bool(s["a_won"]):
            s["without_grid"], s["games"] = s["games"], games
            s["grid_id"] = g["grid_id"]
        if five:
            s.setdefault("without_grid", s["games"])
            s["pa"], s["pb"] = five
            found += 1
    return found


def without_grid(series):
    """For the top-league models, which do no better with GRID."""
    return [m | {"games": m["without_grid"], "pa": None, "pb": None} if "without_grid" in m else m for m in series]


def load(upcoming=False, verbose=False):
    db = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True, timeout=60)
    series = list(pandascore(db))
    matched, left = add_kaggle(series, data.load())
    found = add_grid(series, db)
    if verbose:
        print(f"{len(series)} series, {matched} matched to Kaggle, {found} with a GRID lineup")
        print("Kaggle series not in PandaScore:", dict(sorted(Counter(m["year"] for m, _ in left).items())))
    series.sort(key=lambda s: s["date"])  # stable: Kaggle order is kept within a borrowed date
    done = [s for s in series if s["a_won"] is not None and s["games"]]
    return (done, [s for s in series if s["status"] in ("not_started", "running")]) if upcoming else done


if __name__ == "__main__":
    s = load(verbose=True)
    print(Counter(m["year"] for m in s if m["main"]), "main;", Counter(m["year"] for m in s), "all")
    print("first-named team won", sum(m["a_won"] for m in s) / len(s))
