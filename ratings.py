"""Rating models. Each one predicts a series, then learns from its result, in order."""
import math


def sigmoid(x):
    return 1 / (1 + math.exp(-max(-30, min(30, x))))


def series_prob(p, need):
    """Chance of winning `need` maps first, if each map is won with chance p."""
    return sum(math.comb(need - 1 + k, k) * p**need * (1 - p) ** k for k in range(need))


class TeamElo:
    """Plain Elo on team names: who won the series, nothing else."""
    grid = {"k": (0.02, 0.6), "low_k": (0, 1.5), "start": (0, 2)}

    def __init__(self, k=0.3, low_k=1.0, start=0.0):
        self.k, self.r = k, {}
        self.low_k, self.start = low_k, start  # lower-tier matches: learning speed, and how far below 0 new teams start

    def rating(self, team, m):
        return self.r.get(team, 0.0 if m.get("top", True) else -self.start)

    def diff(self, m):
        return self.rating(m["a"], m) - self.rating(m["b"], m)

    def move(self, m, step):
        step *= self.k * (1 if m.get("top", True) else self.low_k)
        a, b = self.rating(m["a"], m), self.rating(m["b"], m)
        self.r[m["a"]], self.r[m["b"]] = a + step, b - step

    def predict(self, m):
        return sigmoid(self.diff(m))

    def learn(self, m):
        self.move(m, m["a_won"] - self.predict(m))


def map_target(g, margin):
    """Mix of 'who won the map' and 'by how many rounds'."""
    won = 1.0 if g["a"] > g["b"] else 0.0
    share = min(1, max(0, 0.5 + (g["a"] - g["b"]) / 26))
    return (1 - margin) * won + margin * share


class RoundElo(TeamElo):
    """Team Elo that learns from every map and its round score."""
    grid = {"k": (0.03, 0.4), "margin": (0, 1), "spread": (0.5, 2.5), "low_k": (0, 1.5), "start": (0, 2)}

    def __init__(self, k=0.15, margin=0.5, spread=1.0, low_k=1.0, start=0.0):
        super().__init__(k, low_k, start)
        self.margin, self.spread = margin, spread

    def predict(self, m):
        return series_prob(sigmoid(self.spread * self.diff(m)), m["wins_needed"])

    def learn(self, m):
        for g in m["games"]:
            self.move(m, map_target(g, self.margin) - sigmoid(self.diff(m)))


REGIONS = {"americas": "Americas", "emea": "EMEA", "pacific": "Pacific", "china": "China"}


class PlayerRatings:
    """Every player has a rating; a team is the average of its five. Regions get a rating too."""
    grid = {"k": (0.03, 0.4), "margin": (0, 1), "spread": (0.5, 2.5), "fresh": (0, 3), "mates": (0, 1),
            "acs": (0, 0.06), "region_k": (0, 0.15), "winter": (0.6, 1)}

    def __init__(self, k=0.15, margin=0.5, spread=1.0, fresh=1.0, mates=0.5, acs=0.01, region_k=0.03, winter=0.9):
        self.k, self.margin, self.spread, self.fresh = k, margin, spread, fresh
        self.mates, self.acs, self.region_k, self.winter = mates, acs, region_k, winter
        self.r, self.n, self.region, self.home, self.year = {}, {}, {}, {}, None
        self.five = {}  # last known lineup of each team

    def lineup(self, m, side):
        return m["p" + side] or self.five.get(m[side], [])

    def new_year(self, m):
        if self.year is not None and m["year"] != self.year:
            self.r = {p: v * self.winter for p, v in self.r.items()}
        self.year = m["year"]

    def team(self, players):
        known = [self.r[p] for p in players if p in self.r]
        guess = self.mates * sum(known) / len(known) if known else 0.0
        return sum(self.r.get(p, guess) for p in players) / (len(players) or 1), guess

    def region_of(self, team):
        return self.region.get(self.home.get(team), 0.0)

    def diff(self, m):
        self.new_year(m)
        return self.team(self.lineup(m, "a"))[0] - self.team(self.lineup(m, "b"))[0] + self.region_of(m["a"]) - self.region_of(m["b"])

    def experience(self, players):
        return sum(math.log1p(self.n.get(p, 0)) for p in players) / (len(players) or 1)

    def predict(self, m):
        return series_prob(sigmoid(self.spread * self.diff(m)), m["wins_needed"])

    def learn(self, m):
        self.new_year(m)
        if not m["pa"] or not m["pb"]:
            return  # can't tell who to credit
        self.five[m["a"]], self.five[m["b"]] = m["pa"], m["pb"]
        if m["year"] >= 2023:
            for word, name in REGIONS.items():
                if word in m["tournament"].lower():
                    self.home[m["a"]] = self.home[m["b"]] = name
        for side in ("pa", "pb"):
            guess = self.team(m[side])[1]
            for p in m[side]:
                self.r.setdefault(p, guess)
        ra, rb = self.home.get(m["a"]), self.home.get(m["b"])
        for g in m["games"]:
            err = map_target(g, self.margin) - sigmoid(self.diff(m))
            if ra and rb and ra != rb:
                self.region[ra] = self.region.get(ra, 0) + self.region_k * err
                self.region[rb] = self.region.get(rb, 0) - self.region_k * err
            for side, sign in (("a", 1), ("b", -1)):
                scores = g["acs_" + side]
                ok = all(s is not None and s == s for s in scores)
                mean = sum(scores) / 5 if ok else 0
                for p, s in zip(m["p" + side], scores):
                    n = self.n.get(p, 0)
                    step = sign * self.k * (1 + self.fresh / (1 + n / 10)) * err
                    if ok:
                        step += self.acs * (s - mean) / 60  # zero-sum inside the team
                    self.r[p] += step
                    self.n[p] = n + 1
