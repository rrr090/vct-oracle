"""Inputs for the strong model: what was known about both teams before each series.

build() walks through history once. Each series is described first and learned from after, so a row
never contains its own result. Every input is "team A minus team B", so swapping the teams flips its sign.
"""
import math
from collections import Counter, defaultdict, deque
from datetime import timedelta

import numpy as np

import data
from ratings import PlayerRatings, RoundElo, TeamElo

SHOW = ["acs", "kd", "adr", "kast", "fkd", "rating"]  # how each player is judged on a map
FAST, SLOW = 0.15, 0.04  # how much one map counts in short-term and long-term form
I = {k: i for i, k in enumerate(data.STATS)}


def logit(p):
    p = min(1 - 1e-6, max(1e-6, p))
    return math.log(p / (1 - p))


def judge(g):
    """Each player's map compared with the average of everyone on it: two 5 x len(SHOW) tables."""
    rows = []
    for s in g.get("stats_a", []) + g.get("stats_b", []):
        n = max(1, g["a"] + g["b"])
        rows.append([float("nan")] * len(SHOW) if s is None else
                    [s[I["acs"]] / 60, (s[I["kills"]] - s[I["deaths"]]) / n / 0.25, s[I["adr"]] / 35, s[I["kast"]] / 12,
                     (s[I["fk"]] - s[I["fd"]]) / n / 0.1, s[I["rating"]] / 0.3])
    if len(rows) != 10:
        return None
    t = np.array(rows, float)
    enough = np.isfinite(t).sum(0) >= 8
    t[:, ~enough] = np.nan
    t -= np.where(enough, np.nansum(t, 0) / np.maximum(1, np.isfinite(t).sum(0)), 0)
    return t[:5], t[5:]


class Player:
    def __init__(self):
        self.n, self.last = 0, None
        self.fast, self.slow, self.seen = np.zeros(len(SHOW)), np.zeros(len(SHOW)), np.zeros(len(SHOW))

    def learn(self, row, date):
        ok = np.isfinite(row)
        self.seen += ok
        for form, rate in ((self.fast, FAST), (self.slow, SLOW)):
            form[ok] += rate * (row[ok] - form[ok])  # starts at 0: new players are treated as average
        self.n, self.last = self.n + 1, date


class Team:
    def __init__(self):
        self.form, self.results, self.dates, self.five = 0.0, deque(maxlen=10), deque(maxlen=60), None
        self.maps = defaultdict(lambda: [0.0, 0])  # map -> [rounds better than expected, times played]


class Walk:
    """Everything known so far."""

    def __init__(self, settings):
        s = settings
        self.elo, self.rounds = TeamElo(**s["Elo"]), RoundElo(**s["Rounds"])
        self.players, self.open = PlayerRatings(**s["Players"]), RoundElo(**s["Open"])
        self.quick = RoundElo(**s["Rounds"] | {"k": s["Rounds"]["k"] * 2.5})
        self.p, self.t, self.pairs, self.met = defaultdict(Player), defaultdict(Team), Counter(), Counter()
        self.pool = deque(maxlen=150)  # latest maps played in top matches

    def side(self, m, s):
        t, five, f = self.t[m[s]], m["p" + s], {}
        ps = [self.p[x] for x in five]
        for name, table in (("fast", np.array([x.fast for x in ps])), ("slow", np.array([x.slow for x in ps]))):
            for i, stat in enumerate(SHOW):
                f[f"{stat}_{name}"] = table[:, i].mean()
            f[f"best_{name}"], f[f"worst_{name}"] = table[:, 0].max(), table[:, 0].min()
        r = [self.players.r.get(x, 0) for x in five]
        f["rating_best"], f["rating_worst"] = max(r), min(r)
        f["maps"] = sum(math.log1p(x.n) for x in ps) / 5
        f["rookies"] = sum(x.n < 20 for x in ps)
        f["rust"] = sum(min(120, (m["date"] - x.last).days) if x.last else 120 for x in ps) / 5
        f["together"] = sum(math.log1p(self.pairs[a, b]) for i, a in enumerate(five) for b in five[i + 1:]) / 10
        f["new"] = len(set(five) - set(t.five)) if t.five else 0
        f["form"] = t.form
        f["won"] = (sum(t.results) + 2) / (len(t.results) + 4)
        f["busy"] = sum(m["date"] - d < timedelta(days=30) for d in t.dates)
        f["matches"] = math.log1p(len(t.dates))
        return f

    def maps(self, m):
        """Edge on each map of the current pool. Teams ban, so the middle matters more than the best."""
        common = [x for x, n in Counter(self.pool).most_common(7) if n >= 5]
        edges = []
        for x in common:
            a, b = ([0.0, 0] if x not in self.t[m[s]].maps else self.t[m[s]].maps[x] for s in "ab")
            edges.append(a[0] * a[1] / (a[1] + 4) - b[0] * b[1] / (b[1] + 4))
        return (float(np.median(edges)), float(max(edges) + min(edges))) if edges else (0.0, 0.0)

    def describe(self, m):
        a, b = self.side(m, "a"), self.side(m, "b")
        out = {k: a[k] - b[k] for k in a}
        need = m["wins_needed"]
        for name, model in (("elo", self.elo), ("rounds", self.rounds), ("players", self.players), ("open", self.open), ("quick", self.quick)):
            out["p_" + name] = logit(model.predict(m))
        out["p_average"] = (out["p_rounds"] + out["p_players"]) / 2
        out["map_middle"], out["map_ends"] = self.maps(m)
        pair = tuple(sorted((m["a"], m["b"])))
        out["met"] = self.met[pair] * (1 if pair[0] == m["a"] else -1)
        out["long"] = out["p_average"] * (need == 3)
        return out

    def learn(self, m):
        won = sum(g["a"] for g in m["games"]), sum(g["b"] for g in m["games"])
        rounds_diff = self.rounds.diff(m)
        for s, other, sign in (("a", "b", 1), ("b", "a", -1)):
            t = self.t[m[s]]
            t.results.append(m["a_won"] if s == "a" else 1 - m["a_won"])
            t.dates.append(m["date"])
            for g in m["games"]:
                better = sign * ((g["a"] - g["b"]) / (g["a"] + g["b"]) - math.tanh(rounds_diff / 4))
                t.form += 0.1 * (better - t.form)
                if g["map"]:
                    e = t.maps[g["map"]]
                    e[0] += max(0.1, 1 / (e[1] + 1)) * (better - e[0])
                    e[1] += 1
            five = m["p" + s]
            if five:
                t.five = five
                for i, x in enumerate(five):
                    for y in five[i + 1:]:
                        self.pairs[x, y] += len(m["games"])
                        self.pairs[y, x] += len(m["games"])
        if m["pa"] and m["pb"]:
            for g in m["games"]:
                for five, table in zip((m["pa"], m["pb"]), judge(g) or ()):
                    for x, row in zip(five, table):
                        self.p[x].learn(row, m["date"])
                if m["top"] and g["map"]:
                    self.pool.append(g["map"])
        pair = tuple(sorted((m["a"], m["b"])))
        self.met[pair] += 1 if (m["a_won"] == 1) == (pair[0] == m["a"]) else -1
        for model in (self.elo, self.rounds, self.players, self.open, self.quick):
            model.learn(m)


def build(series, settings):
    """Returns (rows, names): rows[i] belongs to series[i]. Series without both lineups get NaN."""
    walk, rows, names = Walk(settings), [], None
    for m in series:
        if m["pa"] and m["pb"]:
            f = walk.describe(m)
            names = names or list(f)
            rows.append([f[k] for k in names])
        else:
            rows.append(None)
        if m["a_won"] is not None:
            walk.learn(m)
    return np.array([r or [np.nan] * len(names) for r in rows]), names
