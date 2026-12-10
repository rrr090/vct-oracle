import json
import sqlite3

import collect


def test_newer_bracket_matches_replace_the_stored_ones_and_keep_their_league():
    db = sqlite3.connect(":memory:")
    db.execute("create table pandascore (id integer primary key, begin_at text, status text, modified_at text, json text)")
    db.execute("create table bracket (tournament_id integer primary key, fetched text, json text)")
    stored = lambda i, status, mod: {"id": i, "begin_at": "2026-12-09T10:00:00Z", "status": status, "modified_at": mod, "winner_id": None,
                                     "league": {"name": "VCT"}, "serie": {"full_name": "Kickoff"}}
    for m in (stored(1, "not_started", "2026-12-08T00:00:00Z"), stored(2, "finished", "2026-12-10T00:00:00Z")):
        db.execute("insert into pandascore values (?,?,?,?,?)", (m["id"], m["begin_at"], m["status"], m["modified_at"], json.dumps(m)))
    bracket = [{"id": 1, "begin_at": "2026-12-09T10:05:00Z", "status": "finished", "modified_at": "2026-12-09T12:00:00Z", "winner_id": 7},
               {"id": 2, "begin_at": None, "status": "not_started", "modified_at": "2026-12-09T00:00:00Z", "winner_id": None},  # older: ignored
               {"id": 3, "begin_at": None, "status": "not_started", "modified_at": "2026-12-11T00:00:00Z", "winner_id": None}]  # not stored: ignored
    db.execute("insert into bracket values (?,?,?)", (5, "now", json.dumps(bracket)))
    assert collect.merge_brackets(db) == 1
    rows = {i: (s, b, json.loads(j)) for i, s, b, j in db.execute("select id, status, begin_at, json from pandascore")}
    assert rows[1][:2] == ("finished", "2026-12-09T10:05:00Z") and rows[1][2]["winner_id"] == 7 and rows[1][2]["league"] == {"name": "VCT"}
    assert rows[2][0] == "finished" and 3 not in rows
