"""Build the web page: uv run python page.py, then open web/index.html."""
import json
from datetime import datetime, timezone
from itertools import combinations
from pathlib import Path

import collect
import history
import predict
import sim

WEB = Path(__file__).parent / "web"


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
        same = r["team_a"] == m["a_name"]
        out[r["match"]] = {"id": r["match"], "starts": m["date"].isoformat(), "event": m["tournament"], "round": m["type"].split(":")[0] if ":" in m["type"] else "",
                           "a": m["a_name"], "b": m["b_name"], "p": float(r["p_a"]) if same else round(1 - float(r["p_a"]), 3),
                           "best_of": m["wins_needed"] * 2 - 1, "bot": r["bot"], "won": m["a_won"]}
    return sorted(out.values(), key=lambda m: m["starts"])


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
    out = {"built": datetime.now(timezone.utc).isoformat(timespec="seconds"), "matches": matches(done, upcoming),
           "ranking": ranking(done, db), "odds": sim.odds(done, upcoming, db), "race": json.loads((WEB / "race_2026.json").read_text(encoding="utf-8"))}
    text = json.dumps(out, ensure_ascii=False, separators=(",", ":")).replace("<", "\u003c")
    page = (WEB / "template.html").read_text(encoding="utf-8").replace("__DATA__", text)
    (WEB / "index.html").write_text(page, encoding="utf-8")
    print(f"web/index.html: {len(out['matches'])} matches, {len(out['ranking'])} teams, {len(out['odds'])} brackets")
