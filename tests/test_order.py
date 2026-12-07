"""If the order is right, nobody plays on after being knocked out of a bracket."""
import re

from data import load


def test_nobody_plays_after_elimination():
    bad, checked = [], 0
    for year in range(2023, 2027):
        out = {}
        for m in (m for m in load() if m["year"] == year):
            t, st = m["tournament"], m["stage"]
            for team in (m["a"], m["b"]):
                if (t, st, team) in out:
                    bad.append((t, st, team, "knocked out in", out[t, st, team], "then played", m["type"]))
            if re.match(r"lower|grand final|elimination", m["type"].lower()):
                checked += 1
                out[t, st, m["b"] if m["a_won"] else m["a"]] = m["type"]
    assert checked > 200
    assert not bad, bad[:10]


def test_groups_come_before_playoffs():
    for m1, m2 in zip(load(), load()[1:]):
        if m1["tournament"] == m2["tournament"] and m1["year"] >= 2023:
            assert not (m1["stage"].lower().startswith("playoff") and m2["stage"].lower().startswith(("group", "swiss"))), (m1, m2)
