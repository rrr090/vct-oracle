"""The real five: when a match goes live, GRID lists who is playing. If that is not the five the bot expected,
run the bot again with the real players and move its chance by the difference.

Before a match the bot only knows each team's roster (PandaScore), which can include substitutes, or miss a
stand-in. With the five who really played, the Solver was 0.007 better in log loss on the one in five
series where the lineup changed (2025-26, see the write-up).

The prediction saved before the match (predictions.csv) is never changed: the bot's record stays fair.
The new chance goes into lineups.csv, and from there into the live win chance and the match page.
"""
import csv
import math
import re
from datetime import datetime, timezone
from pathlib import Path

import history
import predict

LOG = Path(__file__).parent / "lineups.csv"
COLS = ["made", "match", "team_a", "team_b", "out_a", "in_a", "out_b", "in_b", "before", "after"]


LEET = str.maketrans("013457", "oieast")


def squash(name):
    """A name without case, accents, trailing digits, digits for letters or doubled letters:
    'Clickk' and 'click', 'Klaus1' and 'klaus', 'n1a' and 'nia'."""
    s = re.sub(r"\d+$", "", history.plain(name).lower()).translate(LEET)
    return re.sub(r"(.)\1+", r"\1", re.sub(r"\W", "", s))


def names_of(five, expected, known):
    """GRID's spellings of a team's five as the bot knows them. expected: the team's roster; known: every player the
    bot rated. Roster players named exactly are taken first; only the roster names left over can match by spelling,
    so a stand-in is never folded into a regular who is also playing. For each other name, in order:
    the same squashed name as a leftover roster name (GRID's 'Lazz' is the roster's 'laz', even when GRID also rated
    a 'lazz'); one squashed name starting the other (at least 4 letters: 'papii' and 'papichulo'); exact among known
    players (a real stand-in); the same squashed name as exactly one known player. Otherwise a newcomer."""
    keys = [history.player(n) for n in five]
    out = [k if k in expected else None for k in keys]
    left = [e for e in expected if e not in out]
    for i, k in enumerate(keys):
        if out[i]:
            continue
        s = squash(k)
        short = lambda t: min(len(s), len(t)) >= 4 and (t.startswith(s) or s.startswith(t))
        hit = (next((e for e in left if len(s) >= 3 and squash(e) == s), None)
               or next((e for e in left if short(squash(e))), None))
        if hit:
            left.remove(hit)
        elif k in known:
            hit = k
        else:
            same = [p for p in known if len(s) >= 3 and squash(p) == s]
            hit = same[0] if len(same) == 1 else k
        out[i] = hit
    return out


def name_of(grid_name, expected, known):
    """One player's name as the bot knows them (see names_of)."""
    return names_of([grid_name], expected, known)[0]


def from_state(state, a_name, b_name):
    """The two fives from a GRID series state: ([names of A], [names of B]), or None before players are listed."""
    for g in sorted(state.get("games") or [], key=lambda g: g["sequenceNumber"]):
        teams = g.get("teams") or []
        if len(teams) != 2 or any(len([p for p in t.get("players") or [] if p.get("name")]) < 5 for t in teams):
            continue
        names = [[p["name"] for p in t["players"] if p.get("name")][:5] for t in teams]
        ka, kb = history.key(a_name), history.key(b_name)
        first, second = (history.key(t["name"]) for t in teams)
        if first == kb or second == ka:
            names.reverse()
        elif first != ka and second != kb:
            return None  # can't tell which team is which
        return names[0], names[1]
    return None


def shift(before, guess, real):
    """The saved chance, moved in log-odds by how much the real five changes the bot's chance."""
    logit = lambda p: math.log(p / (1 - p))
    clip = lambda p: min(max(p, 1e-4), 1 - 1e-4)
    return 1 / (1 + math.exp(-(logit(clip(before)) + logit(clip(real)) - logit(clip(guess)))))


def expected(done, m, db):
    """The fives the bot assumed before the match (as in predict.forecast)."""
    five, _ = predict.lineups(history.without_grid(done) if m["top"] else done, db)
    return five.get(m["a"], []), five.get(m["b"], [])


def update(done, m, db, state, before, now=None):
    """The chance for team A with the real fives: (chance, row for lineups.csv, or None if nothing changed or not known yet)."""
    got = from_state(state, m["a_name"], m["b_name"])
    if not got:
        return before, None
    guess = expected(done, m, db)
    known = {p for s in (history.without_grid(done) if m["top"] else done) for p in (s["pa"] or []) + (s["pb"] or [])}
    real = [names_of(names, g, known) for names, g in zip(got, guess)]
    if all(set(r) == set(g) for r, g in zip(real, guess)):
        return before, None
    c = predict.forecast(done, [m | {"id": "guess"}, m | {"id": "real"}], db, fives={"real": tuple(real)})
    after = round(shift(before, c["guess"]["Champion"], c["real"]["Champion"]), 3)
    out = lambda r, g: " ".join(sorted(set(g) - set(r)))
    row = {"made": (now or datetime.now(timezone.utc)).isoformat(timespec="seconds"), "match": str(m["id"]),
           "team_a": m["a_name"], "team_b": m["b_name"],
           "out_a": out(real[0], guess[0]), "in_a": " ".join(sorted(set(real[0]) - set(guess[0]))),
           "out_b": out(real[1], guess[1]), "in_b": " ".join(sorted(set(real[1]) - set(guess[1]))),
           "before": f"{before:.3f}", "after": f"{after:.3f}"}
    return after, row


def save(row):
    new = not LOG.exists()
    with LOG.open("a", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, COLS)
        if new:
            w.writeheader()
        w.writerow(row)


def saved():
    """{match id: last row} of lineups.csv."""
    return {r["match"]: r for r in csv.DictReader(LOG.open(encoding="utf-8"))} if LOG.exists() else {}


def chance(m, before):
    """The chance for team A to start the live count from: the lineup one if the real five changed it."""
    r = saved().get(str(m["id"]))
    if not r:
        return before
    p = float(r["after"])
    return p if r["team_a"] == m["a_name"] else 1 - p
