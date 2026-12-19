"""Build the web page: uv run python page.py, then open web/index.html."""
import colorsys
import io
import json
import math
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from itertools import combinations
from pathlib import Path
from statistics import median

import collect
import history
import lineup
import live
import predict
import qualifiers
import sim

WEB = Path(__file__).parent / "web"
LOGO = 96  # pixels: logos are saved this size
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
                           "best_of": m["wins_needed"] * 2 - 1, "bot": r["bot"], "won": m["a_won"], "score": maps_won(m)}
    for r in lineup.saved().values():  # the real fives, if they changed the bot's chance once the match went live
        m = out.get(r["match"])
        if m:
            flip = r["team_a"] != m["a"]
            p = float(r["after"])
            m["lineup"] = {"p": round(1 - p, 3) if flip else p,
                           "in": [r["in_b"].split(), r["in_a"].split()] if flip else [r["in_a"].split(), r["in_b"].split()],
                           "out": [r["out_b"].split(), r["out_a"].split()] if flip else [r["out_a"].split(), r["out_b"].split()]}
    return sorted(out.values(), key=lambda m: m["starts"])


WIN = {"opponentEliminated": 0, "bombExploded": 1, "bombDefused": 2, "timeExpired": 3}  # how a round ended


def replay(state, a_name, b_name=""):
    """The real rounds of a finished match, from GRID, with team A first: [{map, score, players, rounds}].
    players: [[name, kills, deaths] for each side]. A round: [winner (0 is A), A attacked (1/0), how it ended (WIN),
    spike planted (1/0), kills by A, kills by B, first kill by A (1/0)], and if GRID says who did what, also
    [[kills, deaths, gun] for each player, side by side], who planted and who defused (their place in the five, or -1).
    agents: what each player played. None if GRID's teams don't match."""
    out = []
    for g in state.get("games") or []:
        teams = g.get("teams") or []
        if len(teams) != 2 or not g.get("segments"):
            continue
        key = [history.key(t["name"]) for t in teams]
        k = key.index(history.key(a_name)) if history.key(a_name) in key else 1 - key.index(history.key(b_name)) if history.key(b_name) in key else None
        if k is None:  # names differ, like "M&M" and "MnM": then the other team's name must match
            return None
        ta, tb = teams[k], teams[1 - k]
        rounds = []
        for seg in sorted(g["segments"], key=lambda x: x["sequenceNumber"]):
            side = {t["id"]: t for t in seg["teams"]}
            a, b = side.get(ta["id"]), side.get(tb["id"])
            if not a or not b:
                continue
            w = a if a["won"] else b
            attacker = a if a["side"] == "attacker" else b
            planted = any(o["type"] == "plantBomb" for o in attacker.get("objectives") or [])
            rounds.append([0 if a["won"] else 1, int(a["side"] == "attacker"), WIN.get(w.get("winType"), 0), int(planted),
                           a.get("kills") or 0, b.get("kills") or 0, int(bool(a.get("firstKill"))),
                           *who(seg, a, b, attacker, ta, tb)])
        out.append({"game": g["sequenceNumber"], "map": ((g.get("map") or {}).get("name") or "").title(), "score": [ta.get("score"), tb.get("score")], "rounds": rounds,
                    "players": [[[p["name"], p.get("kills"), p.get("deaths")] for p in t.get("players") or []] for t in (ta, tb)]})
        agents = [[slug(p) for p in t.get("players") or []] for t in (ta, tb)]
        if all(x for side in agents for x in side):
            out[-1]["agents"] = agents
    return out or None


def slug(player):
    """The agent someone plays, as in web/maps.js: "kayo" for KAY/O."""
    return ((player.get("character") or {}).get("name") or "").lower().replace("/", "")


def who(seg, a, b, attacker, ta, tb):
    """What each player did in one round (see replay), or nothing if GRID doesn't say."""
    if not a.get("players") or not b.get("players"):
        return []
    sides = []
    for team, side in ((ta, a), (tb, b)):
        got = {p["name"]: p for p in side["players"]}
        sides.append([got.get(p["name"]) or {} for p in team.get("players") or []])
    gun = lambda p: max(p.get("weaponKills") or [], key=lambda w: w["count"], default={}).get("weaponName", "")
    did = lambda five, what: next((i for i, p in enumerate(five) if any(o["type"] == what for o in p.get("objectives") or [])), -1)
    att, dfn = (sides[0], sides[1]) if attacker is a else (sides[1], sides[0])
    return [[[[p.get("kills") or 0, p.get("deaths") or 0, gun(p)] for p in five] for five in sides], did(att, "plantBomb"), did(dfn, "defuseBomb")]


GAP, HOLE = 15, 30  # seconds: a longer gap between two recordings is a hole, skipped on screen; the longest hole a round may have


def spawn(name):
    """Where attackers start on a map, as a game position. None if we don't have the map."""
    m = json.loads((WEB / "maps.js").read_text(encoding="utf-8").split("const ARENA_MAPS = ")[1].split(";\n")[0]).get(name)
    if not m:
        return None
    (a, b, c), (d, e, f) = m["game"]
    x, y = m["attack"][0] + .5 - c, m["attack"][1] + .5 - f
    return (e * x - b * y) / (a * e - b * d), (a * y - d * x) / (a * e - b * d)


def tracks(rows, players, home=None, deaths=None):
    """The rounds of one map recorded live (record.py): {round, from 0: {"s": [[seconds, [x, y, alive, kills, health, gun] for each of
    the ten players]], "plant": when the spike was planted, if we know, "holes": [[when, seconds missing]]}}. Only rounds recorded from
    the moment attackers leave their base to the end, with at most one hole. rows: (time, round from 1, json of the players). players: the
    names, team A's five then team B's. home: where attackers start. deaths: {round, from 0: how many really died}."""
    by = {}
    for at, rnd, text in rows:
        got = {r[2]: r for r in json.loads(text)}
        if all(p in got for p in players):  # the same ten as on the scoreboard
            by.setdefault(rnd - 1, []).append((datetime.fromisoformat(at).timestamp(), [got[p] for p in players]))
    out, dead = {}, lambda ps: sum(not p[5] for p in ps)

    def second(ps):  # how far the attackers are from base: the second farthest, as one may be out on his own
        return sorted((math.dist(p[3:5], home) for p in ps if p[1] == "attacker" and p[5]), reverse=True)[1:2] or [0]

    if home:  # until the round starts they can't get past the barriers, about this far out
        wait = median([second(v[0][1])[0] for v in by.values() if not dead(v[0][1])] or [0]) + 1000
    for rnd, snaps in by.items():
        if home:
            left = next((i for i, (_, ps) in enumerate(snaps) if dead(ps) or second(ps)[0] > wait), 0)
        else:
            first = snaps[0][1]
            left = next((i for i, (_, ps) in enumerate(snaps) if any(abs(p[3] - h[3]) + abs(p[4] - h[4]) > 1200 for p, h in zip(ps, first))), 0)
        snaps = snaps[max(0, left - 1):]
        gaps = [b[0] - a[0] for a, b in zip(snaps, snaps[1:])]
        holes = [g for g in gaps if g > GAP]
        if len(snaps) < 4 or dead(snaps[0][1]) > 1 or len(holes) > 1 or any(g > HOLE for g in holes):
            continue
        if deaths is not None and dead(snaps[-1][1]) < deaths.get(rnd, 0) - 2:  # missed the end
            continue
        t, moments, skipped = 0, [], []
        for i, (_, ps) in enumerate(snaps):
            if i and gaps[i - 1] > GAP:
                skipped.append([round(t, 1), round(gaps[i - 1])])
            t += 0 if not i else 3 if gaps[i - 1] > GAP else gaps[i - 1]
            moments.append([round(t, 1), *([round(p[3]), round(p[4]), int(p[5]), p[8] if len(p) > 8 else 0, p[6] if p[6] is not None else 100, p[9] if len(p) > 9 else ""] for p in ps)])
        out[rnd] = {"s": moments, "plant": next((m[0] for m, (_, ps) in zip(moments, snaps) if any(len(p) > 10 and p[10] for p in ps)), None)}
        if skipped:
            out[rnd]["holes"] = skipped
    return out


def replays(db, done, shown):
    """{match id: real rounds} for the finished matches on the page that GRID has round by round."""
    info, out = {str(m["id"]): m for m in done}, {}
    for s in shown:
        m = info.get(s["id"])
        if s["won"] is None or not m:
            continue
        sid = live.grid_id(db, m)
        row = sid and db.execute("select json from grid_rounds where id = ?", (sid,)).fetchone()
        r = row and replay(json.loads(row[0]), m["a_name"], m["b_name"])
        for x in r or []:
            rows = db.execute("select at, round, json from grid_positions where series = ? and game = ? order by at", (sid, x.pop("game"))).fetchall()
            five = [[p[0] for p in side] for side in x["players"]]
            deaths = {i: sum(p[1] for side in y[7] for p in side) for i, y in enumerate(x["rounds"]) if len(y) > 7}
            got = tracks(rows, five[0] + five[1], spawn(x["map"]), deaths) if rows and [len(f) for f in five] == [5, 5] else {}
            if got:
                x["tracks"] = got
        if r:
            out[s["id"]] = r
    return out


def comps(db, names, five, days=200):
    """What each team usually plays: ({team: {map: the agents of its newest game there, in the order of its likely five}},
    {map: the five agents pro teams pick most there})."""
    want, out, often = {history.key(n): n for n in names}, {}, {}
    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    for (text,) in db.execute("select t.json from grid_state t join grid_series s on s.id = t.id where t.finished = 1 and s.start > ? order by s.start desc", (since,)):
        for g in json.loads(text).get("games") or []:
            where = ((g.get("map") or {}).get("name") or "").title()
            for t in g.get("teams") or []:
                played = {p["name"].lower(): slug(p) for p in t.get("players") or []}
                if len(played) != 5 or not all(played.values()) or not where:
                    continue
                often.setdefault(where, Counter())[",".join(sorted(played.values()))] += 1
                n = want.get(history.key(t["name"]))
                if n and where not in out.setdefault(n, {}):
                    mine = [played.pop(p.lower(), None) for p in (five.get(n) or [])[:5]]
                    out[n][where] = ",".join(a or played.pop(next(iter(played))) for a in mine + [None] * (5 - len(mine)))
    return out, {where: c.most_common(1)[0][0] for where, c in often.items()}


def map_pool(db):
    """The seven maps the pros play now: the most common ones in GRID's newest matches."""
    rows = db.execute("select r.json from grid_rounds r join grid_series s on s.id = r.id order by s.start desc limit 80")
    n = Counter(((g.get("map") or {}).get("name") or "").title() for (text,) in rows for g in json.loads(text).get("games") or [])
    return [name for name, _ in n.most_common(8) if name][:7]


def maps_won(m):
    """[maps won by a, maps won by b], or None before any map is played."""
    games = m.get("games") or []
    return [sum(g["a"] > g["b"] for g in games), sum(g["b"] > g["a"] for g in games)] if games else None


def profiles(done, names, five, ranked, last=10):
    """For each team name: its likely five, its place in the power ranking (if it has one) and its last results,
    newest first: [date, event, opponent, won, maps won, maps lost]."""
    ids, recent = {}, {n: [] for n in names}
    for m in done:
        for s, o in (("a", "b"), ("b", "a")):
            n = m[s + "_name"]
            if n in recent:
                ids[n] = m[s]
                x, y = maps_won(m) or [0, 0]
                mine, theirs = (x, y) if s == "a" else (y, x)
                recent[n].append([m["date"].isoformat(), m["tournament"], m[o + "_name"], int(bool(m["a_won"]) == (s == "a")), mine, theirs])
    rank = {t["team"]: (i + 1, t) for i, t in enumerate(ranked)}
    out = {}
    for n in names:
        row = {"recent": recent[n][::-1][:last], "five": five.get(ids.get(n), [])}
        if n in rank:
            i, t = rank[n]
            row |= {"rank": i, "p": t["p"], "five": t["five"], "new": t["new"]}
        out[n] = row
    return out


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
    forecast = predict.forecast(done, games, db)
    chance = {(g["a"], g["b"]): forecast[g["id"]]["Champion"] for g in games}
    wins = dict.fromkeys(ids, 0.0)
    for (a, b), p in chance.items():
        wins[a] += p
        wins[b] += 1 - p
    five, sure = predict.lineups(done, db)
    order = sorted(ids, key=lambda t: -wins[t])
    vs = versus(order, chance)
    return [{"team": name[t], "p": round(wins[t] / (len(ids) - 1), 3), "five": five[t], "vs": vs[t],
             "new": [p for p in five[t] if p not in last[t]], "sure": t in sure} for t in order]


def versus(order, chance):
    """{team: [its chance to beat each team in order, None against itself]}; chance holds each pair one way round."""
    get = lambda a, b: chance[a, b] if (a, b) in chance else 1 - chance[b, a]
    return {a: [None if a == b else round(get(a, b), 3) for b in order] for a in order}



def rank_moves(names, history, today, days=7):
    """Places each team moved in the power ranking (positive = up, None = new to it) since the newest ranking at least
    `days` old, or else the oldest one from an earlier day. history: {"YYYY-MM-DD": [names, best first]}."""
    earlier = sorted(d for d in history if d < today)
    if not earlier:
        return {}, None
    week = (datetime.fromisoformat(today) - timedelta(days=days)).date().isoformat()
    since = max([d for d in earlier if d <= week], default=earlier[0])
    old = {n: i for i, n in enumerate(history[since])}
    return {n: old[n] - i if n in old else None for i, n in enumerate(names)}, since


def remember_ranking(names, path=Path(__file__).parent / "data" / "rankings.json", keep=60):
    """Save today's ranking next to the earlier ones (one per day, the last 60 days) and return the moves."""
    history = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    today = datetime.now(timezone.utc).date().isoformat()
    moves = rank_moves(names, history, today)
    history[today] = names
    path.write_text(json.dumps({d: history[d] for d in sorted(history)[-keep:]}, ensure_ascii=False), encoding="utf-8")
    return moves


def team_info(db):
    """{team name: PandaScore team} as the newest match gives it: id, acronym and logo addresses."""
    out = {}
    for (j,) in db.execute("select json from pandascore order by begin_at"):
        for o in json.loads(j)["opponents"]:
            out[o["opponent"]["name"]] = o["opponent"]
    return out


def fetch_logo(url, path):
    """Download one logo and save it as a small PNG. False if it can't be had."""
    from PIL import Image
    for route in collect.ROUTES:  # system proxy, then direct
        try:
            with route.open(collect.urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=40) as r:
                image = Image.open(io.BytesIO(r.read())).convert("RGBA")
            image.thumbnail((LOGO, LOGO))
            image.save(path, optimize=True)
            return True
        except Exception:
            continue
    return False


# Brand colours of teams that have an obvious one, by tag; everyone else gets theirs from the logo.
COLORS = {"LEV": "#4fb4e8", "TYLOO": "#e2453a", "100T": "#e4292f", "PR": "#ff6f9f", "PRX": "#ff6f9f", "TL": "#2f6fd0", "VIT": "#f5dc1c", "G2": "#dfe3e6",
          "NRG": "#f0f0ec", "LOUD": "#27e04a", "T1": "#e2012d", "GE": "#2d8fe0", "NS": "#ec1c24", "TH": "#e0b45c", "EDG": "#e8432f", "KC": "#2cc3f5",
          "MIBR": "#f1c93b", "BLG": "#78b4ff", "FPX": "#f8391e", "NAVI": "#ffe100", "KRX": "#4a78ff", "DRX": "#4a78ff", "FUR": "#c9c4b8", "KRÜ": "#ff3d94",
          "RRQ": "#f6a51f", "FNC": "#ff6a13", "C9": "#1fb0ee", "FUT": "#ea2a33", "BBL": "#d8a93a", "Gen.G": "#cfa246", "SEN": "#d8123f", "ZETA": "#eceff0",
          "DFM": "#3a7de0", "EG": "#6a8bff", "WOL": "#f3b23a"}


def logo_color(path):
    """The strongest colour in a logo as #rrggbb, bright enough for a dark page; None for a black-and-white one."""
    from PIL import Image
    try:
        with Image.open(path) as im:
            raw = im.convert("RGBA").resize((48, 48)).tobytes()
        px = [raw[i:i + 3] for i in range(0, len(raw), 4) if raw[i + 3] > 128]
    except OSError:  # not a picture
        return None
    bins = {}
    for rgb in px:
        h, sat, val = colorsys.rgb_to_hsv(*(c / 255 for c in rgb))
        if sat > 0.35 and val > 0.25:
            bins.setdefault(int(h * 24) % 24, []).append((sat * val, h, sat, val))
    if sum(map(len, bins.values())) < 0.08 * max(1, len(px)):
        return None
    best = max(bins.values(), key=lambda b: sum(x[0] for x in b))
    _, h, sat, val = max(best)
    return "#" + "".join(f"{round(c * 255):02x}" for c in colorsys.hsv_to_rgb(h, min(sat, 0.85), max(val, 0.8)))


def teams(info, names, folder=WEB / "logos", fetch=fetch_logo):
    """{name: {"tag": short name, "logo": path the page loads, "color": #rrggbb}} for the teams on the page. Logos are downloaded
    once into web/logos; a team without one gets only its tag, and the page draws a badge."""
    folder.mkdir(exist_ok=True)
    out, missing = {}, []
    for n in sorted(names):
        t = info.get(n) or {}
        out[n] = {"tag": t.get("acronym") or ""}
        url = t.get("dark_mode_image_url") or t.get("image_url")  # the page is dark
        if url:
            f = folder / f"{t['id']}.png"
            missing += [] if f.exists() else [(n, url, f)]
            out[n]["file"] = f
    with ThreadPoolExecutor(8) as pool:
        got = dict(zip([n for n, _, _ in missing], pool.map(lambda x: fetch(x[1], x[2]), missing)))
    for n, row in out.items():
        f = row.pop("file", None)
        if f and got.get(n, True) and f.exists():
            row["logo"] = f"{folder.name}/{f.name}"
        color = COLORS.get(row["tag"]) or ("logo" in row and logo_color(f))
        if color:
            row["color"] = color
    print(f"logos: {sum('logo' in r for r in out.values())} of {len(out)} teams ({sum(got.values())} new)")
    return out


if __name__ == "__main__":
    db = collect.open_db()
    done, upcoming = history.load(upcoming=True)
    shown, rows, info = matches(done, upcoming), predict.saved(), {str(m["id"]): m for m in upcoming}
    maps, (five, _) = qualifiers.maps_played(done), predict.lineups(done, db)
    for m in shown:
        if m["won"] is None and m["id"] in info:
            m["why"] = why(done, info[m["id"]], rows, maps, five)
    out = {"built": datetime.now(timezone.utc).isoformat(timespec="seconds"), "matches": shown, "strong": strong_score(shown),
           "ranking": ranking(done, db), "odds": sim.odds(done, upcoming, db)}
    moves, since = remember_ranking([t["team"] for t in out["ranking"]])
    out["moves_since"] = since
    out["replays"], out["map_pool"] = replays(db, done, shown), map_pool(db)
    for t in out["ranking"]:
        if since:
            t["move"] = moves[t["team"]]
    names = {n for m in shown for n in (m["a"], m["b"])} | {t["team"] for t in out["ranking"]}
    names |= {t["team"] for e in out["odds"] for t in e["teams"]}
    names |= {n for e in out["odds"] for s in e.get("slots", []) for n in s["known"] + [t[0] for t in s["teams"]]}
    out["teams"] = teams(team_info(db), names)
    for n, row in profiles(done, names, five, out["ranking"]).items():
        out["teams"][n] |= row
    usual, out["comps"] = comps(db, names, {n: out["teams"][n]["five"] for n in names})
    for n, c in usual.items():
        out["teams"][n]["comps"] = {where: c[where] for where in out["map_pool"] if where in c}
    text = json.dumps(out, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    page = (WEB / "template.html").read_text(encoding="utf-8").replace("__DATA__", text)
    (WEB / "index.html").write_text(page, encoding="utf-8")
    print(f"web/index.html: {len(out['matches'])} matches, {len(out['ranking'])} teams, {len(out['odds'])} brackets, {len(out['replays'])} real replays")
