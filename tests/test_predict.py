import json
import sqlite3
from datetime import datetime, timezone

import predict


def match(a, b, pa, pb, **more):
    return {"a": a, "b": b, "pa": pa, "pb": pb, "games": [1, 2], "main": True, "year": 2026} | more


def test_moved_players_are_not_on_two_teams():
    db = sqlite3.connect(":memory:")
    db.execute("create table team (id integer, fetched text, json text)")
    team = lambda i, names: db.execute("insert into team values (?, '', ?)", (i, json.dumps({"players": [{"name": n} for n in names]})))
    team(1, ["a1"])  # roster not announced yet
    team(2, ["star", "b1", "b2", "b3", "b4", "coach"])
    five, sure = predict.lineups([match("ps1", "ps2", ["a1", "a2", "a3", "a4", "star"], ["b1", "b2", "b3", "b4", "b5"])], db)
    assert set(five["ps1"]) == {"a1", "a2", "a3", "a4"}
    assert "star" in five["ps2"] and "coach" not in five["ps2"] and "b5" not in five["ps2"]
    assert sure == {"ps2"}


def test_only_predictions_made_before_the_start_count():
    start = datetime(2026, 12, 9, 8, tzinfo=timezone.utc)
    done = [{"id": 7, "date": start, "a_name": "X", "b_name": "Y", "a_won": 1}]
    row = lambda made, p, a="X": {"made": made, "match": "7", "bot": "Open", "team_a": a, "p_a": p}
    early, late = row("2026-12-09T07:00:00+00:00", "0.6"), row("2026-12-09T08:30:00+00:00", "0.9")
    assert predict.counted(done, [early, late]) == {"Open": {"7": (0.6, 1)}}
    assert predict.counted(done, [late]) == {}
    assert predict.counted(done, [row("2026-12-09T07:00:00+00:00", "0.25", "Y")]) == {"Open": {"7": (0.75, 1)}}
