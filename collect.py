"""Download match data into data/matches.db. Safe to stop and rerun: it only fetches what is missing.

uv run --env-file .env collect.py            everything
uv run --env-file .env collect.py results    PandaScore results and schedule
uv run --env-file .env collect.py rosters    PandaScore teams and tournament rosters (up to 700 requests)
uv run --env-file .env collect.py list       GRID list of series
uv run --env-file .env collect.py details    GRID map scores and lineups
uv run --env-file .env collect.py rounds     GRID round by round: sides, how each round ended, economy (many hours)
"""
import http.client
import json
import os
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

DB = Path(__file__).parent / "data" / "matches.db"
GRID = "https://api-op.grid.gg/"
ROUTES = [urllib.request.build_opener(), urllib.request.build_opener(urllib.request.ProxyHandler({}))]  # system proxy, direct
VALORANT = "6"
PAUSE = {"pandascore": 1.0, "grid": 1.5}  # seconds between requests


def now():
    return datetime.now(timezone.utc)


def open_db(path=DB):
    db = sqlite3.connect(path, timeout=60)
    db.executescript("""
        create table if not exists pandascore (id integer primary key, begin_at text, status text, modified_at text, json text);
        create table if not exists grid_series (id text primary key, start text, tournament text, json text);
        create table if not exists grid_state (id text primary key, finished integer, fetched text, json text);
        create table if not exists roster (tournament_id integer primary key, begin_at text, fetched text, json text);
        create table if not exists team (id integer primary key, fetched text, json text);
        create table if not exists grid_rounds (id text primary key, fetched text, json text);
        create table if not exists bracket (tournament_id integer primary key, fetched text, json text);
        create table if not exists grid_positions (series text, at text, game integer, map text, round integer, json text);
    """)
    return db


def request(source, url, headers, body=None):
    for attempt in range(6):
        time.sleep(PAUSE[source])
        try:
            req = urllib.request.Request(url, json.dumps(body).encode() if body else None,
                                         {"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"} | headers)
            with ROUTES[0].open(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504):
                raise RuntimeError(f"{source} answered {e.code}: {e.read()[:200]!r}") from None
            wait = e.headers.get("Retry-After") or ""
            time.sleep(int(wait) if wait.isdigit() else 10 * 2**attempt)
        except (OSError, http.client.HTTPException, ValueError):  # dropped, cut short or garbled reply
            ROUTES.reverse()  # the proxy may be off, so try the other route
            time.sleep(5 * 2**attempt)
    raise RuntimeError(f"{source} kept failing, try again later")


def grid(path, query, variables=None):
    for attempt in range(6):
        out = request("grid", GRID + path, {"x-api-key": os.environ["GRID_API_KEY"].strip()},
                      {"query": query, "variables": variables or {}})
        errors = json.dumps(out.get("errors") or "")
        if "rate limit" in errors.lower() or "ENHANCE_YOUR_CALM" in errors:
            time.sleep(15 * (attempt + 1))
            continue
        return out
    raise RuntimeError("GRID rate limit, try again later")


def results(db):
    """PandaScore: newest changes first, stop once a whole page is already saved."""
    head = {"Authorization": "Bearer " + os.environ["PANDASCORE_TOKEN"].strip()}
    have = db.execute("select count(*) from pandascore").fetchone()[0]
    full = have < 18500  # first download not finished: carry on where it stopped
    for kind in ("past", "upcoming"):
        first = max(1, have // 100 - 1) if full and kind == "past" else 1
        for page in range(first, 400):
            q = urllib.parse.urlencode({"per_page": 100, "page": page, "sort": "-modified_at"})
            got = request("pandascore", f"https://api.pandascore.co/valorant/matches/{kind}?{q}", head)
            fresh = 0
            for m in got:
                old = db.execute("select modified_at from pandascore where id=?", (m["id"],)).fetchone()
                fresh += old is None or old[0] != m["modified_at"]
                db.execute("insert or replace into pandascore values (?,?,?,?,?)",
                           (m["id"], m["begin_at"] or m["scheduled_at"], m["status"], m["modified_at"], json.dumps(m)))
            db.commit()
            if len(got) < 100 or (not fresh and not full):
                break
        print(f"PandaScore {kind}: pages {first}-{page}", flush=True)


def rosters(db, budget=700, workers=3):
    """PandaScore: all teams, then the lineups at each tournament, newest first. Stops at the request budget."""
    head = {"Authorization": "Bearer " + os.environ["PANDASCORE_TOKEN"].strip()}

    def get(path):
        try:
            return request("pandascore", "https://api.pandascore.co/" + path, head)
        except RuntimeError as e:
            return {"error": str(e)}

    with ThreadPoolExecutor(workers) as pool:
        if not db.execute("select 1 from team").fetchone():
            pages = [f"valorant/teams?per_page=100&page={i}" for i in range(1, 21)]
            budget -= len(pages)
            for got in list(pool.map(get, pages)):  # download first: waiting mid-write would lock the database
                if isinstance(got, list):
                    db.executemany("insert or replace into team values (?,?,?)",
                                   [(x["id"], now().isoformat(), json.dumps(x)) for x in got])
            db.commit()
        bad = 0
        while budget > 0 and bad < 10:  # ask again each round: the results download may still be adding tournaments
            todo = db.execute("""select json_extract(json, '$.tournament_id') t, max(begin_at) b from pandascore
                where t not in (select tournament_id from roster) group by t order by b desc limit ?""",
                (min(30, budget),)).fetchall()
            if not todo:
                break
            budget -= len(todo)
            for (tid, start), got in zip(todo, list(pool.map(get, [f"tournaments/{t}/rosters" for t, _ in todo]))):
                if "error" in got and "answered 404" not in got["error"]:
                    bad += 1
                    continue
                db.execute("insert or replace into roster values (?,?,?,?)", (tid, start, now().isoformat(), json.dumps(got)))
            db.commit()
            print(f"  rosters saved: {db.execute('select count(*) from roster').fetchone()[0]}, budget left {budget}", flush=True)
    if bad >= 10:
        print("stopped early: too many failed requests")


def brackets(db, tournaments):
    """PandaScore: the bracket of these tournaments (who plays the winner or loser of which match). One request each."""
    head = {"Authorization": "Bearer " + os.environ["PANDASCORE_TOKEN"].strip()}
    for tid in sorted(tournaments):
        got = request("pandascore", f"https://api.pandascore.co/tournaments/{tid}/brackets?per_page=100", head)
        db.execute("insert or replace into bracket values (?,?,?)", (tid, now().isoformat(), json.dumps(got)))
        db.commit()
    merge_brackets(db)


def merge_brackets(db):
    """A bracket is often fetched after the match list, so its copy of a match can be newer (a result the list
    hasn't caught up with yet). Copy newer bracket matches over the stored ones, keeping the league and series
    names that only the match list has. Returns how many were updated."""
    updated = 0
    for (text,) in db.execute("select json from bracket").fetchall():
        for m in json.loads(text):
            old = db.execute("select modified_at, json from pandascore where id = ?", (m["id"],)).fetchone()
            if old and (m.get("modified_at") or "") > (old[0] or ""):
                x = json.loads(old[1]) | m
                db.execute("update pandascore set begin_at = ?, status = ?, modified_at = ?, json = ? where id = ?",
                           (x["begin_at"] or x.get("scheduled_at"), x["status"], x["modified_at"], json.dumps(x), x["id"]))
                updated += 1
    db.commit()
    return updated


def teams(db, ids):
    """PandaScore: today's roster of these teams."""
    head = {"Authorization": "Bearer " + os.environ["PANDASCORE_TOKEN"].strip()}
    ids = sorted(ids)
    for i in range(0, len(ids), 100):
        q = urllib.parse.urlencode({"filter[id]": ",".join(map(str, ids[i:i + 100])), "per_page": 100})
        for x in request("pandascore", f"https://api.pandascore.co/valorant/teams?{q}", head):
            db.execute("insert or replace into team values (?,?,?)", (x["id"], now().isoformat(), json.dumps(x)))
        db.commit()


LIST = """query($after: Cursor, $from: String) { allSeries(first: 50, after: $after,
  filter: {titleId: "%s", types: ESPORTS, startTimeScheduled: {gte: $from}}, orderBy: StartTimeScheduled, orderDirection: ASC) {
    totalCount pageInfo { hasNextPage endCursor }
    edges { node { id startTimeScheduled tournament { id name } format { nameShortened }
      teams { baseInfo { id name } } } } } }""" % VALORANT


def grid_list(db):
    last = db.execute("select max(start) from grid_series where start < ?", (now().isoformat(),)).fetchone()[0]
    start = "2020-01-01T00:00:00Z"
    if last:  # look again at recent weeks: matches get moved
        start = (datetime.fromisoformat(last.replace("Z", "+00:00")) - timedelta(days=21)).strftime("%Y-%m-%dT%H:%M:%SZ")
    after, n = None, 0
    while True:
        out = grid("central-data/graphql", LIST, {"after": after, "from": start})
        if out.get("errors"):
            raise RuntimeError(out["errors"])
        page = out["data"]["allSeries"]
        for e in page["edges"]:
            s = e["node"]
            db.execute("insert or replace into grid_series values (?,?,?,?)",
                       (s["id"], s["startTimeScheduled"], s["tournament"]["name"], json.dumps(s)))
        db.commit()
        n += len(page["edges"])
        if not page["pageInfo"]["hasNextPage"]:
            break
        after = page["pageInfo"]["endCursor"]
    print(f"GRID list: {n} of {page['totalCount']} series", flush=True)


STATE = """query($id: ID!) { seriesState(id: $id) { valid started finished format startedAt
  teams { id name won score }
  games { sequenceNumber finished map { name } teams { id name score side won
    players { id name kills deaths killAssistsGiven character { name } } } } } }"""


def details(db, limit=None):
    """GRID: map scores and lineups of matches that should be over. Newest first."""
    hi, recheck = (now() - timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ"), (now() - timedelta(days=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
    todo = [r[0] for r in db.execute("""select s.id from grid_series s left join grid_state t on t.id = s.id
        where s.start < ? and (t.id is null or (t.finished = 0 and s.start > ?)) order by s.start desc""", (hi, recheck))]
    todo = todo[:limit]
    print(f"GRID details: {len(todo)} to fetch", flush=True)
    for i, sid in enumerate(todo, 1):
        out = grid("live-data-feed/series-state/graphql", STATE, {"id": sid})
        state = (out.get("data") or {}).get("seriesState")
        if state is None and out.get("errors") and not any(
                w in json.dumps(out["errors"]).lower() for w in ("not found", "not_found", "permission", "unavailable")):
            raise RuntimeError(f"series {sid}: {out['errors']}")
        db.execute("insert or replace into grid_state values (?,?,?,?)",
                   (sid, int(bool(state and state["finished"])), now().isoformat(), json.dumps(state or out)))
        db.commit()
        if i % 200 == 0:
            print(f"  {i} of {len(todo)}", flush=True)


ROUND = """query($id: ID!) { seriesState(id: $id) { finished games { sequenceNumber map { name }
  teams { id name side score money loadoutValue %s players { name kills deaths %s } }
  segments { sequenceNumber teams { id side won kills objectives { type completionCount } ... on SegmentTeamStateValorant { winType } %s } } } } }"""
NEW = ROUND % ("firstKill ... on GameTeamStateValorant { headshots damageDealt }",
               "character { name } firstKill ... on GamePlayerStateValorant { headshots damageDealt }",
               "firstKill players { name kills deaths weaponKills { weaponName count } objectives { type completionCount } }")
OLD = ROUND % ("", "", "")  # GRID answers older matches only without the fields added in its version 3.10


def one_round(sid):
    out = grid("live-data-feed/series-state/graphql", NEW, {"id": sid})
    if "only available from version" in json.dumps(out.get("errors") or ""):
        out = grid("live-data-feed/series-state/graphql", OLD, {"id": sid})
    state = (out.get("data") or {}).get("seriesState")
    if state is None and out.get("errors") and not any(
            w in json.dumps(out["errors"]).lower() for w in ("not found", "not_found", "permission", "unavailable")):
        raise RuntimeError(f"series {sid}: {json.dumps(out['errors'])[:300]}")
    return state or out


def rounds_again(db, ids):
    """GRID: fetch these matches' rounds once more if we got them before we asked who killed, planted and defused."""
    for sid in ids:
        row = db.execute("select json from grid_rounds where id = ?", (sid,)).fetchone()
        if row and '"weaponKills"' not in row[0]:
            state = one_round(sid)
            if "games" in state:
                db.execute("insert or replace into grid_rounds values (?,?,?)", (sid, now().isoformat(), json.dumps(state)))
                db.commit()


def rounds(db, limit=None, workers=3):
    """GRID: every round of the finished matches we already have, newest first. Resumes where it stopped."""
    todo = [r[0] for r in db.execute("""select t.id from grid_state t join grid_series s on s.id = t.id
        where t.finished = 1 and t.id not in (select id from grid_rounds) order by s.start desc""")][:limit]
    print(f"GRID rounds: {len(todo)} to fetch", flush=True)
    with ThreadPoolExecutor(workers) as pool:
        for start in range(0, len(todo), 30):  # download a batch, then write it: only this thread touches the database
            batch = todo[start:start + 30]
            got = list(pool.map(one_round, batch))  # all downloaded before writing: keep the database lock short
            for sid, state in zip(batch, got):
                db.execute("insert or replace into grid_rounds values (?,?,?)", (sid, now().isoformat(), json.dumps(state)))
            db.commit()
            print(f"  {start + len(batch)} of {len(todo)}", flush=True)


if __name__ == "__main__":
    steps = {"results": results, "rosters": rosters, "list": grid_list, "details": details, "rounds": rounds}
    db = open_db()
    for name in sys.argv[1:] or steps:
        steps[name](db)
