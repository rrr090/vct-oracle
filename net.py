"""A neural network that remembers how good every player is. web/guide.html explains it step by step.

uv run --group net python net.py test     train on the past, test on 2025
uv run --group net python net.py train    train on everything, for live predictions
"""
import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

import bots
import features
import history

SAVED = Path(__file__).parent / "data" / "net.pt"
SETUP = {"size": 8, "team_size": 4, "hidden": 16, "drop": 0.3, "lr": 3e-4, "slow": 1, "decay": 0.1, "old": 0.02, "half": 0.5, "maps": 0.5, "rounds": 0.5,
         "stats": 0.1, "window": 20, "epochs": 6}
CONTEXT, STATS = 8, len(features.SHOW)


# ---------------------------------------------------------------- 1. the data: series -> tables of numbers

def usable(m):
    return bool(m["pa"] and m["pb"]) and len(m["pa"]) == len(m["pb"]) == 5 and len({*m["pa"], *m["pb"]}) == 10


def tables(series):
    """Turn a list of series (in date order) into tensors. Unplayed series are allowed: they get weight 0."""
    n, pid, tid = len(series), {}, {}
    t = {"people": np.zeros((n, 2, 5), int), "teams": np.zeros((n, 2), int), "stats": np.full((n, 2, 5, STATS), np.nan),
         "maps": np.zeros((n, 2)), "share": np.zeros(n), "rounds": np.zeros((n, 2)), "won": np.zeros(n), "need": np.zeros(n), "gap": np.zeros((n, 2, 5)),
         "team_gap": np.zeros((n, 2)), "n": np.zeros((n, 2, 5)), "top": np.zeros(n), "modern": np.zeros(n), "year": np.zeros(n, int),
         "played": np.zeros(n), "day": np.zeros(n), "first": np.zeros((n, 2, 5), bool), "team_first": np.zeros((n, 2), bool)}
    seen, count, level, steps = {}, {}, {}, []
    for i, m in enumerate(series):
        t["need"][i], t["top"][i], t["year"][i] = m["wins_needed"], m["top"], m["year"]
        t["modern"][i], t["day"][i] = m["main"] and m["year"] >= 2023, m["date"].timestamp() / 86400
        ids = []
        for s, side in enumerate("ab"):
            t["teams"][i, s] = tid.setdefault(m[side], len(tid))
            t["team_gap"][i, s] = (m["date"] - seen.get(("t", m[side]), m["date"])).days
            t["team_first"][i, s] = ("t", m[side]) not in seen
            ids.append(("t", m[side]))
            for j, p in enumerate(m["p" + side]):
                t["people"][i, s, j] = pid.setdefault(p, len(pid))
                t["gap"][i, s, j] = (m["date"] - seen.get(p, m["date"])).days
                t["n"][i, s, j], t["first"][i, s, j] = count.get(p, 0), p not in seen
                ids.append(p)
        step = max(level.get(x, 0) for x in ids)  # the first step after everyone here last played
        while len(steps) <= step:
            steps.append([])
        steps[step].append(i)
        if m["a_won"] is None:
            continue
        for x in ids:
            level[x], seen[x], count[x] = step + 1, m["date"], count.get(x, 0) + len(m["games"])
        t["played"][i], t["won"][i] = 1, m["a_won"]
        for g in m["games"]:
            t["maps"][i] += [g["a"] > g["b"], g["b"] > g["a"]]
            t["rounds"][i] += [g["a"], g["b"]]
            t["share"][i] += min(1, max(0, 0.5 + (g["a"] - g["b"]) / 26))
        shown = [x for x in map(features.judge, m["games"]) if x]
        if shown:
            all_maps = np.array(shown)
            have = np.isfinite(all_maps)
            t["stats"][i] = np.where(have.any(0), np.nan_to_num(all_maps).sum(0) / np.maximum(1, have.sum(0)), np.nan)
    out = {k: torch.tensor(v, dtype={"i": torch.long, "b": torch.bool}.get(v.dtype.kind, torch.float32)) for k, v in t.items()}
    return out, [torch.tensor(s) for s in steps], (len(pid), len(tid))


# ---------------------------------------------------------------- 2. the network

def small_net(inputs, hidden, outputs, drop):
    """Two layers. The last one starts at zero, so at first this adds nothing: it has to earn its influence."""
    last = nn.Linear(hidden, outputs)
    nn.init.zeros_(last.weight), nn.init.zeros_(last.bias)
    return nn.Sequential(nn.Dropout(drop), nn.Linear(inputs, hidden), nn.GELU(), nn.Dropout(drop), last)


def first_only(n, value):
    return nn.Parameter(torch.tensor([value] + [0.0] * (n - 1)))


def softplus_inverse(x):
    return float(np.log(np.expm1(max(x, 1e-3))))


class Net(nn.Module):
    """Every player and team has a memory: a few numbers. The first is a rating, like in Elo. The others start
    without a meaning, and training finds a use for them."""

    def __init__(self, start, size=8, team_size=4, hidden=32, drop=0.2, **_):
        super().__init__()
        d, t, one, two = size, team_size, start["Players"], start["Rounds"]
        number = lambda x: nn.Parameter(torch.tensor(float(x)))
        # it starts as the Average bot: player ratings + team ratings, with their tuned settings
        self.newcomer, self.new_team = nn.Parameter(torch.zeros(d)), nn.Parameter(torch.zeros(t))
        self.like_mates = number(one["mates"])  # 1: a newcomer is as good as the known teammates
        self.forget = nn.Parameter(torch.tensor([softplus_inverse(-np.log(one["winter"])), -4.0]))  # how fast memories fade
        self.worth, self.team_worth = first_only(d, one["spread"]), first_only(t, two["spread"])  # what each number says about strength
        self.step, self.team_step = first_only(d, one["k"]), first_only(t, two["k"])  # how much a surprise changes each number
        self.margin = nn.Parameter(torch.logit(torch.tensor([one["margin"], two["margin"]]), eps=0.02))  # round score (high) or just who won (low)
        self.fresh = number(one["fresh"])  # new players' ratings move faster
        self.star = first_only(d, one["acs"])  # credit for a high combat score
        self.series_scale, self.round_scale = number(1), number(0.3)
        # the neural networks that correct it
        self.fix_strength = small_net(2 * d + t, hidden, 1, drop)
        self.fix_player = small_net(3 * STATS + CONTEXT + d, hidden, d, drop)
        self.fix_team = small_net(CONTEXT + t, hidden, t, drop)
        self.guess_stats = small_net(d + 2 * (2 * d + t), hidden, STATS, drop)

    def recall(self, people, teams, b):
        """Memories before a match: faded by time, and newcomers get their teammates' average."""
        fade = lambda x, start, days, rate: start + (x - start) * torch.exp(-F.softplus(rate) * days / 365).unsqueeze(-1)
        known = ~b["first"].unsqueeze(-1)
        mine = fade(people[b["people"]], self.newcomer, b["gap"], self.forget[0])
        mates = (mine * known).sum(2, keepdim=True) / known.sum(2, keepdim=True).clamp(min=1)
        start = torch.where(known.any(2, keepdim=True), self.newcomer + self.like_mates * (mates - self.newcomer), self.newcomer)
        ours = fade(teams[b["teams"]], self.new_team, b["team_gap"], self.forget[1])
        return torch.where(known, mine, start), torch.where(b["team_first"].unsqueeze(-1), self.new_team, ours)

    def predict(self, people, teams):
        """people: matches x 2 x 5 x d, teams: matches x 2 x t.
        Returns team A's lead in strength, the two halves of it, and each player's expected stats."""
        side = torch.cat([people.mean(2), people.amax(2), teams], -1)
        by_players, by_team = people.mean(2) @ self.worth, teams @ self.team_worth
        power = (by_players + by_team) / 2 + self.fix_strength(side).squeeze(-1)
        wide = lambda x: x.unsqueeze(2).expand(-1, -1, 5, -1)
        lead = lambda x: x[:, 0] - x[:, 1]
        return lead(power), (lead(by_players), lead(by_team)), self.guess_stats(torch.cat([people, wide(side), wide(side.flip(1))], -1))

    def learn(self, people, teams, b, gap, halves):
        """New memories after the result. b: the rows of this step's matches."""
        sign = torch.tensor([1.0, -1.0], device=gap.device)
        one, both = lambda x: x.unsqueeze(1) * sign, lambda x: x.unsqueeze(1).expand(-1, 2)  # seen from each team's side
        played = b["maps"].sum(1)
        surprise = []  # result minus expectation, for the player half and the team half
        for half, worth, margin in zip(halves, (self.worth, self.team_worth), torch.sigmoid(self.margin)):
            result = (1 - margin) * b["maps"][:, 0] + margin * b["share"]
            surprise.append(one(result - played * torch.sigmoid(half / worth[0])))
        share = one(2 * b["share"] / played.clamp(min=1) - 1)
        context = torch.stack([*surprise, share, one((b["maps"][:, 0] - b["maps"][:, 1]) / played.clamp(min=1)), one(gap), one(2 * b["won"] - 1), both(b["need"] / 3)], -1)
        ago = lambda days: torch.log1p(days).unsqueeze(-1) / 5
        fair = lambda x, dims: 0.1 * (torch.tanh(x) - torch.tanh(x).mean(dims, keepdim=True))  # small, and one side's gain is the other's loss

        fix = fair(self.fix_team(torch.cat([teams, context, ago(b["team_gap"])], -1)), 1)
        new_teams = teams + self.team_step * surprise[1].unsqueeze(-1) + fix

        known = torch.isfinite(b["stats"])
        stats = torch.nan_to_num(b["stats"])
        in_team = stats - stats.mean(2, keepdim=True)  # better than the teammates?
        x = torch.cat([people, stats, in_team, known.float(), context.unsqueeze(2).expand(-1, -1, 5, -1), ago(b["gap"])], -1)
        speed = 1 + self.fresh / (1 + b["n"] / 10)
        new_people = (people + self.step * (surprise[0].unsqueeze(-1) * speed).unsqueeze(-1)
                      + self.star * in_team[..., :1] * played.view(-1, 1, 1, 1) + fair(self.fix_player(x), (1, 2)))
        return new_people, new_teams


def series_chance(p, need):
    """Chance of winning a best of 1, 3 or 5 if each map is won with chance p."""
    return torch.where(need == 1, p, torch.where(need == 2, p**2 * (3 - 2 * p), p**3 * (10 - 15 * p + 6 * p**2)))


# ---------------------------------------------------------------- 3. walking through history

def losses(net, gap, guess, b, weight, c):
    """How wrong the predictions were. Four questions, so that every match teaches a lot."""
    p = torch.sigmoid(net.series_scale * gap)
    chance = series_chance(p, b["need"]).clamp(1e-4, 1 - 1e-4)
    who_won = F.binary_cross_entropy(chance, b["won"], reduction="none")
    maps = -(b["maps"] * torch.stack([F.logsigmoid(gap), F.logsigmoid(-gap)], 1)).sum(1) / b["maps"].sum(1).clamp(min=1)
    k = gap * net.round_scale
    rounds = -(b["rounds"] * torch.stack([F.logsigmoid(k), F.logsigmoid(-k)], 1)).sum(1) / b["rounds"].sum(1).clamp(min=1)
    known = torch.isfinite(b["stats"])
    stats = (torch.nan_to_num(b["stats"]) - guess).pow(2) * known
    stats = stats.sum((1, 2, 3)) / known.sum((1, 2, 3)).clamp(min=1)
    return ((who_won + c["maps"] * maps + c["rounds"] * rounds + c["stats"] * stats) * weight).sum()


def walk(net, t, steps, sizes, weight, c, opt=None):
    """Go through all matches in order: predict, then update the memories. With opt, also train.
    Returns team A's chance in every series, as predicted before it was played."""
    device = weight.device
    people, teams = torch.zeros(sizes[0], net.newcomer.numel(), device=device), torch.zeros(sizes[1], net.new_team.numel(), device=device)
    chances, loss = torch.full((len(weight),), float("nan"), device=device), torch.zeros((), device=device)
    cut = np.random.randint(1, c["window"] + 1)  # cut in different places every time
    net.train(opt is not None)
    for n, rows in enumerate(steps):
        b = {k: v[rows] for k, v in t.items()}
        mine, ours = net.recall(people, teams, b)
        gap, halves, guess = net.predict(mine, ours)
        chances[rows] = series_chance(torch.sigmoid(net.series_scale * gap), b["need"]).detach()
        if opt:
            loss = loss + losses(net, gap, guess, b, weight[rows], c)
        done = b["played"] > 0
        new_people, new_teams = net.learn(mine, ours, b, gap, halves)
        people = people.index_put((b["people"][done],), new_people[done])
        teams = teams.index_put((b["teams"][done],), new_teams[done])
        if opt and ((n + cut) % c["window"] == 0 or n == len(steps) - 1):  # improve the network, then forget how we got here
            if loss.item() > 0:  # nothing to learn from if all of these matches are after the cutoff
                opt.zero_grad()
                (loss / 100).backward()
                nn.utils.clip_grad_norm_(net.parameters(), 1.0)
                opt.step()
            people, teams, loss = people.detach(), teams.detach(), torch.zeros((), device=device)
    return chances


# ---------------------------------------------------------------- 4. training and testing

class Job:
    """The tables on the right device. Only series before `cutoff` (a year) are trained on."""

    def __init__(self, series, device="cpu", start=None):
        self.series, self.device = [m for m in series if usable(m)], device
        self.start = start or json.loads(bots.SETTINGS.read_text())
        t, steps, self.sizes = tables(self.series)
        self.t, self.steps = {k: v.to(device) for k, v in t.items()}, [s.to(device) for s in steps]

    def train(self, c, cutoff, seed=0, watch=None):
        torch.manual_seed(seed), np.random.seed(seed)
        net = Net(self.start, **c).to(self.device)
        fixes = [p for n, p in net.named_parameters() if "fix_" in n or "guess" in n]
        rating = [p for n, p in net.named_parameters() if not ("fix_" in n or "guess" in n)]  # already good: change it slowly
        opt = torch.optim.AdamW([{"params": fixes, "weight_decay": c["decay"]},
                                 {"params": rating, "weight_decay": 0.0, "lr": c["lr"] * c["slow"]}], lr=c["lr"])
        plan = torch.optim.lr_scheduler.LambdaLR(opt, lambda e: 0.05 + 0.95 * (1 + np.cos(np.pi * e / c["epochs"])) / 2)  # ever smaller steps
        t = self.t
        weight = torch.where(t["modern"] > 0, 1.0, c["old"]) * (t["year"] < cutoff) * t["played"]
        weight = weight * 0.5 ** ((t["day"][weight > 0].max() - t["day"]) / 365 / c["half"])  # the game changes: recent matches count more
        if watch:
            watch(-1, self.chances(net, c))
        for epoch in range(c["epochs"]):
            walk(net, t, self.steps, self.sizes, weight, c, opt)
            plan.step()
            if watch:
                watch(epoch, self.chances(net, c))
        return net

    @torch.no_grad()
    def chances(self, net, c):
        return walk(net, self.t, self.steps, self.sizes, torch.ones(len(self.series), device=self.device), c).cpu().numpy()

    def score(self, p, *years):
        rows = (self.t["modern"].cpu().numpy() > 0) & np.isin(self.t["year"].cpu().numpy(), years)
        y = self.t["won"].cpu().numpy()[rows]
        return bots.logloss(p[rows], y).mean(), ((p[rows] > 0.5) == y).mean()


def mix(many):
    """Average several predictions on the log-odds scale."""
    z = np.mean([np.log(p / (1 - p)) for p in np.clip(many, 1e-4, 1 - 1e-4)], 0)
    return 1 / (1 + np.exp(-z))


def average_bot(series, settings):
    """The Average bot's chances for the same series."""
    X, names = features.build(series, settings)

    return 1 / (1 + np.exp(-X[:, names.index("p_average")]))


def test(job, c, seeds, settings):
    """Trained only on matches before 2025, tested on 2025."""
    average = average_bot(job.series, settings)
    start = time.time()
    each = [job.chances(job.train(c, 2025, s), c) for s in range(seeds)]
    print(f"trained {seeds} networks in {time.time() - start:.0f} s, {sum(p.numel() for p in Net(job.start, **c).parameters()):,} numbers each")
    net = mix(each)
    for name, p in [("Average bot", average), ("one network", each[0]), (f"{seeds} networks", net), ("networks + Average", mix([net, average]))]:
        ll, right = job.score(p, 2025)
        print(f"{name:20} 2025 log loss {ll:.4f}, {right:.1%} right")
    rows = (job.t["modern"].cpu().numpy() > 0) & (job.t["year"].cpu().numpy() == 2025)
    y = job.t["won"].cpu().numpy()[rows]
    for name, p in [("networks", net), ("networks + Average", mix([net, average]))]:
        d = bots.logloss(p[rows], y) - bots.logloss(average[rows], y)
        spread = d[np.random.default_rng(0).integers(0, len(d), (4000, len(d)))].mean(1)
        print(f"{name} vs Average: {d.mean():+.4f} ({np.quantile(spread, .025):+.4f} to {np.quantile(spread, .975):+.4f})")


def train(job, c, seeds):
    nets = [job.train(c, 9999, s).state_dict() for s in range(seeds)]
    torch.save({"setup": c, "nets": nets}, SAVED)
    print(f"saved {seeds} networks to {SAVED}")


def forecast(done, upcoming):
    """Chance of team A in each upcoming series (with lineups filled in): {match id: chance}."""
    saved = torch.load(SAVED, weights_only=True)
    job, c = Job(done + upcoming), saved["setup"]
    every = []
    for state in saved["nets"]:
        net = Net(job.start, **c)
        net.load_state_dict(state)
        every.append(job.chances(net, c))
    p = mix(every)
    return {m["id"]: float(x) for m, x in zip(job.series, p) if m["a_won"] is None}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["test", "train"])
    ap.add_argument("--seeds", type=int, default=5)
    ap.add_argument("--settings", default=str(bots.SETTINGS), help="settings of the Average bot")
    a = ap.parse_args()
    sys.stdout.reconfigure(line_buffering=True)
    start = json.loads(Path(a.settings).read_text())
    job = Job(history.without_grid(history.load()), start=start)
    if a.what == "test":
        test(job, SETUP, a.seeds, start)
    else:
        train(job, SETUP, a.seeds)
