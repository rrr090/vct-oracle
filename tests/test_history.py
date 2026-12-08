import re

import pytest

import history
from collect import DB

pytestmark = pytest.mark.skipif(not DB.exists(), reason="needs data/matches.db")


@pytest.fixture(scope="module")
def series():
    return history.load()


def test_in_date_order(series):
    assert all(x["date"] <= y["date"] for x, y in zip(series, series[1:]))


def test_every_recent_top_series_is_dated(series):
    """A Kaggle series with no match would be in the list twice, and the bots would see its result early."""
    import data
    for year in (2024, 2025, 2026):
        assert sum(m["main"] for m in series if m["year"] == year) == sum(m["year"] == year for m in data.load())


def test_dates_agree_with_the_bracket(series):
    """Nobody plays on after being knocked out."""
    out, bad, checked = {}, [], 0
    for m in series:
        if m["main"] and m["year"] >= 2023:
            for team in (m["a"], m["b"]):
                if (m["tournament"], m["stage"], team) in out:
                    bad.append((m["tournament"], m["type"], m["a_name"], m["b_name"], m["date"]))
            if re.match(r"lower|grand final|elimination", m["type"].lower()):
                checked += 1
                out[m["tournament"], m["stage"], m["b"] if m["a_won"] else m["a"]] = m["type"]
    assert checked > 200
    assert not bad, bad[:10]


def test_scores_agree_with_the_winner(series):
    bad = [m["id"] for m in series if m["main"] and (sum(g["a"] > g["b"] for g in m["games"]) > len(m["games"]) / 2) != bool(m["a_won"])
           and sum(g["a"] > g["b"] for g in m["games"]) * 2 != len(m["games"])]
    assert len(bad) < 10, bad


def test_team_names():
    assert history.key("LEVIATÁN") == history.key("Leviatan Esports")
    assert history.key("Mega Minors") == history.key("NRG")
    assert history.key("G2 Esports") != history.key("G2 Gozen")
    assert history.key("The Club") == "theclub"
