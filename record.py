"""Record where every player is during live VCT matches: a snapshot every few seconds, from GRID's live feed.

GRID keeps no history of positions for us, so we save them while the match is on. Leave this running
(double-click record.bat) before matches start; it waits for each match by itself and stops when there is
nothing left in the next two days. It also prints the live win chance (live.py) every 30 seconds.

uv run --env-file .env python record.py
"""
import json
import sys
import time
from datetime import datetime, timedelta, timezone

import collect
import history
import lineup
import live
import predict

STEP = 10.5  # seconds from one snapshot to the next: GRID allows about 6 a minute, and asking faster gets us shut out for up to a minute
SNAPSHOT = """query($id: ID!) { seriesState(id: $id) { started finished games { sequenceNumber started finished map { name }
  segments { sequenceNumber teams { name objectives { type completionCount } } }
  teams { name side score players { name ... on GamePlayerStateValorant { position { x y } alive currentHealth kills
    character { name } inventory { items { name equipped } } } } } } } }"""
GUNS = ["operator", "odin", "vandal", "phantom", "outlaw", "guardian", "ares", "bulldog", "marshal", "judge", "spectre", "bucky",
        "stinger", "bandit", "sheriff", "ghost", "frenzy", "shorty", "classic"]  # as GRID spells them, the best first


def compact(state):
    """The game being played now: (game number, map, round number, [[team, side, player, x, y, alive, health, agent, kills this map,
    gun, whether this team has planted]])."""
    games = [g for g in state["games"] if g["started"] and not g["finished"]]
    if not games:
        return None
    g = games[-1]
    rows, now = [], (g["segments"] or [{}])[-1]
    planted = {t["name"] for t in now.get("teams") or [] if any(o["type"] == "plantBomb" for o in t.get("objectives") or [])}
    for t in g["teams"]:
        for p in t["players"]:
            pos = p.get("position") or {}
            items = {(i.get("name") or "").lower() for i in (p.get("inventory") or {}).get("items") or []}
            rows.append([t["name"], t["side"], p["name"], round(pos.get("x") or 0, 1), round(pos.get("y") or 0, 1),
                         bool(p.get("alive")), p.get("currentHealth"), (p.get("character") or {}).get("name"), p.get("kills"),
                         next((w for w in GUNS if w in items), ""), int(t["name"] in planted)])
    return g["sequenceNumber"], (g["map"] or {}).get("name"), len(g["segments"] or []), rows


def save(db, sid, snap):
    game, name, rnd, rows = snap
    db.execute("insert into grid_positions values (?,?,?,?,?,?)",
               (sid, datetime.now(timezone.utc).isoformat(timespec="seconds"), game, name, rnd, json.dumps(rows)))
    db.commit()


def watch(db, m, sid, p, done=None):
    """Follow one match until it is over (or 6 hours). Returns the number of snapshots saved.
    p: the bot's chance before the match; done: played matches, to redo the chance with the real fives (lineup.py)."""
    end, saved, last_print, last = time.time() + 6 * 3600, 0, 0, None
    checked = p is None or done is None or str(m["id"]) in lineup.saved()
    before, p = p, (lineup.chance(m, p) if p is not None else None)
    while time.time() < end:
        asked = time.time()
        s = (collect.grid("live-data-feed/series-state/graphql", SNAPSHOT, {"id": sid}).get("data") or {}).get("seriesState")
        if s and s["finished"]:
            break
        snap = compact(s) if s and s["started"] else None
        if s and not checked and lineup.from_state(s, m["a_name"], m["b_name"]):
            checked = True
            try:
                p, row = lineup.update(done, m, db, s, before)
                if row:
                    lineup.save(row)
                    print(f"Lineup change ({live.lineup_text(row)}): {m['a_name']} {p:.0%} with the real fives (before {before:.0%})", flush=True)
            except Exception as e:  # recording matters more than this
                print(f"Lineup check skipped: {e}", flush=True)
        if snap and snap != last:
            save(db, sid, snap)
            saved, last = saved + 1, snap
        if snap and time.time() - last_print > 30:
            maps = [(next(t["score"] for t in g["teams"] if history.key(t["name"]) == history.key(m["a_name"])),
                     next(t["score"] for t in g["teams"] if history.key(t["name"]) != history.key(m["a_name"])))
                    for g in s["games"] if g["finished"]]
            now = [t["score"] for t in s["games"][snap[0] - 1]["teams"]]
            mine = now if history.key(s["games"][snap[0] - 1]["teams"][0]["name"]) == history.key(m["a_name"]) else now[::-1]
            if p is not None:
                chance = live.live_chance(p, m["wins_needed"], maps, *mine)
                print(f"{datetime.now():%H:%M}  {m['a_name']} vs {m['b_name']}  map {snap[0]} {snap[1] or ''} {mine[0]}-{mine[1]}"
                      f"  ->  {m['a_name']} {chance:.0%}   ({saved} snapshots)", flush=True)
            last_print = time.time()
        time.sleep(max(0, STEP - (time.time() - asked)) if snap else 60)
    return saved


def main():
    db, seen = collect.open_db(), set()
    while True:
        done, upcoming = history.load(upcoming=True)
        now = datetime.now(timezone.utc)
        soon = sorted((m for m in upcoming if m["tournament"].startswith("VCT") and m["status"] in ("not_started", "running")
                       and now - timedelta(hours=6) < m["date"] < now + timedelta(days=2) and m["id"] not in seen), key=lambda m: m["date"])
        if not soon:
            print("No VCT match in the next two days. Stopping.")
            return
        m = soon[0]
        wait = (m["date"] - now).total_seconds() - 300
        if wait > 0:
            print(f"Next: {m['a_name']} vs {m['b_name']} at {m['date']:%d %b %H:%M} UTC. Waiting {wait / 3600:.1f} hours.", flush=True)
            time.sleep(min(wait, 3600))  # wake up at least every hour: matches get moved
            collect.results(db)
            continue
        collect.grid_list(db)
        sid = live.grid_id(db, m)
        if not sid:
            print(f"{m['a_name']} vs {m['b_name']} is not on GRID yet, trying again in 5 minutes.", flush=True)
            time.sleep(300)
            collect.results(db)
            continue
        row = {(r["match"], r["bot"]): r for r in predict.saved()}.get((str(m["id"]), "Champion"))
        p = None if not row else float(row["p_a"]) if row["team_a"] == m["a_name"] else 1 - float(row["p_a"])
        print(f"Recording {m['a_name']} vs {m['b_name']} (GRID {sid})", flush=True)
        n = watch(db, m, sid, p, done)
        seen.add(m["id"])
        print(f"Done: {n} snapshots saved.", flush=True)
        collect.results(db)  # so this match shows as finished


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        main()
    except KeyboardInterrupt:
        pass
