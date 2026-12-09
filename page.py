"""Build the web page: uv run python page.py, then open web/index.html."""
import json
from datetime import datetime, timedelta, timezone
from itertools import combinations
from pathlib import Path

import collect
import history
import predict
import qualifiers
import sim

WEB = Path(__file__).parent / "web"
STRONG = 0.795  # a "strong pick": the page shows 80% or more for one team


def matches(done, upcoming):
    """Every match in predictions.csv with the bot's last prediction before the start, and the result if known."""
    info = {str(m["id"]): m for m in done + upcoming}
    out = {}
    for r in predict.saved():
        m = info.get(r["match"])
        if not m or r["bot"] not in ("Champion", "Average", "Open") or datetime.fromisoformat(r["made"]) >= m["date"]:
            continue
        if r["bot"] != "Champion" and out.get(r["match"], {}).get("bot") == "Champion":
            continue  # show the best bot that predicted this match
        p = float(r["p_a"]) if r["team_a"] == m["a_name"] else round(1 - float(r["p_a"]), 3)
        out[r["match"]] = {"id": r["match"], "starts": m["date"].isoformat(), "event": m["tournament"], "round": m["type"].split(":")[0] if ":" in m["type"] else "",
                           "a": m["a_name"], "b": m["b_name"], "p": p, "strong": strong(p),
                           "best_of": m["wins_needed"] * 2 - 1, "bot": r["bot"], "won": m["a_won"]}
    return sorted(out.values(), key=lambda m: m["starts"])


def strong(p):
    return max(p, 1 - p) >= STRONG - 1e-9  # chances have 3 decimals; 1 - p can be a hair off


def strong_score(shown):
    """Finished strong picks from matches(): how many the bot got right, out of how many."""
    picks = [m for m in shown if m["won"] is not None and strong(m["p"])]
    return {"right": sum((m["p"] > .5) == bool(m["won"]) for m in picks), "of": len(picks)}


def bot_chances(rows, m):
    """Each bot's last chance for team A made before the start, in the order the bots first appear."""
    out = {}
    for r in rows:
        if r["match"] == str(m["id"]) and datetime.fromisoformat(r["made"]) < m["date"]:
            p = float(r["p_a"])
            out[r["bot"]] = p if r["team_a"] == m["a_name"] else round(1 - p, 3)
    return [[bot, p] for bot, p in out.items()]


def experience(maps, five):
    """Average pro maps played by a team's likely five. None if no player is known."""
    return round(sum(maps[p] for p in five) / len(five)) if five else None


def form(done, team, last=10):
    """[maps won, maps played] in the team's last few maps."""
    won = played = 0
    for m in reversed(done):
        if team not in (m["a"], m["b"]):
            continue
        for g in reversed(m["games"]):
            won += (g["a"] > g["b"]) == (team == m["a"])
            played += 1
            if played == last:
                return [won, played]
    return [won, played]


def head_to_head(done, a, b, before, days=365):
    """[series won by a, series won by b] between the two teams in the days before a date."""
    out = [0, 0]
    for m in done:
        if {m["a"], m["b"]} == {a, b} and before - timedelta(days=days) <= m["date"] < before:
            out[(m["a"] == a) != bool(m["a_won"])] += 1
    return out


def why(done, m, rows, maps, five):
    """Plain facts for an upcoming match: each bot's chance, experience, recent form and head-to-head."""
    fives = [five.get(m[s]) or [] for s in "ab"]
    return {"bots": bot_chances(rows, m), "maps": [experience(maps, f) for f in fives], "known": [len(f) for f in fives],
            "form": [form(done, m[s]) for s in "ab"], "h2h": head_to_head(done, m["a"], m["b"], m["date"])}


def ranking(done, db, least=10):
    """This year's top-league teams with today's rosters: how often the Champion expects each to win if all play all, best of 3."""
    year, count, name, last = done[-1]["year"], {}, {}, {}
    for m in done:
        for s in "ab":
            name[m[s]] = m[s + "_name"]
            if m["pa"] and m["pb"]:
                last[m[s]] = set(m["p" + s])
            if m["main"] and m["year"] == year:
                count[m[s]] = count.get(m[s], 0) + 1
    ids = [t for t, n in count.items() if n >= least]
    now = datetime.now(timezone.utc)
    games = [{"id": f"{a} {b}", "date": now, "year": now.year, "a": a, "b": b, "a_name": name[a], "b_name": name[b], "a_won": None, "tournament": "",
              "stage": "", "type": "", "wins_needed": 2, "games": [], "pa": None, "pb": None, "top": True, "main": False, "status": "not_started"}
             for a, b in combinations(ids, 2)]
    chance = predict.forecast(done, games, db)
    wins = dict.fromkeys(ids, 0.0)
    for g in games:
        p = chance[g["id"]]["Champion"]
        wins[g["a"]] += p
        wins[g["b"]] += 1 - p
    five, sure = predict.lineups(done, db)
    return [{"team": name[t], "p": round(wins[t] / (len(ids) - 1), 3), "five": five[t],
             "new": [p for p in five[t] if p not in last[t]], "sure": t in sure} for t in sorted(ids, key=lambda t: -wins[t])]


if __name__ == "__main__":
    db = collect.open_db()
    done, upcoming = history.load(upcoming=True)
    shown, rows, info = matches(done, upcoming), predict.saved(), {str(m["id"]): m for m in upcoming}
    maps, (five, _) = qualifiers.maps_played(done), predict.lineups(done, db)
    for m in shown:
        if m["won"] is None and m["id"] in info:
            m["why"] = why(done, info[m["id"]], rows, maps, five)
    out = {"built": datetime.now(timezone.utc).isoformat(timespec="seconds"), "matches": shown, "strong": strong_score(shown),
           "ranking": ranking(done, db), "odds": sim.odds(done, upcoming, db), "race": json.loads((WEB / "race_2026.json").read_text(encoding="utf-8"))}
    text = json.dumps(out, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    page = (WEB / "template.html").read_text(encoding="utf-8").replace("__DATA__", text)
    (WEB / "index.html").write_text(page, encoding="utf-8")
    print(f"web/index.html: {len(out['matches'])} matches, {len(out['ranking'])} teams, {len(out['odds'])} brackets")
